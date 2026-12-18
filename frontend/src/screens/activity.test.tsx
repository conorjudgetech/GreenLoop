import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { api, type Impact } from '../api'
import { ActivityScreen } from './Activity'

vi.mock('../auth', () => ({ useAuth: () => ({ me: { id: 'a', name: 'Áine’s Café', kind: 'business', area: 'Stoneybatter' } }) }))
vi.mock('../ui/Map', () => ({ LoopMap: () => <div aria-label="Partners map" role="img" /> }))
vi.mock('../api', async (orig) => {
  const real = await orig<typeof import('../api')>()
  return { ...real, api: { impact: vi.fn(), loop: vi.fn(), exportImpact: vi.fn() } }
})
const m = vi.mocked(api, true)

const year: Impact = {
  completed: 14, kg_diverted: 46, kg_co2e_avoided: 15, euro_reclaimed_cents: 2400, donated_count: 10, factor_source: '',
  by_month: [{ month: '2026-09', kg: 6, euro_cents: 0 }, { month: '2026-12', kg: 12, euro_cents: 0 }],
  by_item: [{ item: 'Coffee grounds', kg: 18 }, { item: 'Serving boards', kg: 16 }],
  partners: [{ name: 'Frank’s Mushrooms', kind: 'business', face_url: null, count: 9 }, { name: 'Seán’s Workshop', kind: 'business', face_url: null, count: 1 }],
  history: [
    { id: 'h1', at: '2026-12-10T11:00:00Z', item: 'Serving boards', quantity: 8, unit: 'pieces', partner: 'Seán’s Workshop', role: 'bought', price_cents: 7200, kg: 16 },
    { id: 'h2', at: '2026-12-10T09:00:00Z', item: 'Spent coffee grounds', quantity: 2, unit: 'kg', partner: 'Frank’s Mushrooms', role: 'given', price_cents: 0, kg: 2 },
    { id: 'h3', at: '2026-12-09T17:00:00Z', item: 'Croissant bags', quantity: 4, unit: 'pieces', partner: 'the public', role: 'sold', price_cents: 800, kg: 1 },
  ],
}

function open() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><ActivityScreen /></MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  m.impact.mockResolvedValue(year)
  m.loop.mockResolvedValue({ me: { id: 'a', name: 'Áine’s Café', area: 'Stoneybatter', lat: 53.3535, lon: -6.285 }, links: [], nearby: [] })
})

