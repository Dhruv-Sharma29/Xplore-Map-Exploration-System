// TypeScript port of apps/api/xplore/geo (filters, bounded gap fill, check-ins), so replay
// works with no server. geo.test.ts checks it against a fixture produced by the Python code.
import { gridPathCells, latLngToCell } from 'h3-js'

export type Fix = { t: number; lat: number; lon: number; acc: number | null }
export type Mode = 'walk' | 'ride'
export type Geom = { type: 'Polygon' | 'MultiPolygon'; coordinates: number[][][] | number[][][][] }

const R = 6_371_008.8
export const MAX_SPEED_MS: Record<Mode, number> = { walk: 12 / 3.6, ride: 60 / 3.6 }
export const REANCHOR_AFTER = 5
export const MAX_GAP_M = 250
export const MAX_GAP_S = 60

export function haversine(a: { lat: number; lon: number }, b: { lat: number; lon: number }): number {
  const rad = Math.PI / 180
  const dp = (b.lat - a.lat) * rad
  const dl = (b.lon - a.lon) * rad
  const h = Math.sin(dp / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(dl / 2) ** 2
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)))
}

/** Initial bearing from a to b in degrees clockwise from north (0–360). */
export function bearing(a: { lat: number; lon: number }, b: { lat: number; lon: number }): number {
  const rad = Math.PI / 180
  const dl = (b.lon - a.lon) * rad
  const y = Math.sin(dl) * Math.cos(b.lat * rad)
  const x = Math.cos(a.lat * rad) * Math.sin(b.lat * rad) - Math.sin(a.lat * rad) * Math.cos(b.lat * rad) * Math.cos(dl)
  return (Math.atan2(y, x) / rad + 360) % 360
}

const POINTS = ['north', 'north-east', 'east', 'south-east', 'south', 'south-west', 'west', 'north-west']
export const compassPoint = (deg: number) => POINTS[Math.round(deg / 45) % 8]

export function accuracyFilter(fixes: Fix[], maxAcc: number): Fix[] {
  return fixes.filter((f) => f.acc === null || f.acc <= maxAcc)
}

// Movement beyond the two fixes' mean reported accuracy, so standing-still jitter isn't speed.
export function impliedSpeed(a: Fix, b: Fix): number {
  const slack = ((a.acc ?? 0) + (b.acc ?? 0)) / 2
  return Math.max(0, haversine(a, b) - slack) / (b.t - a.t)
}

export function speedFilter(fixes: Fix[], mode: Mode): Fix[] {
  const kept: Fix[] = []
  let last: Fix | null = null
  let rejected = 0
  for (const f of fixes) {
    if (last) {
      const dt = f.t - last.t
      if (dt <= 0) continue
      if (impliedSpeed(last, f) > MAX_SPEED_MS[mode] && rejected < REANCHOR_AFTER) {
        rejected++
        continue
      }
    }
    kept.push(f)
    last = f
    rejected = 0
  }
  return kept
}

export function smooth(fixes: Fix[], window: number): Fix[] {
  if (window <= 1 || fixes.length < 3) return fixes
  const half = Math.floor(window / 2)
  return fixes.map((f, i) => {
    const seg = fixes.slice(Math.max(0, i - half), i + half + 1)
    const lat = seg.reduce((s, x) => s + x.lat, 0) / seg.length
    const lon = seg.reduce((s, x) => s + x.lon, 0) / seg.length
    return { ...f, lat, lon }
  })
}

export function acceptedFixes(fixes: Fix[], mode: Mode, maxAcc: number, smoothWindow: number): Fix[] {
  return smooth(speedFilter(accuracyFilter(fixes, maxAcc), mode), smoothWindow)
}

export function exploreCells(fixes: Fix[], res = 10, maxGapM = MAX_GAP_M, maxGapS = MAX_GAP_S): Set<string> {
  const out = new Set<string>()
  const cells = fixes.map((f) => latLngToCell(f.lat, f.lon, res))
  cells.forEach((c) => out.add(c))
  for (let i = 1; i < fixes.length; i++) {
    const a = fixes[i - 1]
    const b = fixes[i]
    if (haversine(a, b) >= maxGapM || b.t - a.t >= maxGapS) continue
    try {
      for (const c of gridPathCells(cells[i - 1], cells[i])) out.add(c)
    } catch {
      /* only fails across pentagons, never inside a city */
    }
  }
  return out
}

export const naiveCells = (fixes: Fix[], res = 10) => exploreCells(fixes, res, Infinity, Infinity)

function inRing(x: number, y: number, ring: number[][]): boolean {
  let inside = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i]
    const [xj, yj] = ring[j]
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside
  }
  return inside
}

export function contains(geom: Geom, lon: number, lat: number): boolean {
  const polys = (geom.type === 'Polygon' ? [geom.coordinates] : geom.coordinates) as number[][][][]
  return polys.some(([outer, ...holes]) => inRing(lon, lat, outer) && !holes.some((h) => inRing(lon, lat, h)))
}

export type Checkin = { start: number; end: number }

export function detectCheckins(
  fixes: Fix[], area: Geom, minFixes = 2, minDwellS = 60, maxGapS = 120, maxNetSpeed = MAX_SPEED_MS.walk,
): Checkin[] {
  const out: Checkin[] = []
  let run: Fix[] = []
  const close = () => {
    const dwell = run.length ? run[run.length - 1].t - run[0].t : 0
    if (run.length >= minFixes && dwell >= minDwellS && haversine(run[0], run[run.length - 1]) <= maxNetSpeed * dwell)
      out.push({ start: run[0].t, end: run[run.length - 1].t })
    run = []
  }
  for (const f of fixes) {
    if (!contains(area, f.lon, f.lat)) {
      close()
      continue
    }
    if (run.length && f.t - run[run.length - 1].t > maxGapS) close()
    run.push(f)
  }
  close()
  return out
}
