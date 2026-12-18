import { fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { api, type Bag, type BagOrder, type PublicBag } from '../api'
import { day, span } from '../fmt'
import { BagPage, BagScreen, BagsScreen, OrderPage } from './Bags'
import { HomeScreen } from './Home'
import { NewScreen } from './New'

const owner = { id: 's1', name: "Áine's Café", kind: 'business', area: 'Stoneybatter', email: 'aine@ainescafe.ie' }
const auth = vi.hoisted(() => ({ me: null as null | Record<string, string> }))
vi.mock('../auth', () => ({ useAuth: () => ({ me: auth.me, logout: vi.fn() }) }))
vi.mock('../photo', () => ({ shrink: async (file: File) => file }))
vi.mock('../api', async (orig) => {
  const real = await orig<typeof import('../api')>()
  const fns = ['openBags', 'publicBag', 'orderBag', 'order', 'bag', 'bags', 'collectBag', 'closeBag', 'newBag', 'bagPhoto', 'today', 'loop']
  return { ...real, api: Object.fromEntries(fns.map((f) => [f, vi.fn()])) }
})
const m = vi.mocked(api, true)

const soon = new Date(Date.now() + 3600e3)
const later = new Date(soon.getTime() + 1800e3)
const bag: PublicBag = {
  id: 'b1', title: 'Evening bag', price_cents: 400, worth_cents: 1200, quantity: 3, collect_from: soon.toISOString(), collect_to: later.toISOString(),
  photo_url: null, status: 'open', left: 2, open: true, business: { name: "Áine's Café", area: 'Stoneybatter' },
}
const paid: BagOrder = { token: 't1', email: 'ciara@example.ie', status: 'paid', code: '4821', paid_at: new Date().toISOString(), collected_at: null, bag }
const own: Bag = { ...bag, business_id: 's1', reserved: 1, left: 2, collected: 0 }

function show(path: string, route: string, ui: React.ReactElement) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Routes><Route path={route} element={ui} /><Route path="/orders/:token" element={<OrderPage />} /><Route path="*" element={<p>Elsewhere</p>} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  auth.me = owner
  m.loop.mockResolvedValue({ me: { id: 's1', name: "Áine's Café", area: 'Stoneybatter', lat: 53.3535, lon: -6.285 }, links: [], nearby: [] })
})

describe('Bags list', () => {
  beforeEach(() => { auth.me = null })
  it('leads each row with the title, then the café, then price, collection and how many are left', async () => {
    m.openBags.mockResolvedValue([bag])
    show('/bags', '/bags', <BagsScreen />)
    const row = await screen.findByRole('link', { name: /Evening bag/ })
    expect(row).toHaveAttribute('href', '/bags/b1')
    const text = row.textContent ?? ''
    const order = ['Evening bag', "Áine's Café, Stoneybatter", '€4', span(bag.collect_from, bag.collect_to), '2 left'].map((part) => text.indexOf(part))
    expect(order.every((at, i) => at >= 0 && (i === 0 || at > order[i - 1]))).toBe(true)
  })
  it('says where a bag is collected when the business has given an address', async () => {
    m.publicBag.mockResolvedValue({ ...bag, business: { ...bag.business, address: 'Manor Street, Stoneybatter, Dublin 7' } })
    show('/bags/b1', '/bags/:id', <BagPage />)
    expect(await screen.findByText('Manor Street, Stoneybatter, Dublin 7')).toBeInTheDocument()
    expect(screen.getByText('Address')).toBeInTheDocument()
  })
  it('leaves the picture out of the card of a bag that has no photo', async () => {
    m.openBags.mockResolvedValue([bag])
    show('/bags', '/bags', <BagsScreen />)
    const row = await screen.findByRole('link', { name: /Evening bag/ })
    expect(row.querySelector('img, svg')).toBeNull()
  })
  it('shows each bag\'s photo across the top of its card with the worth struck through', async () => {
    m.openBags.mockResolvedValue([{ ...bag, photo_url: '/api/photos/p1' }])
    show('/bags', '/bags', <BagsScreen />)
    const row = await screen.findByRole('link', { name: /Evening bag/ })
    expect(row.querySelector('img')).toHaveAttribute('src', '/api/photos/p1')
    expect(row.firstElementChild?.tagName).toBe('IMG')
    expect(within(row).getByText('€12').tagName).toBe('S')
  })
})

