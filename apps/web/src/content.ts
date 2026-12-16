import { cellToLatLng } from 'h3-js'
import type { Geom } from './geo'

export type Zone = { slug: string; name: string; osm_id: string; geometry_kind: string; geometry: Geom; checkin_area: Geom; cells: string[] }
export type Rule =
  | { type: 'checkin'; zone: string; dwell_s?: number }
  | { type: 'sequence'; zones: string[]; within_s: number }
  | { type: 'zone_coverage'; zone: string; min: number }
  | { type: 'time_window'; zone: string; start: string; end: string }
export type Quest = { id: string; title: string; description?: string; rules: Rule[]; reward?: { badge?: string; xp?: number } }
export type Content = {
  attribution: string
  city: { bbox: [number, number, number, number]; cells: number }
  pipeline: { max_accuracy_m: number; smooth_window: number }
  zones: Zone[]
  quests: Quest[]
}

export const loadContent = (): Promise<Content> => fetch('/content.json').then((r) => r.json())

export function explorationPct(cells: Set<string>, c: Content): number {
  const [w, s, e, n] = c.city.bbox
  let inside = 0
  for (const cell of cells) {
    const [lat, lon] = cellToLatLng(cell)
    if (lat >= s && lat <= n && lon >= w && lon <= e) inside++
  }
  return (100 * inside) / c.city.cells
}
