import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { acceptedFixes, bearing, compassPoint, contains, detectCheckins, exploreCells, haversine, naiveCells, speedFilter, type Fix, type Geom } from './geo'
import fixture from './parity.fixture.json'

type Zone = { slug: string; checkin_area: Geom }
const content = JSON.parse(readFileSync(new URL('../public/content.json', import.meta.url), 'utf8'))
const fixes: Fix[] = fixture.fixes.map(([t, lat, lon, acc]) => ({ t, lat, lon, acc }) as Fix)
const { max_accuracy_m: maxAcc, smooth_window: sw } = content.pipeline

describe('parity with the Python geo-core', () => {
  const ok = acceptedFixes(fixes, 'walk', maxAcc, sw)

  it('accepts the same fixes', () => {
    expect(ok.map((f) => f.t)).toEqual(fixture.accepted_t)
  })
  it('reveals the same cells (filtered and naive)', () => {
    expect([...exploreCells(ok)].sort()).toEqual(fixture.filtered)
    expect([...naiveCells(fixes)].sort()).toEqual(fixture.naive)
  })
  it('detects the same check-ins in every zone', () => {
    for (const z of content.zones as Zone[]) {
      const got = detectCheckins(ok, z.checkin_area).map((c) => [c.start, c.end])
      expect(got, z.slug).toEqual((fixture.checkins as Record<string, number[][]>)[z.slug])
    }
  })
})

describe('geo basics', () => {
  it('haversine: 1 degree of latitude ≈ 111.2 km', () => {
    expect(haversine({ lat: 30, lon: 78 }, { lat: 31, lon: 78 })).toBeCloseTo(111_195, -2)
  })
  it('bearing and compass point', () => {
    const o = { lat: 30.3, lon: 78 }
    expect(bearing(o, { lat: 30.4, lon: 78 })).toBeCloseTo(0, 5)
    expect(bearing(o, { lat: 30.3, lon: 78.1 })).toBeCloseTo(90, 0)
    expect(compassPoint(bearing(o, { lat: 30.2, lon: 77.9 }))).toBe('south-west')
    expect(compassPoint(350)).toBe('north')
  })
  it('speed filter drops a teleport', () => {
    const walk: Fix[] = [0, 1, 2].map((i) => ({ t: i * 5, lat: 30.3, lon: 78 + i * 5e-5, acc: 5 }))
    const jump: Fix = { t: 6, lat: 30.31, lon: 78, acc: 5 }
    expect(speedFilter([walk[0], walk[1], jump, walk[2]], 'walk')).toEqual(walk)
  })
  it('point in polygon with a hole', () => {
    const g: Geom = {
      type: 'Polygon',
      coordinates: [
        [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]],
        [[4, 4], [6, 4], [6, 6], [4, 6], [4, 4]],
      ],
    }
    expect(contains(g, 1, 1)).toBe(true)
    expect(contains(g, 5, 5)).toBe(false)
    expect(contains(g, 11, 5)).toBe(false)
  })
})