describe('Activity', () => {
  it('opens on the year with the four totals', async () => {
    open()
    expect(await screen.findByText('46 kg')).toBeInTheDocument()
    expect(m.impact).toHaveBeenCalledWith('year')
    expect(screen.getByRole('radio', { name: 'Year' })).toHaveAttribute('aria-checked', 'true')
    for (const [value, label] of [['15 kg', 'CO₂e avoided'], ['€24', 'Earned'], ['14', 'Handovers'], ['46 kg', 'Kept from waste']]) {
      expect(screen.getByText(label).previousSibling).toHaveTextContent(value)
    }
  })

  it('asks for the month or all time from the switch', async () => {
    open()
    await screen.findByText('46 kg')
    await userEvent.click(screen.getByRole('radio', { name: 'Month' }))
    await waitFor(() => expect(m.impact).toHaveBeenLastCalledWith('month'))
    await userEvent.click(screen.getByRole('radio', { name: 'All' }))
    await waitFor(() => expect(m.impact).toHaveBeenLastCalledWith('all'))
  })

  it('marks each row of History sold, bought or given, with its price and date', async () => {
    open()
    expect(await screen.findByText('Bought from Seán’s Workshop')).toBeInTheDocument()
    expect(screen.getByText('Given to Frank’s Mushrooms')).toBeInTheDocument()
    expect(screen.getByText('Sold to the public')).toBeInTheDocument()
    expect(screen.getByText('8 serving boards')).toBeInTheDocument()
    expect(screen.getByText('€72').nextSibling).toHaveTextContent('10 Dec')
  })

  it('opens a partner’s page from their name and the deal from the row', async () => {
    m.impact.mockResolvedValue({ ...year, partners: [{ ...year.partners![1], id: 'w1' }], history: [{ ...year.history![0], partner_id: 'w1' }] })
    open()
    const [partner, named] = await screen.findAllByRole('link', { name: 'Seán’s Workshop' })
    expect([partner, named].map((a) => a.getAttribute('href'))).toEqual(['/businesses/w1', '/businesses/w1'])
    expect(screen.getByRole('link', { name: '8 serving boards' })).toHaveAttribute('href', '/deals/h1')
  })

  it('downloads the CSV for the chosen period from Export', async () => {
    const blob = new Blob(['Date\n'], { type: 'text/csv' })
    m.exportImpact.mockResolvedValue({ name: 'greenloop-activity-2026-12.csv', blob })
    const made = vi.fn(() => 'blob:export')
    Object.assign(URL, { createObjectURL: made, revokeObjectURL: vi.fn() })
    const clicked: HTMLAnchorElement[] = []
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) { clicked.push(this) })
    open()
    await userEvent.click(await screen.findByRole('radio', { name: 'Month' }))
    await userEvent.click(screen.getByRole('button', { name: 'Export' }))
    await waitFor(() => expect(clicked).toHaveLength(1))
    expect(m.exportImpact).toHaveBeenCalledWith('month')
    expect(made).toHaveBeenCalledWith(blob)
    expect([clicked[0].download, clicked[0].getAttribute('href')]).toEqual(['greenloop-activity-2026-12.csv', 'blob:export'])
  })

  it('says a free item was received from the giver', async () => {
    m.impact.mockResolvedValue({ ...year, history: [{ ...year.history![1], role: 'received' }] })
    open()
    expect(await screen.findByText('Received from Frank’s Mushrooms')).toBeInTheDocument()
  })

  it('keeps only the rows the chip asks for', async () => {
    open()
    await screen.findByText('Bought from Seán’s Workshop')
    await userEvent.click(screen.getByRole('button', { name: 'Given' }))
    expect(screen.queryByText('Bought from Seán’s Workshop')).not.toBeInTheDocument()
    expect(screen.getByText('Given to Frank’s Mushrooms')).toBeInTheDocument()
  })

  it('has the tiles By month, By item and Partners in one column with no map', async () => {
    open()
    await screen.findByText('46 kg')
    const months = screen.getAllByRole('region', { name: 'By month' })[0]
    expect(within(months).getByLabelText('Sep: 6 kg')).toBeInTheDocument()
    expect(within(screen.getAllByRole('region', { name: 'By item' })[0]).getByText('18 kg')).toBeInTheDocument()
    expect(within(screen.getAllByRole('region', { name: 'Partners' })[0]).getAllByText('9 handovers')[0]).toBeInTheDocument()
    expect(screen.queryByRole('img', { name: 'Partners map' })).not.toBeInTheDocument()
    expect(screen.getAllByRole('region', { name: 'By month' })).toHaveLength(1)
  })

  it('gives each partner its area, what was exchanged, the handovers and the kilograms', async () => {
    m.impact.mockResolvedValue({ ...year, partners: [{ name: 'Frank’s Mushrooms', kind: 'business', face_url: null, count: 9, area: 'Drumcondra', kg: 18, items: ['Coffee grounds'] }] })
    open()
    const partners = within((await screen.findAllByRole('region', { name: 'Partners' }))[0])
    for (const text of ['Drumcondra', 'Coffee grounds', '9 handovers', '18 kg']) expect(partners.getByText(text)).toBeInTheDocument()
  })

  it('copes when the API has not yet sent the tiles or History', async () => {
    m.impact.mockResolvedValue({ ...year, by_item: undefined, partners: undefined, history: undefined })
    open()
    expect((await screen.findAllByText('None yet')).length).toBeGreaterThanOrEqual(3)
  })
})