describe('Bag page', () => {
  beforeEach(() => { auth.me = null })
  it('does not let a business reserve its own bag', async () => {
    m.publicBag.mockResolvedValue({ ...bag, mine: true })
    show('/bags/b1', '/bags/:id', <BagPage />)
    await userEvent.type(await screen.findByLabelText('Email'), 'aine@example.ie')
    expect(screen.getByRole('button', { name: /Reserve/ })).toBeDisabled()
  })
  it('shows the photo large, what is in it, the café, the price with the worth struck through and the window', async () => {
    m.publicBag.mockResolvedValue({ ...bag, title: 'Pastries and a sandwich', photo_url: '/uploads/bag.jpg' })
    show('/bags/b1', '/bags/:id', <BagPage />)
    expect(await screen.findByRole('heading', { name: 'Pastries and a sandwich' })).toBeInTheDocument()
    expect(document.querySelector('img')).toHaveAttribute('src', '/uploads/bag.jpg')
    expect(document.querySelector('img')?.className).toMatch(/w-full/)
    expect(screen.getByText("Áine's Café, Stoneybatter")).toBeInTheDocument()
    expect(screen.getByText('€4')).toBeInTheDocument()
    expect(screen.getByText('€12').tagName).toBe('S')
    expect(screen.queryByText('Worth')).not.toBeInTheDocument()
    expect(screen.getByText('Collection')).toBeInTheDocument()
    expect(screen.getByText(span(bag.collect_from, bag.collect_to))).toBeInTheDocument()
    expect(screen.getByText('Bags left')).toBeInTheDocument()
    expect(screen.getByText('2 of 3')).toBeInTheDocument()
  })
  it('reserves with an email and opens the order with its code', async () => {
    m.publicBag.mockResolvedValue(bag)
    m.orderBag.mockResolvedValue({ order: paid })
    m.order.mockResolvedValue(paid)
    show('/bags/b1', '/bags/:id', <BagPage />)
    const reserve = await screen.findByRole('button', { name: 'Reserve and pay €4' })
    expect(reserve).toBeDisabled()
    await userEvent.type(screen.getByLabelText('Email'), 'ciara@example.ie')
    await userEvent.click(reserve)
    expect(m.orderBag).toHaveBeenCalledWith('b1', 'ciara@example.ie')
    expect(await screen.findByText('4821')).toBeInTheDocument()
  })
  it('orders for a signed-in individual with no email to type, inside the app', async () => {
    auth.me = { id: 'j1', name: 'John Byrne', kind: 'individual', area: 'Stoneybatter', email: 'john.byrne@example.ie' }
    m.publicBag.mockResolvedValue(bag)
    m.orderBag.mockResolvedValue({ order: paid })
    m.order.mockResolvedValue(paid)
    show('/bags/b1', '/bags/:id', <BagPage />)
    await userEvent.click(await screen.findByRole('button', { name: 'Reserve and pay €4' }))
    expect(screen.queryByLabelText('Email')).not.toBeInTheDocument()
    expect(m.orderBag).toHaveBeenCalledWith('b1', 'john.byrne@example.ie')
    expect(screen.getAllByRole('navigation', { name: 'Main' }).length).toBeGreaterThan(0)
  })
  it('says sold out and takes no order when none are left', async () => {
    m.publicBag.mockResolvedValue({ ...bag, left: 0 })
    show('/bags/b1', '/bags/:id', <BagPage />)
    expect(await screen.findByRole('button', { name: 'Sold out' })).toBeDisabled()
  })
})

