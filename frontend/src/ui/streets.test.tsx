import { act, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import type { Stop } from '../api'
import { RoundMap } from './Map'

const street = vi.hoisted(() => ({ starts: true, jumps: [] as unknown[], heard: {} as Record<string, () => void>, shift: 0 }))

vi.mock('maplibre-gl', () => ({
  setWorkerUrl: () => undefined,
  AttributionControl: class {},
  NavigationControl: class {},
  Map: class {
    constructor() {
      if (!street.starts) throw new Error('No WebGL')
    }
    touchZoomRotate = { disableRotation: () => undefined }
    keyboard = { disableRotation: () => undefined }
    addControl() { return this }
    on(kind: string, heard: () => void) {
      street.heard[kind] = heard
      return this
    }
    off() { return this }
    once(_: string, done: () => void) {
      setTimeout(done, 0)
      return this
    }
    project([lon, lat]: [number, number]) { return { x: lon * -10 + street.shift, y: lat * 2 } }
    resize() { return this }
    jumpTo(at: unknown) {
      street.jumps.push(at)
      return this
    }
    remove() { }
  },
}))

const me = { lon: -6.26, lat: 53.345 }
const stops: Stop[] = [{
  deal_id: 'd1', title: 'Pallets', name: 'Brew Lab', area: 'Smithfield', lon: -6.278, lat: 53.349,
  weight_kg: 12, price_cents: 0, pickup_at: '2026-12-14T10:00:00Z', new: false,
}]
const stopAt = () => {
  const dot = screen.getByText('1')
  return [parseFloat(dot.style.left) + 13, parseFloat(dot.style.top) + 13]
}

beforeAll(() => {
  vi.stubGlobal('ResizeObserver', class { observe() { } disconnect() { } })
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(800)
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(600)
})
afterAll(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('the street map', () => {
  it('leaves the drawn map in place when it cannot start', async () => {
    street.starts = false
    const { container } = render(<MemoryRouter><RoundMap me={me} name="Bean There" stops={stops} /></MemoryRouter>)
    const before = stopAt()
    await new Promise((done) => setTimeout(done, 50))
    expect(container.querySelector('rect[fill="#F0ECE4"]')).toBeInTheDocument()
    expect(screen.getByTestId('streets').parentElement).toHaveStyle({ visibility: 'hidden' })
    expect(stopAt()).toEqual(before)
  })

  it('places the stops by its own projection once it has loaded', async () => {
    street.starts = true
    const { container } = render(<MemoryRouter><RoundMap me={me} name="Bean There" stops={stops} /></MemoryRouter>)
    await waitFor(() => expect(stopAt()).toEqual([62.78, 106.698]))
    expect(container.querySelector('rect[fill="#F0ECE4"]')).not.toBeInTheDocument()
    expect(screen.getByTestId('streets').parentElement).toHaveStyle({ visibility: 'visible' })
    expect(street.jumps.at(-1)).toMatchObject({ center: [expect.closeTo(-6.269, 3), expect.closeTo(53.347, 3)] })
  })

  it('moves the stops with the map when it is dragged', async () => {
    street.starts = true
    render(<MemoryRouter><RoundMap me={me} name="Bean There" stops={stops} /></MemoryRouter>)
    await waitFor(() => expect(stopAt()).toEqual([62.78, 106.698]))
    street.shift = 40
    act(() => street.heard.move())
    expect(stopAt()).toEqual([102.78, 106.698])
    street.shift = 0
  })
})
