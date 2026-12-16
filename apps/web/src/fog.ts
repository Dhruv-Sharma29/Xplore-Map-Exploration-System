import { cellsToMultiPolygon } from 'h3-js'

// Everything outside explored cells is fogged. The outer ring covers the basemap extract.
const WORLD = [[77.9, 30.2], [78.2, 30.2], [78.2, 30.5], [77.9, 30.5], [77.9, 30.2]]

export function fogGeoJSON(cells: Iterable<string>): GeoJSON.Feature<GeoJSON.MultiPolygon> {
  const explored = cellsToMultiPolygon([...cells], true) // polygons with holes, GeoJSON order
  const outer = [WORLD, ...explored.map((p) => p[0])] // explored outlines punch holes in the fog
  const islands = explored.flatMap((p) => p.slice(1).map((hole) => [hole])) // unexplored holes
  return { type: 'Feature', properties: {}, geometry: { type: 'MultiPolygon', coordinates: [outer, ...islands] } }
}

export function cellsGeoJSON(cells: Iterable<string>): GeoJSON.Feature<GeoJSON.MultiPolygon> {
  return { type: 'Feature', properties: {}, geometry: { type: 'MultiPolygon', coordinates: cellsToMultiPolygon([...cells], true) } }
}
