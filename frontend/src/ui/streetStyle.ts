import type { ExpressionSpecification, StyleSpecification } from 'maplibre-gl'

const LAND = '#F0ECE4'
const PARK = '#D8E6D0'
const WATER = '#C6DBE6'
const EDGE = '#E0D9CC'
const ROAD = '#FBF9F5'
const LABEL = '#868D88'
const MAJOR = ['motorway', 'trunk', 'primary', 'secondary', 'tertiary']
const width = (...stops: number[]): ExpressionSpecification => ['interpolate', ['exponential', 1.4], ['zoom'], ...stops]
const name: ExpressionSpecification = ['coalesce', ['get', 'name_en'], ['get', 'name']]

// Source: https://openfreemap.org/
const CREDIT = '<a href="https://openfreemap.org" target="_blank">OpenFreeMap</a> <a href="https://www.openmaptiles.org/" target="_blank">&copy; OpenMapTiles</a> Data from <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a>'

// Source: https://github.com/hyperknot/openfreemap-styles
export const STREETS: StyleSpecification = {
  version: 8,
  glyphs: 'https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf',
  sources: {
    openmaptiles: { type: 'vector', url: 'https://tiles.openfreemap.org/planet', attribution: CREDIT },
  },
  layers: [
    { id: 'land', type: 'background', paint: { 'background-color': LAND } },
    {
      id: 'green', type: 'fill', source: 'openmaptiles', 'source-layer': 'landcover',
      filter: ['match', ['get', 'class'], ['grass', 'wood'], true, false], paint: { 'fill-color': PARK },
    },
    { id: 'park', type: 'fill', source: 'openmaptiles', 'source-layer': 'park', paint: { 'fill-color': PARK } },
    {
      id: 'water', type: 'fill', source: 'openmaptiles', 'source-layer': 'water',
      filter: ['!=', ['get', 'brunnel'], 'tunnel'], paint: { 'fill-color': WATER },
    },
    {
      id: 'waterway', type: 'line', source: 'openmaptiles', 'source-layer': 'waterway',
      paint: { 'line-color': WATER, 'line-width': width(10, 0.6, 16, 3) },
    },
    {
      id: 'minor', type: 'line', source: 'openmaptiles', 'source-layer': 'transportation',
      filter: ['match', ['get', 'class'], ['minor', 'service'], true, false],
      layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': ROAD, 'line-width': width(11, 0.4, 16, 3.5) },
    },
    {
      id: 'major-edge', type: 'line', source: 'openmaptiles', 'source-layer': 'transportation',
      filter: ['match', ['get', 'class'], MAJOR, true, false],
      layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': EDGE, 'line-width': width(10, 1.6, 16, 9) },
    },
    {
      id: 'major', type: 'line', source: 'openmaptiles', 'source-layer': 'transportation',
      filter: ['match', ['get', 'class'], MAJOR, true, false],
      layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': ROAD, 'line-width': width(10, 0.9, 16, 6.5) },
    },
    {
      id: 'river-name', type: 'symbol', source: 'openmaptiles', 'source-layer': 'waterway',
      filter: ['==', ['get', 'class'], 'river'],
      layout: {
        'symbol-placement': 'line', 'symbol-spacing': 400, 'text-field': name, 'text-font': ['Noto Sans Italic'],
        'text-size': 12.5, 'text-letter-spacing': 0.1,
      },
      paint: { 'text-color': LABEL, 'text-halo-color': LAND, 'text-halo-width': 1.5 },
    },
    {
      id: 'area-name', type: 'symbol', source: 'openmaptiles', 'source-layer': 'place',
      filter: ['match', ['get', 'class'], ['suburb', 'quarter', 'neighbourhood'], true, false],
      layout: { 'text-field': name, 'text-font': ['Noto Sans Regular'], 'text-size': 12.5, 'text-max-width': 8, 'text-padding': 24 },
      paint: { 'text-color': LABEL, 'text-halo-color': LAND, 'text-halo-width': 1.5 },
    },
  ],
}