describe('Order page', () => {
  beforeEach(() => { auth.me = null })
  it('shows the code in large digits with paid once, then price and collect', async () => {
    m.order.mockResolvedValue(paid)
    show('/orders/t1', '/orders/:token', <OrderPage />)
    const code = await screen.findByText('4821')
    expect(code.className).toMatch(/text-\[64px\]/)
    expect(screen.getAllByText('Paid')).toHaveLength(1)
    expect(screen.getByText('Price')).toBeInTheDocument()
    expect(screen.getByText('€4')).toBeInTheDocument()
    expect(screen.getByText('Collection')).toBeInTheDocument()
    expect(m.order).toHaveBeenCalledWith('t1', undefined)
  })
  it('takes the QR code off a pass that has been collected', async () => {
    const pass = { code: '4821', scan_url: '/scan/bags/b1?code=4821', number: 'GL-1409-3RTX', item: 'Croissant bag', from: "Áine's Café", to: 'John Byrne' }
    m.order.mockResolvedValue({ ...paid, status: 'collected', pass })
    show('/orders/t1', '/orders/:token', <OrderPage />)
    expect(await screen.findByText('Collected')).toBeInTheDocument()
    expect(screen.queryByAltText('QR code of the pass')).toBeNull()
    expect(screen.queryByText('Show this at the counter')).toBeNull()
  })
  it('passes the checkout session back so the payment is confirmed', async () => {
    m.order.mockResolvedValue(paid)
    show('/orders/t1?session_id=cs_1', '/orders/:token', <OrderPage />)
    await screen.findByText('4821')
    expect(m.order).toHaveBeenCalledWith('t1', 'cs_1')
  })
  it('shows the order as the same pass as a deal once it has one', async () => {
    m.order.mockResolvedValue({ ...paid, pass: { code: '4821', scan_url: '/scan/bags/b1?code=4821', number: 'GL-1409-3RTX', item: 'Croissant bag', from: "Áine's Café", to: 'John Byrne' } })
    show('/orders/t1', '/orders/:token', <OrderPage />)
    expect(await screen.findByRole('region', { name: 'Collection pass' })).toBeInTheDocument()
    expect(screen.getByText('GL 1409 3RTX')).toBeInTheDocument()
    expect(screen.getByText('John Byrne')).toBeInTheDocument()
    expect(screen.getByText('Show this at the counter')).toBeInTheDocument()
    expect(screen.getByText(/ to \d\d:\d\d$/)).toBeInTheDocument()
  })
  it('shows no code until the order is paid', async () => {
    m.order.mockResolvedValue({ ...paid, status: 'reserved', code: null, paid_at: null })
    show('/orders/t1', '/orders/:token', <OrderPage />)
    expect(await screen.findByText('Reserved')).toBeInTheDocument()
    expect(screen.queryByText('4821')).not.toBeInTheDocument()
    expect(screen.getByText('Price')).toBeInTheDocument()
  })
})

