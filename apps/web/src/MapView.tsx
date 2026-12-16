import { layers, namedFlavor } from '@protomaps/basemaps'
import { addProtocol, Map as MLMap, NavigationControl, setWorkerUrl, type ExpressionSpecification, type GeoJSONSource } from 'maplibre-gl'
// Point MapLibre at its worker explicitly: the bundler doesn't follow its internal worker URL.
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import 'maplibre-gl/dist/maplibre-gl.css'
import { Protocol } from 'pmtiles'
import { useEffect, useRef } from 'react'

let protocolAdded = false
const EMPTY: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: [] }

export type Layers = {
  fog: GeoJSON.Feature
  zones: GeoJSON.FeatureCollection
  naive: GeoJSON.Feature | null
  track: GeoJSON.Feature | null
  raw: GeoJSON.FeatureCollection
  here: [number, number] | null
}

export default function MapView({ data, focus }: { data: Layers; focus: [number, number] | null }) {
  const el = useRef<HTMLDivElement>(null)
  const map = useRef<MLMap | null>(null)
  const ready = useRef(false)
  const latest = useRef(data)

  useEffect(() => {
    if (!protocolAdded) {
      setWorkerUrl(workerUrl)
      addProtocol('pmtiles', new Protocol().tile)
      protocolAdded = true
    }
    const m = new MLMap({
      container: el.current!,
      center: [78.0419, 30.3243],
      zoom: 14,
      minZoom: 11,
      maxZoom: 18,
      maxBounds: [[77.9, 30.2], [78.2, 30.5]],
      attributionControl: { compact: false },
      style: {
        version: 8,
        // Fonts and sprites from the Protomaps assets repo; map tiles come only from our own extract.
        glyphs: 'https://protomaps.github.io/basemaps-assets/fonts/{fontstack}/{range}.pbf',
        sprite: 'https://protomaps.github.io/basemaps-assets/sprites/v4/light',
        sources: {
          protomaps: {
            type: 'vector',
            url: `pmtiles://${location.origin}/dehradun.pmtiles`,
            attribution: '© <a href="https://openstreetmap.org/copyright">OpenStreetMap contributors</a> · <a href="https://protomaps.com">Protomaps</a>',
          },
        },
        layers: layers('protomaps', namedFlavor('light'), { lang: 'en' }),
      },
    })
    m.addControl(new NavigationControl({ showCompass: false }), 'top-right')
    m.on('load', () => {
      for (const id of ['fog', 'zones', 'naive', 'track', 'raw', 'here']) m.addSource(id, { type: 'geojson', data: EMPTY })
      const found: ExpressionSpecification = ['==', ['get', 'visited'], true]
      // Unexplored land is fog; its edge is the frontier you push back.
      m.addLayer({ id: 'fog', type: 'fill', source: 'fog', paint: { 'fill-color': '#1b2638', 'fill-opacity': 0.74 } })
      m.addLayer({ id: 'frontier', type: 'line', source: 'fog', paint: { 'line-color': '#f5a524', 'line-width': 1.2, 'line-opacity': 0.6 } })
      m.addLayer({ id: 'zones-fill', type: 'fill', source: 'zones', paint: { 'fill-color': '#f5a524', 'fill-opacity': ['case', found, 0.3, 0.08] } })
      m.addLayer({ id: 'zones-line', type: 'line', source: 'zones', filter: ['!', found], paint: { 'line-color': '#f5a524', 'line-width': 1.2, 'line-dasharray': [2, 2] } })
      m.addLayer({ id: 'zones-found', type: 'line', source: 'zones', filter: found, paint: { 'line-color': '#f5a524', 'line-width': 2.5 } })
      m.addLayer({ id: 'naive', type: 'line', source: 'naive', paint: { 'line-color': '#e5484d', 'line-width': 1.5, 'line-dasharray': [2, 1] } })
      m.addLayer({ id: 'raw', type: 'circle', source: 'raw', paint: { 'circle-radius': 2.5, 'circle-color': ['case', ['get', 'ok'], '#3b82f6', '#e5484d'], 'circle-opacity': 0.7 } })
      m.addLayer({ id: 'track', type: 'line', source: 'track', paint: { 'line-color': '#2563eb', 'line-width': 3 } })
      m.addLayer({ id: 'here-halo', type: 'circle', source: 'here', paint: { 'circle-radius': 13, 'circle-color': '#f5a524', 'circle-opacity': 0.25 } })
      m.addLayer({ id: 'here', type: 'circle', source: 'here', paint: { 'circle-radius': 6.5, 'circle-color': '#f5a524', 'circle-stroke-width': 2.5, 'circle-stroke-color': '#1b2638' } })
      ready.current = true
      paint(m, latest.current)
    })
    map.current = m
    return () => m.remove()
  }, [])

  useEffect(() => {
    latest.current = data
    if (map.current && ready.current) paint(map.current, data)
  }, [data])

  useEffect(() => {
    if (focus && map.current) map.current.flyTo({ center: focus, zoom: 15.5 })
  }, [focus])

  return <div ref={el} className="map" data-testid="map" />
}

function paint(m: MLMap, d: Layers) {
  const set = (id: string, v: GeoJSON.Feature | GeoJSON.FeatureCollection | null) =>
    (m.getSource(id) as GeoJSONSource).setData(v ?? EMPTY)
  set('fog', d.fog)
  set('zones', d.zones)
  set('naive', d.naive)
  set('track', d.track)
  set('raw', d.raw)
  set('here', d.here ? { type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: d.here } } : null)
}
