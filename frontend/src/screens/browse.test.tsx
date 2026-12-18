import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { api, type Listing } from '../api'
import { BrowseScreen, ItemScreen, arrange } from './Browse'

vi.mock('../auth', () => ({ useAuth: () => ({ me: { id: 'a', name: 'Áine’s Café', kind: 'business', area: 'Stoneybatter' } }) }))
vi.mock('../ui/Map', () => ({ PinMap: ({ pins }: { pins: { label: string }[] }) => <ul aria-label="Map">{pins.map((p, i) => <li key={i}>{p.label}</li>)}</ul>, LoopMap: () => null }))
vi.mock('../api', async (orig) => {
  const real = await orig<typeof import('../api')>()
  return { ...real, api: { browse: vi.fn(), loop: vi.fn(), listing: vi.fn(), reserve: vi.fn(), openBags: vi.fn() } }
})
const m = vi.mocked(api, true)

let n = 0
const listing = (title: string, category: string, km: number, price: number, at: string): Listing => ({
  id: `l${++n}`, seller_id: 's', title, description: '', category, quantity: 1, unit: 'pieces', condition: 'Good', weight_kg: 1, price_cents: price,
  suggested_low_cents: 0, suggested_high_cents: 0, photo_url: null, source: 'photo', status: 'live', created_at: at, published_at: at,
  seller: { id: 's', name: 'Seán’s Workshop', area: 'The Liberties', lat: 53.335, lon: -6.2695 }, distance_km: km,
})
const boards = listing('Serving boards', 'furniture_equipment', 2.3, 1000, '2026-12-10T09:00:00Z')
const jars = listing('Glass jars', 'packaging_containers', 0.9, 0, '2026-12-11T09:00:00Z')
const crates = listing('Wooden crates', 'furniture_equipment', 1.2, 150, '2026-12-09T09:00:00Z')

function open() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><BrowseScreen /></MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  m.browse.mockResolvedValue([boards, jars, crates])
  m.openBags.mockResolvedValue([])
  m.loop.mockResolvedValue({ me: { id: 'a', name: 'Áine’s Café', area: 'Stoneybatter', lat: 53.3535, lon: -6.285 }, links: [], nearby: [] })
})

const titles = () => screen.getAllByRole('link').filter((a) => a.getAttribute('href')?.startsWith('/browse/')).map((a) => a.textContent)

describe('Item', () => {
  it('opens the seller’s page from the seller row', async () => {
    m.listing.mockResolvedValue({ ...jars, seller: { ...jars.seller!, handovers: 4 } })
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={[`/browse/${jars.id}`]}><Routes><Route path="/browse/:id" element={<ItemScreen />} /></Routes></MemoryRouter>
      </QueryClientProvider>,
    )
    expect(await screen.findByRole('link', { name: /Seán’s Workshop/ })).toHaveAttribute('href', '/businesses/s')
  })
  it('gives the owner of a live listing its public link to copy', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } })
    m.listing.mockResolvedValue({ ...jars, seller_id: 'a' })
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={[`/listings/${jars.id}`]}><Routes><Route path="/listings/:id" element={<ItemScreen />} /></Routes></MemoryRouter>
      </QueryClientProvider>,
    )
    await userEvent.click(await screen.findByRole('button', { name: 'Copy' }))
    expect(writeText).toHaveBeenCalledWith(`${window.location.origin}/p/${jars.id}`)
    expect(await screen.findByRole('button', { name: 'Copied' })).toBeInTheDocument()
    vi.unstubAllGlobals()
  })
  it('reserves what it showed, so a listing changed since is refused', async () => {
    m.listing.mockResolvedValue(boards)
    m.reserve.mockRejectedValue(new Error('This listing has changed. Look again before you reserve.'))
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={[`/browse/${boards.id}`]}><Routes><Route path="/browse/:id" element={<ItemScreen />} /></Routes></MemoryRouter>
      </QueryClientProvider>,
    )
    await userEvent.click(await screen.findByRole('button', { name: 'Reserve' }))
    expect(m.reserve).toHaveBeenCalledWith(boards.id, { price_cents: 1000, listed: 1 })
    expect(await screen.findByText('This listing has changed. Look again before you reserve.')).toBeInTheDocument()
    await waitFor(() => expect(m.listing).toHaveBeenCalledTimes(2))
  })
})

