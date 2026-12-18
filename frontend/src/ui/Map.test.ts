import { placePins, type Box } from './Map'

const overlap = (a: Box, b: Box) => a.left < b.left + b.w && b.left < a.left + a.w && a.top < b.top + b.h && b.top < a.top + a.h

describe('price pins', () => {
  it('sit straight above their point when there is room', () => {
    const spots = placePins([{ at: [100, 200], label: '€4' }, { at: [400, 200], label: 'Free' }], [], 800, 600)
    expect(spots.map((s) => s?.moved)).toEqual([false, false])
    expect(spots[0]!.top + spots[0]!.h).toBeLessThan(200)
    expect(spots[0]!.left + spots[0]!.w / 2).toBe(100)
  })
  it('never overlap, even with twenty-five businesses close together', () => {
    const points = Array.from({ length: 25 }, (_, i) => ({ at: [380 + (i % 5) * 9, 300 + Math.floor(i / 5) * 7] as [number, number], label: i % 2 ? 'Free' : '€1.50' }))
    const spots = placePins(points, [], 800, 600)
    const placed = spots.filter((s): s is NonNullable<typeof s> => s !== null)
    expect(placed).toHaveLength(25)
    placed.forEach((a, i) => placed.slice(i + 1).forEach((b) => expect(overlap(a, b)).toBe(false)))
  })
  it('keep the first pin in place and move the one that would cover it', () => {
    const spots = placePins([{ at: [300, 300], label: '€2' }, { at: [304, 322], label: '€3' }], [], 800, 600)
    expect(spots[0]!.moved).toBe(false)
    expect(spots[1]!.moved).toBe(true)
    expect(overlap(spots[0]!, spots[1]!)).toBe(false)
  })
  it('keep clear of the business label and stay inside the map', () => {
    const label: Box = { left: 250, top: 240, w: 120, h: 46 }
    const spots = placePins([{ at: [300, 300], label: 'Free' }], [label], 800, 600)
    expect(overlap(spots[0]!, label)).toBe(false)
    expect(spots[0]!.left).toBeGreaterThanOrEqual(4)
  })
  it('move no farther than the reach given and leave the rest as dots', () => {
    const points = Array.from({ length: 12 }, (_, i) => ({ at: [190 + (i % 4) * 6, 400 + Math.floor(i / 4) * 6] as [number, number], label: '€1.50' }))
    const spots = placePins(points, [], 390, 780, 36)
    expect(spots.some((s) => s === null)).toBe(true)
    spots.forEach((s, i) => {
      if (!s?.moved) return
      const [x, y] = points[i].at
      expect(Math.hypot(s.left + s.w / 2 - x, s.top + s.h / 2 - y)).toBeLessThanOrEqual(36)
    })
  })
})
