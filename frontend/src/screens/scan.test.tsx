import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { api, type Bag, type DealDetail } from '../api'
import { passIn, ScanScreen } from './Scan'

vi.mock('../auth', () => ({ useAuth: () => ({ me: { id: 'w1', name: "Seán's Workshop", area: 'The Liberties' }, logout: vi.fn() }) }))
vi.mock('../api', async (orig) => {
  const real = await orig<typeof import('../api')>()
  return { ...real, api: Object.fromEntries(['deal', 'scan', 'bag', 'collectBag', 'loop'].map((f) => [f, vi.fn()])) }
})
const m = vi.mocked(api, true)

const deal = {
  id: 'd9', listing_id: 'l9', seller_id: 'w1', buyer_id: 'a1', quantity: 8, price_cents: 7200, pickup_at: '2030-01-03T16:00:00Z', mode: 'agent', status: 'paid',
  seller_approved_at: null, buyer_approved_at: null, created_at: '2030-01-01T11:20:00Z', completed_at: null, role: 'seller', next: 'scan', needs_you: false,
  listing: { id: 'l9', title: 'Serving boards', unit: 'pieces', photo_url: null, description: '', condition: 'Imperfect', category: 'furniture_equipment', quantity: 8, price_cents: 1000 },
  other: { id: 'a1', name: "Áine's Café", area: 'Stoneybatter', distance_km: 2.3, handovers: 0, partner: false }, events: [],
} as DealDetail
const bag = { id: 'b1', business_id: 'a1', title: 'Croissant bag', price_cents: 200, worth_cents: 600, quantity: 4, collect_from: '2030-01-01T17:00:00Z', collect_to: '2030-01-01T18:00:00Z', photo_url: null, status: 'open', reserved: 1, left: 3, collected: 0, orders: [] } as Bag & { orders: [] }

const show = (path: string) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[path]}>
      <Routes><Route path="/scan/bags/:bag" element={<ScanScreen />} /><Route path="/scan/:id" element={<ScanScreen />} /></Routes>
    </MemoryRouter>
  </QueryClientProvider>,
)

beforeEach(() => {
  vi.clearAllMocks()
  m.deal.mockResolvedValue(deal)
  m.bag.mockResolvedValue(bag)
})

describe('reading a pass', () => {
  it('knows a deal\'s pass from a bag order\'s pass', () => {
    expect(passIn('https://greenloop.example/scan/d9?code=4821')).toEqual({ kind: 'deal', id: 'd9', code: '4821' })
    expect(passIn('/scan/bags/b1?code=0042')).toEqual({ kind: 'bag', id: 'b1', code: '0042' })
    expect(passIn('/scan/d9?code=12')).toBeNull()
    expect(passIn('not a pass')).toBeNull()
  })
})

describe('Scan', () => {
  it('finishes the handover of a deal when its pass is opened', async () => {
    m.scan.mockResolvedValue({ ...deal, status: 'completed' })
    show('/scan/d9?code=4821')
    await waitFor(() => expect(m.scan).toHaveBeenCalledWith('d9', '4821'))
    expect(await screen.findByRole('heading', { name: 'Handover' })).toBeInTheDocument()
    expect(screen.getByText('€72')).toBeInTheDocument()
  })
  it('collects a bag order when its pass is opened', async () => {
    m.collectBag.mockResolvedValue({ id: 'o1', bag_id: 'b1', email: 'john@example.ie', status: 'collected', created_at: '', paid_at: '', collected_at: '' })
    show('/scan/bags/b1?code=4821')
    await waitFor(() => expect(m.collectBag).toHaveBeenCalledWith('b1', '4821'))
    expect(await screen.findByRole('heading', { name: 'Handover' })).toBeInTheDocument()
    expect(screen.getByText('Croissant bag')).toBeInTheDocument()
  })
  it('takes the code typed in when the camera cannot read the pass', async () => {
    m.scan.mockResolvedValue({ ...deal, status: 'completed' })
    show('/scan/d9')
    expect(await screen.findByText("Áine's Café")).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Enter the code' }))
    await userEvent.type(screen.getByLabelText('Code'), '4821')
    await userEvent.click(screen.getByRole('button', { name: 'Done' }))
    expect(m.scan).toHaveBeenCalledWith('d9', '4821')
  })
})