describe('Browse', () => {
  it('lists each listing with its seller, distance and price under its category, nearest first', async () => {
    open()
    const packaging = await screen.findByRole('region', { name: 'Packaging' })
    expect(within(packaging).getByRole('listitem')).toHaveTextContent('Glass jarsSeán’s Workshop, 0.9 kmFree')
    const furniture = screen.getByRole('region', { name: 'Furniture' })
    expect(within(furniture).getAllByRole('link').filter((a) => a.getAttribute('href')?.startsWith('/browse/')).map((a) => a.textContent)).toEqual(['Wooden crates', 'Serving boards'])
    expect(m.browse).toHaveBeenCalledWith(expect.objectContaining({ sort: 'nearest' }))
  })

  it('links to the bags for the public when one is open today', async () => {
    m.openBags.mockResolvedValue([{ id: 'b1' }, { id: 'b2' }] as never)
    open()
    expect(await screen.findByRole('link', { name: /Bags/ })).toHaveAttribute('href', '/bags')
    expect(screen.getByText('2 today')).toBeInTheDocument()
  })
  it('puts the prices on the map', async () => {
    open()
    const map = await screen.findByRole('list', { name: 'Map' })
    await waitFor(() => expect(within(map).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['Free', '€1.50', '€10']))
  })

  it('shows one category from its chip', async () => {
    open()
    await screen.findByText('Glass jars')
    await userEvent.click(screen.getByRole('button', { name: 'Packaging' }))
    expect(titles()).toEqual(['Glass jars'])
  })

  it('opens the listing from its row and the seller’s page from their name', async () => {
    open()
    const packaging = await screen.findByRole('region', { name: 'Packaging' })
    expect(within(packaging).getByRole('link', { name: 'Glass jars' })).toHaveAttribute('href', `/browse/${jars.id}`)
    expect(within(packaging).getByRole('link', { name: 'Seán’s Workshop' })).toHaveAttribute('href', '/businesses/s')
  })

  it('sorts by price high to low and asks the API for price order', async () => {
    open()
    await screen.findByText('Glass jars')
    await userEvent.click(screen.getByRole('button', { name: 'Sort and show' }))
    await userEvent.click(screen.getByRole('radio', { name: 'Price, high to low' }))
    await waitFor(() => expect(m.browse).toHaveBeenLastCalledWith(expect.objectContaining({ sort: 'price' })))
    expect(screen.getByRole('radio', { name: 'Price, high to low' })).toHaveAttribute('aria-checked', 'true')
  })

  it('asks for free only, within 2 km and collect today from the three switches', async () => {
    open()
    await screen.findByText('Glass jars')
    await userEvent.click(screen.getByRole('button', { name: 'Sort and show' }))
    await userEvent.click(screen.getByRole('switch', { name: 'Free only' }))
    await userEvent.click(screen.getByRole('switch', { name: 'Within 2 km' }))
    await userEvent.click(screen.getByRole('switch', { name: 'Collect today' }))
    await waitFor(() => expect(m.browse).toHaveBeenLastCalledWith(expect.objectContaining({ free: true, within_km: 2, collect_today: true })))
  })
})

describe('arranging listings', () => {
  const none = { free: false, near: false, today: false }
  it('sorts by price either way and by newest', () => {
    expect(arrange([boards, jars, crates], 'low', none).map((l) => l.title)).toEqual(['Glass jars', 'Wooden crates', 'Serving boards'])
    expect(arrange([boards, jars, crates], 'high', none).map((l) => l.title)).toEqual(['Serving boards', 'Wooden crates', 'Glass jars'])
    expect(arrange([boards, jars, crates], 'newest', none).map((l) => l.title)).toEqual(['Glass jars', 'Serving boards', 'Wooden crates'])
  })

  it('keeps free only and within 2 km even when the API has not filtered', () => {
    expect(arrange([boards, jars, crates], 'nearest', { ...none, free: true }).map((l) => l.title)).toEqual(['Glass jars'])
    expect(arrange([boards, jars, crates], 'nearest', { ...none, near: true }).map((l) => l.title)).toEqual(['Glass jars', 'Wooden crates'])
  })
})
