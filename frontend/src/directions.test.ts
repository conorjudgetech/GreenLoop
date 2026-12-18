import { directions } from './directions'

const cafe = { lat: 53.3498, lon: -6.2603 }
const first = { lat: 53.3521, lon: -6.2781 }
const second = { lat: 53.3412, lon: -6.2655 }
const on = (userAgent: string) => vi.stubGlobal('navigator', { userAgent })

afterEach(() => vi.unstubAllGlobals())

describe('directions', () => {
  it('opens Maps on an iPhone with each stop on the way and the last place as the end', () => {
    on('Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15')
    expect(directions([first, second, cafe])).toBe(
      'https://maps.apple.com/directions?waypoint=53.3521%2C-6.2781&waypoint=53.3412%2C-6.2655&destination=53.3498%2C-6.2603&mode=driving',
    )
  })

  it('opens Google Maps elsewhere with the stops between bars', () => {
    on('Mozilla/5.0 (Linux; Android 16; Pixel 10) AppleWebKit/537.36')
    expect(directions([first, second, cafe])).toBe(
      'https://www.google.com/maps/dir/?api=1&destination=53.3498%2C-6.2603&travelmode=driving&waypoints=53.3521%2C-6.2781%7C53.3412%2C-6.2655',
    )
  })

  it('starts from the business, not wherever the phone happens to be', () => {
    on('Mozilla/5.0 (Macintosh; Intel Mac OS X 15_5) AppleWebKit/605.1.15')
    expect(directions([first], cafe)).toBe('https://maps.apple.com/directions?source=53.3498%2C-6.2603&destination=53.3521%2C-6.2781&mode=driving')
    on('Mozilla/5.0 (Windows NT 10.0; Win64; x64)')
    expect(directions([first], cafe)).toBe('https://www.google.com/maps/dir/?api=1&origin=53.3498%2C-6.2603&destination=53.3521%2C-6.2781&travelmode=driving')
  })

  it('needs only the one place for a single collection', () => {
    on('Mozilla/5.0 (Windows NT 10.0; Win64; x64)')
    expect(directions([first])).toBe('https://www.google.com/maps/dir/?api=1&destination=53.3521%2C-6.2781&travelmode=driving')
  })
})
