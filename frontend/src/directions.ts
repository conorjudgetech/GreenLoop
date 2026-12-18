import type { Place } from './api'

const at = (p: Place) => `${p.lat},${p.lon}`

// Source: https://developer.apple.com/documentation/mapkit/unified-map-urls
function apple(stops: Place[], end: Place, from?: Place) {
  const start = from ? [['source', at(from)]] : []
  return `https://maps.apple.com/directions?${new URLSearchParams([...start, ...stops.map((s) => ['waypoint', at(s)]), ['destination', at(end)], ['mode', 'driving']])}`
}

// Source: https://developers.google.com/maps/documentation/urls/get-started
function google(stops: Place[], end: Place, from?: Place) {
  const asked = new URLSearchParams({ api: '1', ...(from ? { origin: at(from) } : {}), destination: at(end), travelmode: 'driving' })
  if (stops.length) asked.set('waypoints', stops.map(at).join('|'))
  return `https://www.google.com/maps/dir/?${asked}`
}

export function directions(route: Place[], from?: Place) {
  const stops = route.slice(0, -1)
  const end = route[route.length - 1]
  return /iPhone|iPad|Macintosh/.test(navigator.userAgent) ? apple(stops, end, from) : google(stops, end, from)
}
