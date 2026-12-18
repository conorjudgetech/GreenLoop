import { AttributionControl, Map, NavigationControl, setWorkerUrl } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
// See also: https://maplibre.org/maplibre-gl-js/docs/#installation
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import { STREETS } from './streetStyle'

export interface Camera { center: [number, number]; zoom: number }
export interface Streets {
  project: (lon: number, lat: number) => [number, number]
  fit: (at: Camera, done: () => void) => void
  watch: (moved: () => void, settled: () => void) => () => void
  stop: () => void
}

const WAIT = 4000
const NARROW = 560

function fold(box: HTMLElement) {
  if (box.clientWidth >= NARROW) return
  const credit = box.querySelector('.maplibregl-ctrl-attrib')
  credit?.removeAttribute('open')
  credit?.classList.remove('maplibregl-compact-show')
}

export function openStreets(box: HTMLElement, at: Camera): Promise<Streets> {
  setWorkerUrl(workerUrl)
  // Source: https://maplibre.org/maplibre-gl-js/docs/API/type-aliases/MapOptions/
  const map = new Map({
    container: box, style: STREETS, center: at.center, zoom: at.zoom,
    dragRotate: false, touchPitch: false, maxPitch: 0, trackResize: false, attributionControl: false, fadeDuration: 0,
  })
  // Source: https://maplibre.org/maplibre-gl-js/docs/examples/disable-map-rotation/
  map.touchZoomRotate.disableRotation()
  // Source: https://maplibre.org/maplibre-gl-js/docs/API/classes/KeyboardHandler/
  map.keyboard.disableRotation()
  map.addControl(new NavigationControl({ showCompass: false }), 'top-right')
  map.addControl(new AttributionControl({ compact: true }), 'bottom-left')
  return new Promise((resolve, reject) => {
    const fail = (reason: unknown) => {
      clearTimeout(timer)
      map.off('error', fail)
      map.remove()
      reject(reason)
    }
    const timer = setTimeout(() => fail(new Error('The street map took too long')), WAIT)
    map.on('error', fail)
    map.once('idle', () => {
      clearTimeout(timer)
      map.off('error', fail)
      fold(box)
      resolve({
        project: (lon, lat) => {
          const p = map.project([lon, lat])
          return [p.x, p.y]
        },
        fit: (next, done) => {
          map.resize()
          map.jumpTo(next)
          fold(box)
          done()
        },
        watch: (moved, settled) => {
          map.on('move', moved)
          map.on('moveend', settled)
          return () => {
            map.off('move', moved)
            map.off('moveend', settled)
          }
        },
        stop: () => map.remove(),
      })
    })
  })
}
