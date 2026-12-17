import { day, dayTime, euro, span, sum, until, when } from './fmt'

describe('day and time', () => {
  beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date('2026-12-08T10:00:00Z')) })
  afterEach(() => vi.useRealTimers())

  it('says today for a time later today in Dublin', () => {
    expect(day('2026-12-08T17:30:00Z')).toBe('Today')
    expect(dayTime('2026-12-08T17:30:00Z')).toBe('Today 17:30')
    expect(span('2026-12-08T17:30:00Z', '2026-12-08T18:00:00Z')).toBe('Today 17:30 to 18:00')
  })
  it('says until when a bag can be collected on the 24-hour clock', () => {
    expect(until('2026-12-08T21:45:00Z', '2026-12-08T22:15:00Z')).toBe('Today until 22:15')
    expect(until('2026-12-14T17:30:00Z', '2026-12-14T18:00:00Z')).toBe('Monday until 18:00')
  })
  it('says the short weekday for any other day', () => {
    expect(day('2026-12-10T16:00:00Z')).toBe('Thu')
    expect(dayTime('2026-12-10T16:00:00Z')).toBe('Thu 16:00')
    expect(span('2026-12-10T16:00:00Z', '2026-12-10T16:30:00Z')).toBe('Thu 16:00 to 16:30')
  })
})

describe('euro', () => {
  it('shows whole euro without cents, other amounts with them and nothing as free', () => {
    expect(euro(5400)).toBe('€54')
    expect(euro(450)).toBe('€4.50')
    expect(euro(0)).toBe('Free')
  })
  it('shows a total of nothing as €0, because a total is not a price', () => {
    expect(sum(0)).toBe('€0')
    expect(sum(1800)).toBe('€18')
  })
})

describe('when', () => {
  it('says a collection as a day and a time on the 24-hour clock', () => {
    expect(when('2030-01-03T16:00:00Z')).toBe('Thursday at 16:00')
    expect(when('2030-01-03T09:30:00Z')).toBe('Thursday at 09:30')
  })
})
