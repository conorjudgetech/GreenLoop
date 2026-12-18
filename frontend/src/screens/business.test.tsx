import { render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { api, type BusinessPage } from '../api'
import { BusinessScreen } from './Business'

vi.mock('../auth', () => ({ useAuth: () => ({ me: { id: 'a', name: 'Áine’s Café', kind: 'business', area: 'Stoneybatter' } }) }))
vi.mock('../ui/Map', () => ({ LoopMap: () => null }))
vi.mock('../api', async (orig) => {
  const real = await orig<typeof import('../api')>()
  return { ...real, api: { business: vi.fn(), loop: vi.fn() } }
})
const m = vi.mocked(api, true)

const frank: BusinessPage = {
  id: 'g1', name: 'Frank’s Mushrooms', kind: 'business', area: 'Drumcondra', face_url: null, member_since: '2026-03-04T10:00:00Z',
  handovers: 9, with_you: 2, requests: 1,
  listings: [{ id: 'l7', title: 'Mushroom crates', quantity: 6, unit: 'pieces', price_cents: 150, photo_url: null, category: 'packaging_containers' }],
}

function open(page: BusinessPage) {
  m.business.mockResolvedValue(page)
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[`/businesses/${page.id}`]}><Routes><Route path="/businesses/:id" element={<BusinessScreen />} /></Routes></MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  m.loop.mockResolvedValue({ me: { id: 'a', name: 'Áine’s Café', area: 'Stoneybatter', lat: 53.3535, lon: -6.285 }, links: [], nearby: [] })
})

describe('Business page', () => {
  it('shows the name, kind, area, month joined, handovers and open requests', async () => {
    open(frank)
    expect(await screen.findByRole('heading', { name: 'Frank’s Mushrooms' })).toBeInTheDocument()
    expect(m.business).toHaveBeenCalledWith('g1')
    expect(screen.getByText('Business, Drumcondra')).toBeInTheDocument()
    const rows = ['Member since', 'Handovers with you', 'Handovers in total', 'Open requests'].map((label) => screen.getByText(label).parentElement?.textContent)
    expect(rows).toEqual(['Member sinceMarch 2026', 'Handovers with you2', 'Handovers in total9', 'Open requests1'])
  })

  it('lists each live listing as a row that opens it', async () => {
    open(frank)
    const listings = await screen.findByRole('list')
    const row = within(listings).getByRole('link')
    expect(row).toHaveAttribute('href', '/browse/l7')
    expect(row).toHaveTextContent('6 mushroom cratesPackaging€1.50 each')
  })

  it('calls an organisation an organisation and says when nothing is listed', async () => {
    open({ ...frank, kind: 'charity', name: 'Inner City Helping Homeless', listings: [] })
    expect(await screen.findByText('Organisation, Drumcondra')).toBeInTheDocument()
    expect(screen.getByText('None listed')).toBeInTheDocument()
  })
})
