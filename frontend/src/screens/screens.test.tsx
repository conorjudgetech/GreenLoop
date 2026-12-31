// See also: https://testing-library.com/docs/queries/byrole/
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { api, type DealCard, type DealDetail, type Rules, type Today, type Wanted } from '../api'
import { DealScreen, HistoryScreen, PassScreen } from './Deal'
import { HomeScreen } from './Home'
import { when } from '../fmt'
import { SettingsScreen } from './Settings'

const auth = vi.hoisted(() => ({ me: { id: 's1', name: "Áine's Café", kind: 'business', area: 'Stoneybatter', card_brand: null as string | null, card_last4: null as string | null } }))
vi.mock('../auth', () => ({ useAuth: () => ({ me: auth.me, logout: vi.fn() }) }))
vi.mock('../api', async (orig) => {
  const real = await orig<typeof import('../api')>()
  const fns = ['places', 'updateMe', 'pass', 'handover', 'editListing', 'publish', 'withdraw', 'today', 'loop', 'approve', 'cancel', 'deal', 'rules', 'saveRules', 'wants', 'deleteWant', 'say', 'addWant', 'listSignal', 'bagSignal', 'draft', 'connections', 'startCard', 'removeCard', 'finishCard', 'bags', 'passkeys', 'startPayouts', 'syncSquare', 'deleteMe', 'makeAssistantLink', 'turnOffAssistant', 'changeFace', 'removeFace', 'addDevice', 'removeDevice', 'courier', 'courierQuote', 'bookCourier', 'moveCourier', 'cancelCourier']
  return { ...real, api: Object.fromEntries(fns.map((f) => [f, vi.fn()])) }
})
const m = vi.mocked(api, true)

const card: DealCard = {
  id: 'd1', listing_id: 'l1', seller_id: 's1', buyer_id: 'b1', quantity: 12, price_cents: 5400, pickup_at: '2026-12-10T16:00:00Z', mode: 'agent', status: 'agreed',
  seller_approved_at: null, buyer_approved_at: '2026-12-01T18:05:00Z', created_at: '2026-12-01T18:05:00Z', completed_at: null, role: 'seller', next: 'approve',
  listing: { id: 'l1', title: 'Glass keep cups', unit: 'pieces', photo_url: null, description: 'Clean, with lids', condition: 'Good', category: 'packaging_containers', quantity: 12, price_cents: 500 },
  other: { id: 'b1', name: 'Liberties Candle Co', area: 'The Liberties', distance_km: 1.4, handovers: 3, partner: false }, needs_you: true,
}
const detail: DealDetail = {
  ...card,
  events: [
    { id: 'e1', deal_id: 'd1', at: '2026-12-01T18:04:00Z', actor: 'buyer_agent', kind: 'offer', text: 'Offered €48 for 12 keep cups (€4 each).', data: { price_cents: 4800, quantity: 12 } },
    { id: 'e2', deal_id: 'd1', at: '2026-12-01T18:05:00Z', actor: 'guard', kind: 'blocked', text: "Blocked: €4.00 each is under Áine's Café's floor of €4.50 each.", data: {} },
  ],
}
const rules: Rules = {
  floor_percent: 90, monthly_budget_cents: 10000, max_distance_km: 5, auto_approve_donations: false,
  auto_approve_free: true, auto_list_signals: true, bin_full_kg: 2,
}
const day: Today = {
  needs_you: [card], collections: [], suggestions: [],
}
const boards: Wanted = { text: 'Serving boards', category: 'furniture_equipment', quantity: 8, max_price_cents: 900 }

const Address = () => <p data-testid="address">{useLocation().pathname + useLocation().search}</p>

function show(path: string, route: string, ui: React.ReactElement) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}><Routes><Route path={route} element={ui} /><Route path="*" element={null} /></Routes><Address /></MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  m.loop.mockResolvedValue({ me: { id: 's1', name: "Áine's Café", area: 'Stoneybatter', lat: 53.3535, lon: -6.285 }, links: [], nearby: [] })
  m.wants.mockResolvedValue([])
  m.bags.mockResolvedValue([])
  m.passkeys.mockResolvedValue([])
  m.courier.mockResolvedValue(null)
  m.courierQuote.mockResolvedValue({ price_cents: 950, currency: 'EUR', pickup_eta: '2030-01-03T16:00:00Z', delivery_eta: '2030-01-03T16:40:00Z' })
})