describe('Bag screen', () => {
  it('lists the orders and opens the scan once someone has paid', async () => {
    m.bag.mockResolvedValue({ ...own, orders: [{ id: 'o1', bag_id: 'b1', email: 'ciara@example.ie', status: 'paid', created_at: paid.paid_at!, paid_at: paid.paid_at, collected_at: null }] })
    show('/bag/b1', '/bag/:id', <BagScreen />)
    expect(await screen.findByText('ciara@example.ie')).toBeInTheDocument()
    expect(screen.getByText('1 of 3')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Scan' })).toHaveAttribute('href', '/scan/bags/b1')
  })
  it('offers the scan only once someone has paid', async () => {
    m.bag.mockResolvedValue({ ...own, orders: [] })
    show('/bag/b1', '/bag/:id', <BagScreen />)
    expect(await screen.findByText('None yet')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Scan' })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: /See it as customers do/ })).toHaveAttribute('href', '/bags/b1')
    m.bag.mockResolvedValue({ ...own, orders: [{ id: 'o1', bag_id: 'b1', email: 'ciara@example.ie', status: 'paid', created_at: paid.paid_at!, paid_at: paid.paid_at, collected_at: null }] })
    expect(await screen.findByRole('link', { name: 'Scan' }, { timeout: 6000 })).toBeInTheDocument()
  })
  it('withdraws the bag after asking, the word a listing uses', async () => {
    m.bag.mockResolvedValue({ ...own, orders: [] })
    m.closeBag.mockResolvedValue({ ...own, status: 'closed' })
    show('/bag/b1', '/bag/:id', <BagScreen />)
    await userEvent.click(await screen.findByRole('button', { name: 'Withdraw bag' }))
    const ask = screen.getByRole('alertdialog', { name: 'Withdraw this bag?' })
    m.bag.mockResolvedValue({ ...own, status: 'closed', orders: [] })
    await userEvent.click(within(ask).getByRole('button', { name: 'Withdraw' }))
    expect(m.closeBag).toHaveBeenCalledWith('b1')
    expect(await screen.findByText('Withdrawn')).toBeInTheDocument()
  })
})

describe('Home and New', () => {
  it('lists a signed-in individual\'s bag orders under collections, each opening its pass', async () => {
    m.bags.mockResolvedValue([])
    m.today.mockResolvedValue({ needs_you: [], collections: [], suggestions: [], orders: [{ ...paid, token: 't9' }] })
    show('/home', '/home', <HomeScreen />)
    const row = await screen.findByRole('link', { name: /Evening bag/ })
    expect(row).toHaveAttribute('href', '/orders/t9')
    expect(row).toHaveTextContent("From Áine's Café")
    expect(screen.queryByText('Nothing booked')).not.toBeInTheDocument()
  })
  it('greets an individual by their first name', async () => {
    auth.me = { id: 'j1', name: 'John Byrne', kind: 'individual', area: 'Stoneybatter', email: 'john.byrne@example.ie' }
    m.bags.mockResolvedValue([])
    m.today.mockResolvedValue({ needs_you: [], collections: [], suggestions: [] })
    show('/home', '/home', <HomeScreen />)
    expect(await screen.findByRole('heading', { name: /, John\.$/ })).toBeInTheDocument()
  })
  it('puts the current bag under collections with how many of how many are ordered', async () => {
    m.today.mockResolvedValue({ needs_you: [], collections: [], suggestions: [] })
    m.bags.mockResolvedValue([own])
    show('/home', '/home', <HomeScreen />)
    expect(await screen.findByText('1 of 3 ordered')).toBeInTheDocument()
    expect(screen.getByText('Collections')).toBeInTheDocument()
    const row = screen.getByRole('link', { name: /Evening bag/ })
    expect(row).toHaveAttribute('href', '/bag/b1')
    expect(row).toHaveTextContent(day(own.collect_from))
  })
  it('says collected on the bag row once every order is collected', async () => {
    m.today.mockResolvedValue({ needs_you: [], collections: [], suggestions: [] })
    m.bags.mockResolvedValue([{ ...own, reserved: 1, collected: 1 }])
    show('/home', '/home', <HomeScreen />)
    expect(await screen.findByText('1 of 3 collected')).toBeInTheDocument()
  })
  it('keeps saying ordered while one order still waits', async () => {
    m.today.mockResolvedValue({ needs_you: [], collections: [], suggestions: [] })
    m.bags.mockResolvedValue([{ ...own, reserved: 2, collected: 1 }])
    show('/home', '/home', <HomeScreen />)
    expect(await screen.findByText('2 of 3 ordered')).toBeInTheDocument()
  })
  const form = () => render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[{ pathname: '/new', state: { from: 'bag' } }]}>
        <Routes><Route path="/new" element={<NewScreen />} /><Route path="/bag/:id" element={<p>Bag page</p>} /><Route path="*" element={<p>Elsewhere</p>} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  const noon = new Date(2026, 11, 13, 12, 0)
  beforeEach(() => { URL.createObjectURL = vi.fn(() => 'blob:bag'); URL.revokeObjectURL = vi.fn() })
  afterEach(() => vi.useRealTimers())
  it('puts out a bag from the form in the public page order with 24-hour quarter-hour times', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(noon)
    m.newBag.mockResolvedValue(own)
    form()
    const labels = [...document.querySelectorAll('label > span:first-child, div > span.flex-none')].map((el) => el.textContent)
    expect(labels).toEqual(['Contents', 'Price', 'Worth', 'Day', 'From', 'To', 'Quantity'])
    expect(screen.getByLabelText('Contents')).toHaveValue('')
    expect(screen.getByLabelText('Contents')).toHaveAttribute('placeholder', 'Pastries and a sandwich')
    expect(screen.getByRole('button', { name: 'List' })).toBeDisabled()
    expect(screen.getByLabelText('Price')).toHaveValue('€4')
    const from = screen.getByRole('combobox', { name: 'From' })
    expect(from).toHaveValue('17:30')
    const times = [...from.querySelectorAll('option')].map((o) => o.textContent)
    expect(times.slice(0, 3)).toEqual(['00:00', '00:15', '00:30'])
    expect(times).toContain('23:45')
    expect(times.some((t) => /AM|PM/.test(t ?? ''))).toBe(false)
    await userEvent.type(screen.getByLabelText('Contents'), 'Pastries and a sandwich')
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'To' }), '18:15')
    await userEvent.clear(screen.getByLabelText('Quantity'))
    await userEvent.type(screen.getByLabelText('Quantity'), '5')
    await userEvent.click(screen.getByRole('button', { name: 'List' }))
    const sent = m.newBag.mock.calls[0][0]
    expect([sent.title, sent.price_cents, sent.worth_cents, sent.quantity]).toEqual(['Pastries and a sandwich', 400, 1200, 5])
    expect(new Date(sent.collect_from)).toEqual(new Date(2026, 11, 13, 17, 30))
    expect(new Date(sent.collect_to)).toEqual(new Date(2026, 11, 13, 18, 15))
    expect(m.bagPhoto).not.toHaveBeenCalled()
    expect(await screen.findByText('Bag page')).toBeInTheDocument()
  })
  it('offers tomorrow evening once no window is left today', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date(2026, 11, 13, 23, 31))
    m.newBag.mockResolvedValue(own)
    form()
    expect(screen.getByText('Tomorrow')).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'From' })).toHaveValue('17:30')
    await userEvent.type(screen.getByLabelText('Contents'), 'Bread')
    await userEvent.click(screen.getByRole('button', { name: 'List' }))
    expect(new Date(m.newBag.mock.calls[0][0].collect_from)).toEqual(new Date(2026, 11, 14, 17, 30))
  })
  it('starts the window at the next quarter hour today once the evening has begun', () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date(2026, 11, 13, 18, 52))
    form()
    expect(screen.getByRole('combobox', { name: 'From' })).toHaveValue('19:00')
    expect(screen.getByRole('combobox', { name: 'To' })).toHaveValue('19:30')
  })
  it('takes a photo, shows it and sends it with the bag', async () => {
    m.newBag.mockResolvedValue(own)
    m.bagPhoto.mockResolvedValue({ ...own, photo_url: '/api/photos/p1' })
    form()
    expect(screen.getByRole('button', { name: 'Add photo' })).toBeInTheDocument()
    const file = new File(['x'], 'bag.jpg', { type: 'image/jpeg' })
    fireEvent.change(screen.getByLabelText('Choose a photo'), { target: { files: [file] } })
    expect(await screen.findByRole('button', { name: 'Change photo' })).toContainHTML('blob:bag')
    await userEvent.type(screen.getByLabelText('Contents'), 'Bread')
    await userEvent.click(screen.getByRole('button', { name: 'List' }))
    expect(m.bagPhoto).toHaveBeenCalledWith('b1', file)
    expect(await screen.findByText('Bag page')).toBeInTheDocument()
  })
  it('sends only the photo again after it failed, so there is never a second bag', async () => {
    m.newBag.mockResolvedValue(own)
    m.bagPhoto.mockRejectedValueOnce(new Error('Use a photo under 8 MB.')).mockResolvedValue(own)
    form()
    fireEvent.change(screen.getByLabelText('Choose a photo'), { target: { files: [new File(['x'], 'bag.jpg', { type: 'image/jpeg' })] } })
    await screen.findByRole('button', { name: 'Change photo' })
    await userEvent.type(screen.getByLabelText('Contents'), 'Bread')
    await userEvent.click(screen.getByRole('button', { name: 'List' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Use a photo under 8 MB.')
    await userEvent.click(screen.getByRole('button', { name: 'List' }))
    expect(await screen.findByText('Bag page')).toBeInTheDocument()
    expect(m.newBag).toHaveBeenCalledTimes(1)
    expect(m.bagPhoto).toHaveBeenCalledTimes(2)
  })
})
