import type { Fix } from './geo'

const UERE_M = 5 // accuracy ≈ HDOP × 5 m, same as the Python parser

export function parseGpx(text: string): Fix[] {
  const doc = new DOMParser().parseFromString(text, 'application/xml')
  if (doc.querySelector('parsererror')) throw new Error('Not a valid GPX file')
  const fixes: Fix[] = []
  for (const el of Array.from(doc.getElementsByTagName('trkpt'))) {
    const time = el.getElementsByTagName('time')[0]?.textContent
    if (!time) continue
    const hdop = el.getElementsByTagName('hdop')[0]?.textContent
    fixes.push({
      t: Date.parse(time) / 1000,
      lat: Number(el.getAttribute('lat')),
      lon: Number(el.getAttribute('lon')),
      acc: hdop ? Number(hdop) * UERE_M : null,
    })
  }
  return fixes.sort((a, b) => a.t - b.t)
}