describe('Home', () => {
  const open = () => show('/home', '/home', <HomeScreen />)
  const grounds: DealCard = {
    ...card, id: 'd5', quantity: 2, price_cents: 0, pickup_at: '2030-01-03T16:00:00Z',
    listing: { ...card.listing, title: 'Spent coffee grounds', unit: 'kg', category: 'horticulture_organic', origin: { kind: 'bin', name: 'Bin 1' } },
    other: { id: 'g1', name: "Frank's Mushrooms", area: 'Drumcondra', distance_km: 2.7, handovers: 0, partner: false },
    steps: [
      { key: 'listed', state: 'done', at: '2030-01-01T09:14:00Z', text: 'Bin 1 full at 2.1 kg', detail: [] },
      { key: 'matched', state: 'done', at: '2030-01-01T09:14:00Z', text: "Frank's Mushrooms asked for coffee grounds", detail: [] },
      { key: 'agreed', state: 'done', at: '2030-01-01T09:14:00Z', text: 'Free', detail: [] },
      { key: 'approved', state: 'current', at: null, text: '', detail: [] },
      { key: 'done', state: 'waiting', at: null, text: '', detail: [] },
    ],
    offers: { count: 1, blocked: 0 }, handover: 'collect',
  }

  it('greets the owner and gives one card for what needs them, with where it came from', async () => {
    m.today.mockResolvedValue({ ...day, needs_you: [grounds] })
    open()
    expect(await screen.findByText('2 kg spent coffee grounds')).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(/Áine\./)
    expect(screen.getByRole('link', { name: "Frank's Mushrooms" }).closest('p')).toHaveTextContent("Frank's Mushrooms, Drumcondra")
    expect(screen.getByText('Free, Thursday at 16:00')).toBeInTheDocument()
    expect(screen.getByText('From Bin 1, Raspberry Pi')).toBeInTheDocument()
    expect(within(screen.getByRole('heading', { name: /Needs you/ })).getByText('1')).toHaveClass('bg-amber-deep')
  })
  it('opens the card to the five steps with the one waiting on the owner in amber', async () => {
    m.today.mockResolvedValue({ ...day, needs_you: [grounds] })
    open()
    await userEvent.click(await screen.findByRole('button', { name: 'Steps' }))
    expect(screen.getByText('Bin 1 full at 2.1 kg')).toBeInTheDocument()
    expect(screen.getByText('Needs you', { selector: 'em' })).toHaveClass('text-amber-deep')
    expect(screen.getByText('Done')).toBeInTheDocument()
  })
  it('says the buyer\'s card came from their request', async () => {
    m.today.mockResolvedValue({ ...day, needs_you: [{ ...card, role: 'buyer' }] })
    open()
    expect(await screen.findByText('From your request')).toBeInTheDocument()
    expect(screen.getByText(/€54, /)).toBeInTheDocument()
  })
  it('approves a deal from the card with one tap', async () => {
    m.today.mockResolvedValue(day)
    m.approve.mockResolvedValue({ deal: card })
    open()
    await userEvent.click(await screen.findByRole('button', { name: 'Approve' }))
    expect(m.approve).toHaveBeenCalledWith('d1')
  })
  it('offers what the till found at closing as bags for the public and opens them on approval', async () => {
    const croissants = {
      id: 'g9', source: 'square' as const, item: 'Croissants', quantity: 8, unit: 'pieces', reason: 'left_at_close', status: 'new',
      bag: { title: 'Croissant bag', quantity: 4, price_cents: 200, worth_cents: 600, collect_from: '2030-01-03T17:30:00Z', collect_to: '2030-01-03T18:00:00Z', photo_url: null },
    }
    m.today.mockResolvedValue({ ...day, needs_you: [], suggestions: [croissants] })
    m.bagSignal.mockResolvedValue({} as never)
    open()
    expect(await screen.findByText('8 croissants')).toBeInTheDocument()
    expect(screen.getByText('For the public, in 4 bags')).toBeInTheDocument()
    expect(screen.getByText(/^€2 a bag, Thursday until /)).toBeInTheDocument()
    expect(screen.getByText('From the till, Square')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Approve' }))
    expect(m.bagSignal).toHaveBeenCalledWith('g9')
  })
  it('says all clear and leaves out sections with nothing in them', async () => {
    m.today.mockResolvedValue({ ...day, needs_you: [] })
    open()
    expect(await screen.findByText('All clear')).toBeInTheDocument()
    for (const name of ['Collections', 'In progress', 'Your listings', 'Your requests']) {
      expect(screen.queryByRole('heading', { name: new RegExp(`^${name}`) })).not.toBeInTheDocument()
    }
  })
  it('shows deals waiting on others, your listings and your requests, each opening its own page', async () => {
    m.today.mockResolvedValue({
      ...day, needs_you: [],
      in_progress: [{ deal_id: 'd7', title: '8 wooden crates', other: 'Cross Guns Hardware', selling: false, step: 3, waiting: 'Waiting for Cross Guns Hardware', price_cents: 1200, photo_url: null }],
      listings: [{ listing_id: 'l4', title: 'Standard Size Football', quantity: 1, unit: 'pieces', price_cents: 1150, photo_url: null, category: 'other', step: 1, status: 'Listed', at: new Date().toISOString() }],
      requests: [
        { want_id: 'w3', text: 'broken pallets', category: 'raw_materials', quantity: null, max_price_cents: 0, at: new Date().toISOString() },
        { want_id: 'w4', text: 'serving boards', category: 'furniture_equipment', quantity: null, max_price_cents: 1000, matched: true, at: new Date().toISOString() },
      ],
    })
    open()
    expect(await screen.findByRole('heading', { name: /^In progress/ })).toBeInTheDocument()
    expect(screen.getByText('serving boards').closest('a')).toHaveTextContent('Matched')
    expect(screen.getByText('Waiting for Cross Guns Hardware').closest('a')).toHaveAttribute('href', '/deals/d7')
    expect(screen.getByText('Standard Size Football').closest('a')).toHaveAttribute('href', '/listings/l4')
    expect(screen.getByText('Standard Size Football').closest('a')).toHaveTextContent('Listed')
    expect(screen.getByText('broken pallets').closest('a')).toHaveTextContent('Open')
    expect(screen.getByText('broken pallets').closest('a')).toHaveAttribute('href', '/requests/w3')
    expect(screen.getByText('Free only')).toBeInTheDocument()
  })
  it('opens the other party’s page from their name on a row and the deal from the rest', async () => {
    m.today.mockResolvedValue({
      ...day, needs_you: [],
      in_progress: [{ deal_id: 'd7', title: '8 wooden crates', other: 'Cross Guns Hardware', other_id: 'c9', selling: false, step: 3, waiting: 'Waiting for Cross Guns Hardware', price_cents: 1200, photo_url: null }],
    })
    open()
    expect(await screen.findByRole('link', { name: 'Cross Guns Hardware' })).toHaveAttribute('href', '/businesses/c9')
    expect(screen.getByRole('link', { name: '8 wooden crates' })).toHaveAttribute('href', '/deals/d7')
  })
  it('walks a new account through getting started and starts a request in the bar', async () => {
    m.today.mockResolvedValue({
      ...day, needs_you: [],
      start: { show: true, listed: true, asked: false },
    })
    open()
    expect(await screen.findByText('Get started')).toBeInTheDocument()
    expect(screen.getByText('1 of 2')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /Ask for something you need/ }))
    const bar = screen.getByRole('textbox', { name: 'Tell your agent' })
    expect(bar).toHaveValue('Find us ')
    expect(bar).toHaveFocus()
    expect(screen.queryByText(/Add a card|Set up payouts|Turn on notifications/)).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Hide' }))
    expect(screen.queryByText('Get started')).not.toBeInTheDocument()
  })
  it('opens the photo picker from the row for listing something', async () => {
    localStorage.clear()
    m.today.mockResolvedValue({
      ...day, needs_you: [],
      start: { show: true, listed: false, asked: false },
    })
    open()
    const row = await screen.findByRole('button', { name: /List something you don’t need/ })
    const opened = vi.spyOn(screen.getByLabelText('Choose a photo') as HTMLInputElement, 'click').mockImplementation(() => {})
    await userEvent.click(row)
    expect(opened).toHaveBeenCalled()
  })
  it('asks to turn on notifications once something is listed, and lets it wait', async () => {
    localStorage.clear()
    vi.stubGlobal('Notification', { permission: 'default', requestPermission: vi.fn() })
    vi.stubGlobal('PushManager', function PushManager() {})
    Object.defineProperty(navigator, 'serviceWorker', { value: { getRegistration: () => Promise.resolve(undefined) }, configurable: true })
    m.today.mockResolvedValue({ ...day, needs_you: [], start: { show: true, listed: true, asked: false } })
    open()
    expect(await screen.findByText('Get told when something needs you')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Turn on' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Not now' }))
    expect(screen.queryByText('Get told when something needs you')).not.toBeInTheDocument()
    Reflect.deleteProperty(navigator, 'serviceWorker')
    vi.unstubAllGlobals()
  })
  it('asks a business to set up payouts once it lists something with a price', async () => {
    localStorage.clear()
    m.startPayouts.mockResolvedValue({ url: '/settings?payouts=ready' })
    const chairs = { listing_id: 'l9', title: 'Café chairs', quantity: 6, unit: 'pieces', price_cents: 2000, photo_url: null, category: 'furniture_equipment', step: 1, status: 'Listed', at: new Date().toISOString() }
    m.today.mockResolvedValue({ ...day, needs_you: [], listings: [chairs], start: { show: true, listed: true, asked: false } })
    open()
    await userEvent.click(await screen.findByRole('button', { name: 'Set up' }))
    expect(m.startPayouts).toHaveBeenCalled()
  })
  it('puts a round in collections when there are several stops on a day', async () => {
    const stop = { deal_id: 'd2', title: '12 kg spent coffee grounds', name: 'Tern Roasters', area: 'Phibsborough', lat: 53.36, lon: -6.27, weight_kg: 12, price_cents: 0, pickup_at: '2026-12-10T16:00:00Z', new: false }
    const round = { day: '2026-12-10', collect: [stop, { ...stop, deal_id: 'd3', name: 'Oxlip Bakery' }], km: 5.2, kg: 24, hand_over: [] }
    m.today.mockResolvedValue({ ...day, needs_you: [], collections: [round] })
    open()
    expect(await screen.findByText('Thursday round')).toBeInTheDocument()
    expect(screen.getByText('2 stops, 24 kg')).toBeInTheDocument()
  })
  it('turns a sentence into a request card with a suggested limit, and saves it only when told to', async () => {
    m.today.mockResolvedValue({ ...day, needs_you: [] })
    m.say.mockResolvedValue({ kind: 'request', draft: { text: 'Need new serving boards', item: 'Serving boards', category: 'furniture_equipment', quantity: 8, limit_cents: 1000, suggested: true } })
    m.addWant.mockResolvedValue({ ...boards, id: 'w1', business_id: 's1', deal_id: 'd9' })
    open()
    await userEvent.type(await screen.findByRole('textbox', { name: 'Tell your agent' }), 'Need new serving boards{Enter}')
    expect(await screen.findByDisplayValue('Serving boards')).toBeInTheDocument()
    expect(screen.getByText('Limit, suggested')).toBeInTheDocument()
    expect(screen.getByDisplayValue('Up to €10')).toBeInTheDocument()
    expect(screen.getByText('From your words')).toBeInTheDocument()
    expect(within(screen.getByRole('heading', { name: /Needs you/ })).getByText('1')).toBeInTheDocument()
    expect(m.addWant).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(m.addWant).toHaveBeenCalledWith({ text: 'Serving boards', category: 'furniture_equipment', quantity: 8, max_price_cents: 1000 })
    expect(await screen.findByText('Saved. A match was found already.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'View' })).toHaveAttribute('href', '/deals/d9')
  })
  it('shows the agent\'s answer above the bar and saves nothing', async () => {
    m.today.mockResolvedValue({ ...day, needs_you: [] })
    m.say.mockResolvedValue({ kind: 'reply', text: 'Right now 1 needs you.' })
    open()
    await userEvent.type(await screen.findByRole('textbox', { name: 'Tell your agent' }), 'What is waiting on me?{Enter}')
    expect(await screen.findByText('Right now 1 needs you.')).toBeInTheDocument()
    expect(m.addWant).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(screen.queryByText('Right now 1 needs you.')).not.toBeInTheDocument()
  })
  it('drops the request card on Cancel without saving it', async () => {
    m.today.mockResolvedValue({ ...day, needs_you: [] })
    m.say.mockResolvedValue({ kind: 'request', draft: { text: 'boards', item: 'Serving boards', category: 'furniture_equipment', quantity: null, limit_cents: 900, suggested: false } })
    open()
    await userEvent.type(await screen.findByRole('textbox', { name: 'Tell your agent' }), 'boards{Enter}')
    expect(await screen.findByText('Limit')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByDisplayValue('Serving boards')).toBeNull()
    expect(m.addWant).not.toHaveBeenCalled()
  })
  it('says why the model set the condition and price when asked, and keeps a brand', async () => {
    const ball = { id: 'l8', seller_id: 's1', title: 'Football', description: '', category: 'other', quantity: 1, unit: 'pieces', condition: 'New', weight_kg: 0.4, price_cents: 3000, suggested_low_cents: 2000, suggested_high_cents: 4000, photo_url: null, source: 'photo', status: 'draft' as const, created_at: '2030-01-01T11:02:00Z', published_at: null, brand: 'Adidas Al Rihla', condition_reason: 'Clean panels and no scuffs.', price_reason: 'A match ball like this costs about €150 new.', ai_model: 'gpt-4.1-mini' }
    m.today.mockResolvedValue({ ...day, needs_you: [] })
    m.draft.mockResolvedValue({ drafts: [ball] })
    open()
    await userEvent.upload(await screen.findByLabelText('Choose a photo'), new File(['x'], 'ball.png', { type: 'image/png' }))
    expect(await screen.findByDisplayValue('Adidas Al Rihla')).toBeInTheDocument()
    expect(screen.queryByText(/costs about €150 new/)).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Why this price' }))
    expect(screen.getByText('A match ball like this costs about €150 new. Read by gpt-4.1-mini.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Why this condition' }))
    expect(screen.getByText('Clean panels and no scuffs. Read by gpt-4.1-mini.')).toBeInTheDocument()
    expect(screen.queryByText(/costs about €150 new/)).not.toBeInTheDocument()
  })
  it('turns a photo into a card whose fields the owner can change before it is listed', async () => {
    const pallets = { id: 'l7', seller_id: 's1', title: 'Broken pallets', description: '', category: 'raw_materials', quantity: 6, unit: 'pieces', condition: 'Imperfect', weight_kg: 90, price_cents: 0, suggested_low_cents: 0, suggested_high_cents: 0, photo_url: null, source: 'photo', status: 'draft' as const, created_at: '2030-01-01T11:02:00Z', published_at: null, origin: { kind: 'photo' as const, name: '' } }
    m.today.mockResolvedValue({ ...day, needs_you: [] })
    m.draft.mockResolvedValue({ drafts: [pallets] })
    m.editListing.mockResolvedValue({ ...pallets, quantity: 5 })
    m.publish.mockResolvedValue({ listing: pallets, deals: [] })
    open()
    await userEvent.upload(await screen.findByLabelText('Choose a photo'), new File(['x'], 'pallets.png', { type: 'image/png' }))
    expect(await screen.findByDisplayValue('Broken pallets')).toBeInTheDocument()
    expect(screen.getByText('From your photo')).toBeInTheDocument()
    const quantity = screen.getByDisplayValue('6')
    await userEvent.clear(quantity)
    await userEvent.type(quantity, '5')
    await userEvent.click(screen.getByRole('button', { name: 'Approve' }))
    await waitFor(() => expect(m.publish).toHaveBeenCalledWith('l7'))
    expect(m.editListing).toHaveBeenCalledWith('l7', expect.objectContaining({ quantity: 5 }))
    expect(screen.queryByDisplayValue('Broken pallets')).toBeNull()
    expect(await screen.findByText('Listed. It’s under Your listings.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'View' })).toHaveAttribute('href', '/listings/l7')
  })
})

describe('Deal', () => {
  const bought: DealDetail = {
    ...detail, role: 'buyer', quantity: 8, price_cents: 7200, pickup_at: '2030-01-03T16:00:00Z',
    listing: { ...detail.listing, title: 'Serving boards', unit: 'pieces' },
    other: { id: 'w1', name: "Seán's Workshop", area: 'The Liberties', distance_km: 2.3, handovers: 0, partner: false, face_url: '/seed/face-sean.jpg' },
    offers: { count: 4, blocked: 1 }, handover: 'collect',
    steps: [
      { key: 'listed', state: 'done', at: '2030-01-01T10:00:00Z', text: "Seán's Workshop, 8 boards at €10", detail: ['Listed by Seán from a photo', 'Oak and ash offcuts, imperfect, €10 each'] },
      { key: 'matched', state: 'done', at: '2030-01-01T11:20:00Z', text: 'Your request, up to €10 each', detail: ['You asked for 8 serving boards'] },
      { key: 'agreed', state: 'done', at: '2030-01-01T11:21:00Z', text: '€9 each', detail: [] },
      { key: 'approved', state: 'current', at: null, text: 'Seán approved', detail: [] },
      { key: 'done', state: 'waiting', at: null, text: '', detail: [] },
    ],
  }
  beforeEach(() => { m.deal.mockResolvedValue(detail); m.rules.mockResolvedValue(rules) })
  const open = () => show('/deals/d1', '/deals/:id', <DealScreen />)

  it('lays the deal out as a listing with the price and the seller with their face', async () => {
    m.deal.mockResolvedValue(bought)
    open()
    const heading = await screen.findByRole('heading', { name: '8 serving boards' })
    expect(within(heading.parentElement!).getByText('€72')).toBeInTheDocument()
    expect(within(heading.parentElement!).getByText('€9 each')).toBeInTheDocument()
    expect(screen.getByText('The Liberties, 2.3 km')).toBeInTheDocument()
    expect(document.querySelector('img[src="/seed/face-sean.jpg"]')).not.toBeNull()
    expect(screen.getByRole('link', { name: /Seán's Workshop/ })).toHaveAttribute('href', '/businesses/w1')
  })
  it('opens Listed to where it came from', async () => {
    m.deal.mockResolvedValue(bought)
    open()
    await userEvent.click(await screen.findByRole('button', { name: /^Listed/ }))
    expect(screen.getByText('Listed by Seán from a photo')).toBeInTheDocument()
    expect(screen.getByText('Needs you', { selector: 'em' })).toBeInTheDocument()
  })
  it('lays out each offer as who did what for how much, with what came of it under it', async () => {
    const moves = [
      { who: 'Your agent', action: 'Offer', amount: '€8 each', result: '' },
      { who: "Agent for Seán's Workshop", action: 'Accept', amount: '€8 each', result: "Blocked by the rules of Seán's Workshop" },
      { who: 'Your agent', action: 'Accept', amount: '€9 each', result: 'Agreed' },
    ]
    m.deal.mockResolvedValue({ ...bought, offers: { count: 3, blocked: 1, moves } })
    open()
    await userEvent.click(await screen.findByRole('button', { name: '3 offers, 1 blocked' }))
    const rows = within(screen.getByText('Offer €8 each').closest('ul')!).getAllByRole('listitem')
    expect(rows).toHaveLength(3)
    expect(rows[1]).toHaveTextContent("Agent for Seán's WorkshopAccept €8 each")
    expect(within(rows[1]).getByText("Blocked by the rules of Seán's Workshop")).toHaveClass('text-amber-deep')
    expect(within(rows[2]).getByText('Agreed')).toHaveClass('text-brand')
  })
  it('opens Rules to the viewer\'s own rules and says payment needs authentication', async () => {
    m.deal.mockResolvedValue(bought)
    open()
    await userEvent.click(await screen.findByRole('button', { name: /^Rules/ }))
    expect(screen.getByText('Your budget')).toBeInTheDocument()
    expect(screen.getByText('€100 a month')).toBeInTheDocument()
    expect(screen.getByText('Up to 5 km')).toBeInTheDocument()
    expect(screen.getByText(/^Seán.s rules$/)).toBeInTheDocument()
    expect(screen.getByText('Payment needs authentication')).toBeInTheDocument()
    expect(screen.queryByText(/Face ID/)).toBeNull()
  })
  it('adds the buyer\'s own limit to Rules when the deal carries it, so three of theirs passed', async () => {
    m.deal.mockResolvedValue({ ...bought, limit_cents: 1000 })
    open()
    const rules = await screen.findByRole('button', { name: /^Rules/ })
    expect(rules).toHaveTextContent('3 of yours passed')
    await userEvent.click(rules)
    expect(screen.getByText('Your limit')).toBeInTheDocument()
    expect(screen.getByText('Up to €10 each')).toBeInTheDocument()
  })
  it('leaves the tick off a rule the server says was not met', async () => {
    const checks = [{ name: 'Your limit', passed: true }, { name: 'Your budget', passed: true }, { name: 'Your distance', passed: false }]
    m.deal.mockResolvedValue({ ...bought, limit_cents: 1000, checks })
    open()
    const rules = await screen.findByRole('button', { name: /^Rules/ })
    expect(rules).toHaveTextContent('2 of yours passed')
    await userEvent.click(rules)
    expect(screen.getByText('Your distance').previousSibling).toContainElement(screen.getByLabelText('Not met'))
  })
  it('gives the seller their own floor for one unit when the deal carries it', async () => {
    m.deal.mockResolvedValue({ ...detail, floor_cents: 450 })
    open()
    await userEvent.click(await screen.findByRole('button', { name: /^Rules/ }))
    expect(screen.getByText('Your lowest price')).toBeInTheDocument()
    expect(screen.getByText('Your lowest price').nextSibling).toHaveTextContent('€4.50 each')
    expect(screen.queryByText('Your limit')).toBeNull()
  })
  it('collects by default with the distance and minutes, and lists couriers that open their own sites on Delivery', async () => {
    m.deal.mockResolvedValue(bought)
    m.handover.mockResolvedValue({ ...bought, handover: 'delivery' })
    open()
    expect(await screen.findByText('2.3 km, about 9 minutes')).toBeInTheDocument()
    expect(screen.getByText('Thursday at 16:00')).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: 'Collect' })).toHaveAttribute('aria-checked', 'true')
    expect(screen.queryByText('Gophr')).toBeNull()
    await userEvent.click(screen.getByRole('radio', { name: 'Delivery' }))
    expect(m.handover).toHaveBeenCalledWith('d1', 'delivery')
    expect(await screen.findByText('Gophr')).toBeInTheDocument()
    for (const name of ['Wheels We Deliver', 'An Post', 'DPD']) {
      const book = screen.getByRole('link', { name: `Book ${name}` })
      expect(book).toHaveAttribute('target', '_blank')
      expect(book.getAttribute('href')).toMatch(/^https:\/\//)
    }
  })
  it('calls a reservation a fixed price and checks only the rules that apply to it, each opening Rules', async () => {
    m.deal.mockResolvedValue({ ...bought, mode: 'manual', offers: { count: 0, blocked: 0 } })
    open()
    expect(await screen.findByText('Fixed price')).toBeInTheDocument()
    await userEvent.click(await screen.findByRole('button', { name: /^Rules/ }))
    expect(screen.getByRole('link', { name: /You reserved it/ })).toHaveAttribute('href', '/settings#rules')
    expect(screen.queryByText('Your budget')).not.toBeInTheDocument()
  })
  it('copies the collection details when a courier is booked', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    m.deal.mockResolvedValue({ ...bought, handover: 'delivery', weight_kg: 12, other: { ...bought.other, address: 'Clanbrassil Street Lower, Dublin 8' } })
    open()
    const book = await screen.findByRole('link', { name: 'Book DPD' })
    book.addEventListener('click', (e) => e.preventDefault())
    await userEvent.click(book)
    const job = writeText.mock.calls[0][0] as string
    expect(job.split('\n')[0]).toBe(`Collect from: ${bought.other.name}, Clanbrassil Street Lower, Dublin 8`)
    expect(job).toContain('Item: 8 serving boards, about 12 kg')
    expect(await screen.findByText('The collection details are copied. Paste them into DPD’s booking form.')).toBeInTheDocument()
  })
  it('quotes Gophr for a delivery and books it once the deal is paid', async () => {
    const booked = { price_cents: 950, currency: 'EUR', pickup_eta: '2030-01-03T16:00:00Z', delivery_eta: '2030-01-03T16:40:00Z', status: 'booked' as const, tracker_url: null, test: true }
    m.bookCourier.mockResolvedValue(booked)
    m.deal.mockResolvedValue({ ...bought, status: 'paid', handover: 'delivery' })
    open()
    expect(await screen.findByText(`€9.50, ${when('2030-01-03T16:40:00Z')}`)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Book' }))
    expect(m.bookCourier).toHaveBeenCalledWith('d1')
    expect(await screen.findByText('Booked')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Book' })).toBeNull()
  })
  it('lets the buyer cancel a booked courier and book again', async () => {
    m.courier.mockResolvedValue({ price_cents: 950, currency: 'EUR', pickup_eta: null, delivery_eta: null, status: 'booked', tracker_url: null, test: true })
    m.cancelCourier.mockResolvedValue({ price_cents: 950, currency: 'EUR', pickup_eta: null, delivery_eta: null, status: 'cancelled', tracker_url: null, test: true })
    m.deal.mockResolvedValue({ ...bought, status: 'paid', next: 'show_pass', handover: 'delivery' })
    open()
    expect(await screen.findByText('Booked')).toBeInTheDocument()
    m.courier.mockResolvedValue(null)
    await userEvent.click(screen.getByRole('button', { name: 'Cancel Gophr' }))
    expect(m.cancelCourier).toHaveBeenCalledWith('d1')
    expect(await screen.findByRole('button', { name: 'Book' })).toBeEnabled()
  })
  it('keeps Book off until the deal is paid', async () => {
    m.deal.mockResolvedValue({ ...bought, handover: 'delivery' })
    open()
    await screen.findByText(`€9.50, ${when('2030-01-03T16:40:00Z')}`)
    expect(screen.queryByRole('button', { name: 'Book' })).toBeNull()
  })
  it('shows the seller the courier’s status and no way to move it along', async () => {
    const booked = { price_cents: 950, currency: 'EUR', pickup_eta: null, delivery_eta: null, status: 'booked' as const, tracker_url: 'https://gophr.com/track/abc', test: true }
    m.courier.mockResolvedValue(booked)
    m.deal.mockResolvedValue({ ...bought, role: 'seller', status: 'paid', handover: 'delivery' })
    open()
    expect(await screen.findByText('Booked')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Track' })).toHaveAttribute('href', 'https://gophr.com/track/abc')
    expect(m.courierQuote).not.toHaveBeenCalled()
    expect(screen.queryByRole('button', { name: 'Progress' })).toBeNull()
  })
  it('lets the buyer move a test booking along', async () => {
    const booked = { price_cents: 950, currency: 'EUR', pickup_eta: null, delivery_eta: null, status: 'booked' as const, tracker_url: null, test: true }
    m.courier.mockResolvedValue(booked)
    m.moveCourier.mockResolvedValue({ ...booked, status: 'collected' })
    m.deal.mockResolvedValue({ ...bought, status: 'paid', handover: 'delivery' })
    open()
    await userEvent.click(await screen.findByRole('button', { name: 'Progress' }))
    expect(await screen.findByText('Collected')).toBeInTheDocument()
  })
  it('keeps Delivered on a deal Gophr has delivered and offers no other courier', async () => {
    m.courier.mockResolvedValue({ price_cents: 950, currency: 'EUR', pickup_eta: null, delivery_eta: null, status: 'delivered', tracker_url: null, test: true })
    m.deal.mockResolvedValue({ ...bought, status: 'completed', handover: 'delivery' })
    open()
    expect(await screen.findByText('Delivered')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Progress' })).toBeNull()
    expect(screen.queryByText('DPD')).toBeNull()
    expect(m.courierQuote).not.toHaveBeenCalled()
  })
  it('lets only the buyer choose between Collect and Delivery', async () => {
    m.deal.mockResolvedValue({ ...bought, role: 'seller' })
    open()
    expect(await screen.findByText('2.3 km, about 9 minutes')).toBeInTheDocument()
    expect(screen.queryByRole('radio', { name: 'Delivery' })).toBeNull()
  })
  it('approves with a button that carries no amount', async () => {
    m.approve.mockResolvedValue({ deal: card })
    open()
    await userEvent.click(await screen.findByRole('button', { name: 'Approve' }))
    expect(m.approve).toHaveBeenCalledWith('d1')
  })
  it('asks before declining', async () => {
    m.cancel.mockResolvedValue(card)
    open()
    await userEvent.click(await screen.findByRole('button', { name: 'Decline' }))
    expect(m.cancel).not.toHaveBeenCalled()
    await userEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Decline' }))
    expect(m.cancel).toHaveBeenCalledWith('d1')
  })
  it('shows the deal as held straight after Approve when the card is held at once', async () => {
    const owed: DealDetail = { ...detail, role: 'buyer', status: 'approved', next: 'pay', needs_you: true }
    m.deal.mockReset()
    m.deal.mockResolvedValueOnce(owed).mockReturnValue(new Promise(() => {}))
    m.approve.mockResolvedValue({ deal: { ...owed, status: 'paid', next: 'show_pass', needs_you: false } })
    open()
    await userEvent.click(await screen.findByRole('button', { name: 'Pay' }))
    expect(await screen.findByText('Held')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Pass' })).toBeInTheDocument()
  })
  it('shows the buyer\'s pass with the item, both sides, the collection, the price and its number', async () => {
    m.deal.mockResolvedValue({ ...detail, role: 'buyer', status: 'paid', next: 'show_pass', needs_you: false, pickup_at: '2030-01-03T16:00:00Z' })
    m.pass.mockResolvedValue({ code: '4821', scan_url: '/scan/d1?code=4821', number: 'GL-2801-7K4Q', item: '12 glass keep cups', from: 'Liberties Candle Co', to: "Áine's Café" })
    show('/deals/d1/pass', '/deals/:id/pass', <PassScreen />)
    expect(await screen.findByRole('heading', { name: '12 glass keep cups' })).toBeInTheDocument()
    expect(screen.getByText('GL 2801 7K4Q')).toBeInTheDocument()
    expect(screen.getByText('Thursday at 16:00')).toBeInTheDocument()
    expect(screen.getByText('€54')).toBeInTheDocument()
    expect(screen.getByText('Payment is taken when this is scanned')).toBeInTheDocument()
  })
  it('gives the amounts in a free deal\'s history their unit', async () => {
    const moved = (id: string, actor: string, kind: string) => ({ id, deal_id: 'd1', at: '2026-12-01T18:04:00Z', actor, kind, text: '', data: { price_cents: 0, quantity: 2 } })
    m.deal.mockResolvedValue({ ...detail, price_cents: 0, listing: { ...detail.listing, unit: 'kg' }, events: [moved('e1', 'buyer_agent', 'offer'), moved('e2', 'seller_agent', 'accepted')] })
    show('/deals/d1/history', '/deals/:id/history', <HistoryScreen />)
    expect(await screen.findByText('Their agent asked for 2 kg, free')).toBeInTheDocument()
    expect(screen.getByText('Free for 2 kg')).toBeInTheDocument()
  })
  it('keeps the move the rule check blocked in the history', async () => {
    show('/deals/d1/history', '/deals/:id/history', <HistoryScreen />)
    expect(await screen.findByText('Their agent offered €4 each')).toBeInTheDocument()
    expect(screen.getByText('Blocked by the rule check')).toBeInTheDocument()
    expect(screen.getByText("€4.00 each is under Áine's Café's floor of €4.50 each")).toBeInTheDocument()
  })
  it('opens the history from the deal', async () => {
    show('/deals/d1', '/deals/:id', <DealScreen />)
    expect(await screen.findByRole('link', { name: 'History' })).toHaveAttribute('href', '/deals/d1/history')
  })
  it('shows a reservation that waits for the buyer as Reserved in the history', async () => {
    const reserved = { id: 'e7', deal_id: 'd1', at: '2026-12-01T18:05:00Z', actor: 'buyer', kind: 'reserved', text: 'Reserved 10 hessian coffee sacks for €30.00.', data: {} }
    m.deal.mockResolvedValue({ ...detail, events: [reserved] })
    show('/deals/d1/history', '/deals/:id/history', <HistoryScreen />)
    expect(await screen.findByText('Reserved')).toBeInTheDocument()
    expect(screen.getByText('10 hessian coffee sacks for €30.00')).toBeInTheDocument()
  })
  it('says which move was blocked and by whose agent when the history has it', async () => {
    const blocked = { id: 'e9', deal_id: 'd1', at: '2026-12-01T18:05:00Z', actor: 'guard', kind: 'blocked', text: "Blocked by the rules of Seán's Workshop.", data: { rule: 'floor', side: 'buyer', move: { action: 'accept', price_cents: 6400, quantity: 8 } } }
    m.deal.mockResolvedValue({ ...detail, events: [blocked] })
    show('/deals/d1/history', '/deals/:id/history', <HistoryScreen />)
    expect(await screen.findByText(/agent accepted €8 each$/)).toBeInTheDocument()
    expect(screen.getByText("Blocked by the rules of Seán's Workshop")).toBeInTheDocument()
  })
})

describe('The agent\'s rules in Settings', () => {
  const open = () => show('/settings', '/settings', <SettingsScreen />)
  beforeEach(() => { m.connections.mockResolvedValue([]); m.rules.mockResolvedValue(rules) })

  it('saves the whole rule set when one rule changes', async () => {
    m.saveRules.mockImplementation(async (r) => r)
    open()
    const sales = await screen.findByRole('switch', { name: 'Sales at my price' })
    expect(sales).toHaveAttribute('aria-checked', 'false')
    await userEvent.click(sales)
    await waitFor(() => expect(m.saveRules).toHaveBeenCalledWith({ ...rules, auto_approve_sales: true }))
    expect(screen.getByRole('switch', { name: 'Sales at my price' })).toHaveAttribute('aria-checked', 'true')
  })
  it('has no switch to turn the agent off and no rule sending food to charities first', async () => {
    open()
    await screen.findByRole('switch', { name: 'Free items' })
    expect(screen.queryByRole('switch', { name: 'Agent' })).toBeNull()
    expect(screen.queryByText(/charities first/i)).toBeNull()
  })
  it('says payment needs authentication, with no switch for it', async () => {
    open()
    expect(await screen.findByText('Payment needs authentication')).toBeInTheDocument()
    expect(screen.getByText('Locked')).toBeInTheDocument()
    expect(screen.queryByRole('switch', { name: /payment/i })).toBeNull()
  })
  it('reads the budget as euros and saves it in cents', async () => {
    m.saveRules.mockImplementation(async (r) => r)
    open()
    const budget = await screen.findByLabelText('Monthly budget')
    expect(budget).toHaveValue('€100')
    await userEvent.clear(budget)
    await userEvent.type(budget, '€250{Enter}')
    await waitFor(() => expect(m.saveRules).toHaveBeenCalledWith({ ...rules, monthly_budget_cents: 25000 }))
  })
  it('keeps the bin\'s rules with the bin and shows none without a bin', async () => {
    open()
    expect(await screen.findByLabelText('Lowest price')).toHaveValue('90')
    expect(screen.queryByLabelText('Full at')).toBeNull()
  })
  it('sets when a connected bin counts as full', async () => {
    m.connections.mockResolvedValue([{ id: 'c3', provider: 'bin', status: 'connected', name: 'Bin 1' }])
    open()
    const connections = within(screen.getByRole('region', { name: 'Connections' }))
    expect(await connections.findByLabelText('Full at')).toHaveValue('2')
    expect(connections.getByRole('switch', { name: 'List when full without asking' })).toHaveAttribute('aria-checked', 'true')
  })
})

describe('Settings', () => {
  const open = () => show('/settings', '/settings', <SettingsScreen />)
  beforeEach(() => { m.connections.mockResolvedValue([]); m.rules.mockResolvedValue(rules) })
  afterEach(() => { auth.me.card_brand = null; auth.me.card_last4 = null })

  it('changes the address by finding it and picking one', async () => {
    m.places.mockResolvedValue([{ label: 'Thomas Street, The Liberties, Dublin', area: 'The Liberties', lat: 53.343, lon: -6.28 }])
    m.updateMe.mockResolvedValue({ ...auth.me, email: 'aine@example.ie', kind: 'business', phone: null, payouts_ready: false, address: 'Thomas Street, The Liberties, Dublin' })
    open()
    const business = within(screen.getByRole('region', { name: 'Business' }))
    expect(business.getByText('Stoneybatter')).toBeInTheDocument()
    await userEvent.click(business.getByRole('button', { name: 'Change address' }))
    await userEvent.type(business.getByLabelText('Address'), 'thomas street')
    await userEvent.click(await business.findByRole('option', { name: 'Thomas Street, The Liberties, Dublin' }))
    expect(m.updateMe).toHaveBeenCalledWith({ address: 'Thomas Street, The Liberties, Dublin' })
    expect(business.queryByLabelText('Address')).not.toBeInTheDocument()
  })
  it('sets the days and time the van goes out for collections', async () => {
    m.updateMe.mockResolvedValue({ ...auth.me, email: 'aine@example.ie', kind: 'business', phone: null, payouts_ready: false, collect_days: '1,3', collect_at: '10:30' })
    open()
    const business = within(screen.getByRole('region', { name: 'Business' }))
    expect(business.getByText('Thursdays at 16:00')).toBeInTheDocument()
    await userEvent.click(business.getByRole('button', { name: 'Change collection' }))
    await userEvent.click(business.getByRole('button', { name: 'Tue' }))
    await userEvent.selectOptions(business.getByLabelText('Collection time'), '10:30')
    await userEvent.click(business.getByRole('button', { name: 'Save' }))
    expect(m.updateMe).toHaveBeenCalledWith({ collect_days: '1,3', collect_at: '10:30' })
  })
  it('sets the time the business closes and clears it again', async () => {
    const told = { ...auth.me, email: 'aine@example.ie', kind: 'business' as const, phone: null, payouts_ready: false }
    m.updateMe.mockResolvedValue({ ...told, closes_at: '17:30' })
    open()
    const closes = screen.getByLabelText('Closes at')
    expect(closes).toHaveValue('Not set')
    await userEvent.selectOptions(closes, '17:30')
    expect(m.updateMe).toHaveBeenLastCalledWith({ closes_at: '17:30' })
    await userEvent.selectOptions(closes, 'Not set')
    expect(m.updateMe).toHaveBeenLastCalledWith({ closes_at: null })
  })
  it('offers to add a card when there is none', async () => {
    m.startCard.mockResolvedValue({ url: '/settings?card=added' })
    open()
    expect(screen.getByText('Card')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    expect(m.startCard).toHaveBeenCalled()
  })
  it('shows the saved card by brand and last four digits and asks before removing it', async () => {
    auth.me.card_brand = 'visa'
    auth.me.card_last4 = '4242'
    m.removeCard.mockResolvedValue({ card_brand: null, card_last4: null })
    open()
    expect(screen.getByText('Visa 4242')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Remove' }))
    expect(m.removeCard).not.toHaveBeenCalled()
    await userEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Remove' }))
    expect(m.removeCard).toHaveBeenCalled()
  })
  it('puts the business, the agent\'s rules, what is connected, payments with the passkey and the data in that order', async () => {
    m.rules.mockResolvedValue(rules)
    open()
    await screen.findByRole('switch', { name: 'Free items' })
    expect(screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual(['Business', 'Rules', 'Selling', 'Buying', 'Without asking me', 'Always asks me', 'Connections', 'Money', 'Notifications', 'Security', 'Data'])
    const card = (title: string) => within(screen.getByRole('region', { name: title }))
    expect(card('Business').getByLabelText('Name')).toHaveValue("Áine's Café")
    expect(card('Money').getByText('Card')).toBeInTheDocument()
    expect(card('Money').getByText('Payouts')).toBeInTheDocument()
    expect(await card('Security').findByText('Passkey')).toBeInTheDocument()
    expect(card('Data').getByRole('button', { name: 'Download my data' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sign out' })).toBeInTheDocument()
  })
  it('shows each bin as connected when the API lists one', async () => {
    m.connections.mockResolvedValue([{ id: 'c3', provider: 'bin', status: 'connected', name: 'Bin 1' }])
    open()
    expect(await screen.findByText('Bin 1')).toBeInTheDocument()
  })
  it('adds a bin with its own key, shown once, from Add a connection', async () => {
    m.addDevice.mockResolvedValue({ id: 'c9', provider: 'bin', status: 'connected', name: 'Bin 1', key: 'device-key-1' })
    open()
    const block = within(screen.getByRole('region', { name: 'Connections' }))
    await userEvent.click(block.getByRole('button', { name: 'Add a connection' }))
    const sheet = within(screen.getByRole('dialog', { name: 'Add a connection' }))
    expect(sheet.getAllByRole('button').map((b) => b.querySelector('span')?.textContent)).toEqual(['Bin or scale', 'Till', 'Assistant', 'Other system'])
    await userEvent.click(sheet.getByRole('button', { name: /Bin or scale/ }))
    expect(m.addDevice).toHaveBeenCalledWith('bin', 'Bin 1')
    expect(await block.findByRole('textbox', { name: 'Link' })).toHaveValue('device-key-1')
  })
  it('asks before removing a connected bin', async () => {
    m.connections.mockResolvedValue([{ id: 'c3', provider: 'bin', status: 'connected', name: 'Kitchen bin' }])
    m.removeDevice.mockResolvedValue(undefined)
    open()
    const block = within(screen.getByRole('region', { name: 'Connections' }))
    await userEvent.click(await block.findByRole('button', { name: 'Remove' }))
    await userEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Remove' }))
    expect(m.removeDevice).toHaveBeenCalledWith('c3')
  })
  it('sets up payouts from the Payouts row', async () => {
    m.startPayouts.mockResolvedValue({ url: '/settings?payouts=ready' })
    open()
    await userEvent.click(screen.getByRole('button', { name: 'Set up' }))
    expect(m.startPayouts).toHaveBeenCalled()
  })
  it('lets the titles and buttons speak with no sentence about the app', async () => {
    open()
    expect(await screen.findByRole('button', { name: 'Connect Square' })).toBeInTheDocument()
    expect(screen.queryByText(/GreenLoop will|to be paid|for you/)).not.toBeInTheDocument()
    expect(screen.queryByText(/\./)).not.toBeInTheDocument()
  })
  it('says in one line how many a till check added to Needs you', async () => {
    m.connections.mockResolvedValue([{ id: 'c1', provider: 'square', status: 'connected' }])
    m.syncSquare.mockResolvedValue([{}, {}] as Awaited<ReturnType<typeof api.syncSquare>>)
    open()
    await userEvent.click(await screen.findByRole('button', { name: 'Check now' }))
    expect(await screen.findByRole('status')).toHaveTextContent('2 added to Needs you')
  })
  it('creates the assistant link and shows it once beside a Copy button', async () => {
    const url = 'https://greenloop.example/api/mcp/key-1'
    m.makeAssistantLink.mockResolvedValue({ url })
    const user = userEvent.setup()
    open()
    const block = within(screen.getByRole('region', { name: 'Connections' }))
    await user.click(block.getByRole('button', { name: 'Create link' }))
    expect(await block.findByRole('textbox', { name: 'Link' })).toHaveValue(url)
    expect(block.getByText('Copy it now. It is shown only once.')).toBeInTheDocument()
    await user.click(block.getByRole('button', { name: 'Copy' }))
    expect(await block.findByRole('button', { name: 'Copied' })).toBeInTheDocument()
    expect(await navigator.clipboard.readText()).toBe(url)
  })
  it('shows the assistant link as connected and asks before turning it off', async () => {
    m.connections.mockResolvedValue([{ id: 'c2', provider: 'assistant', status: 'connected' }])
    m.turnOffAssistant.mockResolvedValue(undefined)
    open()
    const block = within(screen.getByRole('region', { name: 'Connections' }))
    expect(await block.findByText('Connected', { selector: 'span' })).toBeInTheDocument()
    expect(block.queryByRole('textbox')).not.toBeInTheDocument()
    await userEvent.click(block.getByRole('button', { name: 'Turn off' }))
    expect(m.turnOffAssistant).not.toHaveBeenCalled()
    await userEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Turn off' }))
    expect(m.turnOffAssistant).toHaveBeenCalled()
  })
  it('asks before deleting the account', async () => {
    m.deleteMe.mockResolvedValue(undefined)
    open()
    await userEvent.click(within(screen.getByRole('region', { name: 'Data' })).getByRole('button', { name: 'Delete account' }))
    expect(m.deleteMe).not.toHaveBeenCalled()
    await userEvent.click(within(screen.getByRole('alertdialog', { name: 'Delete this account?' })).getByRole('button', { name: 'Delete' }))
    expect(m.deleteMe).toHaveBeenCalled()
  })
  it('clears card=added from the address once the card is shown', async () => {
    show('/settings?card=added', '/settings', <SettingsScreen />)
    await waitFor(() => expect(screen.getByTestId('address')).toHaveTextContent(/^\/settings$/))
  })
  it('finishes adding a card on the way back from Stripe', async () => {
    m.finishCard.mockResolvedValue({ card_brand: 'visa', card_last4: '4242' })
    show('/settings?card_session=cs_1', '/settings', <SettingsScreen />)
    await waitFor(() => expect(m.finishCard).toHaveBeenCalledWith('cs_1', expect.anything()))
  })
})

describe('Notifications in Settings', () => {
  beforeEach(() => { m.connections.mockResolvedValue([]); m.rules.mockResolvedValue(rules) })
  afterEach(() => vi.unstubAllGlobals())

  it('asks an iPhone to add GreenLoop to the Home Screen before it can be told anything', () => {
    vi.stubGlobal('navigator', { ...navigator, userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X)' })
    show('/settings', '/settings', <SettingsScreen />)
    const notes = within(screen.getByRole('region', { name: 'Notifications' }))
    expect(notes.getByText('Add GreenLoop to your Home Screen first')).toBeInTheDocument()
    expect(notes.getByText(/tap Share, then Add to Home Screen/)).toBeInTheDocument()
    expect(notes.queryByRole('button', { name: 'Turn on' })).not.toBeInTheDocument()
  })
})
