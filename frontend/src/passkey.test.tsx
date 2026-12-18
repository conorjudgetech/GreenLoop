import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { api, ApiError, type DealDetail } from './api'
import { deviceName } from './passkey'
import { DealScreen } from './screens/Deal'
import { SettingsScreen } from './screens/Settings'

const auth = vi.hoisted(() => ({ me: { id: 's1', name: "Áine's Café", area: 'Stoneybatter', card_brand: null, card_last4: null }, logout: () => {} }))
vi.mock('./auth', () => ({ useAuth: () => auth }))
vi.mock('./api', async (orig) => {
  const real = await orig<typeof import('./api')>()
  const fns = ['deal', 'loop', 'approve', 'dealPasskey', 'connections', 'rules', 'passkeys', 'startPasskey', 'finishPasskey', 'removePasskey', 'passkeyRemoval']
  return { ...real, api: Object.fromEntries(fns.map((f) => [f, vi.fn()])) }
})
const m = vi.mocked(api, true)

const deal = {
  id: 'd1', listing_id: 'l1', seller_id: 's1', buyer_id: 'b1', quantity: 12, price_cents: 5400, pickup_at: null, mode: 'agent', status: 'agreed',
  seller_approved_at: null, buyer_approved_at: '2026-12-01T18:05:00Z', created_at: '2026-12-01T18:05:00Z', completed_at: null, role: 'seller', next: 'approve',
  listing: { id: 'l1', title: 'Glass keep cups', unit: 'pieces', photo_url: null, description: '', condition: 'Good', category: 'packaging_containers', quantity: 12, price_cents: 450 },
  other: { id: 'b1', name: 'Liberties Candle Co', area: 'The Liberties', distance_km: 1.4, handovers: 3, partner: false }, needs_you: true, events: [],
} as DealDetail
const answer = { id: 'k1', type: 'public-key' }
const device = { get: vi.fn(), create: vi.fn() }
const cancelled = () => Promise.reject(new DOMException('The operation was cancelled.', 'NotAllowedError'))

function withPasskeys() {
  vi.stubGlobal('PublicKeyCredential', {
    parseRequestOptionsFromJSON: (o: object) => ({ ...o, parsed: true }),
    parseCreationOptionsFromJSON: (o: object) => ({ ...o, parsed: true }),
  })
  Object.defineProperty(window.navigator, 'credentials', { value: device, configurable: true })
}

function show(path: string, route: string, ui: React.ReactElement) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Routes><Route path={route} element={ui} /><Route path="/settings" element={<p>Settings screen</p>} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.unstubAllGlobals()
  withPasskeys()
  m.deal.mockResolvedValue(deal)
  m.loop.mockResolvedValue({ me: { id: 's1', name: "Áine's Café", area: 'Stoneybatter', lat: 53.3535, lon: -6.285 }, links: [], nearby: [] })
  m.approve.mockResolvedValue({ deal })
  m.connections.mockResolvedValue([])
  m.rules.mockResolvedValue({ floor_percent: 90, monthly_budget_cents: 0, max_distance_km: 5, auto_approve_donations: false, auto_approve_free: false, auto_list_signals: false, bin_full_kg: 20 })
  m.passkeys.mockResolvedValue([])
})

describe('Approving with a passkey', () => {
  const open = () => show('/deals/d1', '/deals/:id', <DealScreen />)
  const tapApprove = async () => userEvent.click(await screen.findByRole('button', { name: 'Approve' }))

  it('asks the device and sends its answer with the approval', async () => {
    m.dealPasskey.mockResolvedValue({ needed: true, options: { challenge: 'c1' } })
    device.get.mockResolvedValue({ toJSON: () => answer })
    open()
    await tapApprove()
    await waitFor(() => expect(m.approve).toHaveBeenCalledWith('d1', answer))
    expect(device.get).toHaveBeenCalledWith({ publicKey: { challenge: 'c1', parsed: true } })
  })
  it('leaves the screen as it was when the owner cancels the sheet', async () => {
    m.dealPasskey.mockResolvedValue({ needed: true, options: { challenge: 'c1' } })
    device.get.mockImplementation(cancelled)
    open()
    await tapApprove()
    await waitFor(() => expect(device.get).toHaveBeenCalled())
    expect(m.approve).not.toHaveBeenCalled()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Approve' })).toBeEnabled()
  })
  it('approves with the button alone when no passkey is needed', async () => {
    m.dealPasskey.mockResolvedValue({ needed: false })
    open()
    await tapApprove()
    await waitFor(() => expect(m.approve).toHaveBeenCalledWith('d1'))
    expect(device.get).not.toHaveBeenCalled()
  })
  it('sends the owner to Settings when a passkey is required and there is none', async () => {
    m.dealPasskey.mockRejectedValue(new ApiError(409, 'add_passkey', 'Add a passkey in Settings to approve deals with a price.'))
    open()
    await tapApprove()
    expect(await screen.findByText('Settings screen')).toBeInTheDocument()
    expect(m.approve).not.toHaveBeenCalled()
  })
  it('approves with the button on a device without passkeys and lets the server decide', async () => {
    vi.unstubAllGlobals()
    open()
    await tapApprove()
    await waitFor(() => expect(m.approve).toHaveBeenCalledWith('d1'))
    expect(m.dealPasskey).not.toHaveBeenCalled()
  })
})

describe('The passkey row in Settings', () => {
  const open = () => show('/settings', '/settings', <SettingsScreen />)
  const row = async () => (await screen.findByText('Passkey')).parentElement!

  it('adds a passkey named after the device', async () => {
    m.startPasskey.mockResolvedValue({ challenge: 'c2' } as PublicKeyCredentialCreationOptionsJSON)
    m.finishPasskey.mockResolvedValue({ id: 'p1', label: 'Mac', created_at: '2026-12-08T12:00:00Z' })
    device.create.mockResolvedValue({ toJSON: () => answer })
    open()
    await userEvent.click(await within(await row()).findByRole('button', { name: 'Add' }))
    await waitFor(() => expect(m.finishPasskey).toHaveBeenCalledWith(answer, expect.any(String)))
    expect(device.create).toHaveBeenCalledWith({ publicKey: { challenge: 'c2', parsed: true } })
  })
  it('adds nothing when the owner cancels the sheet', async () => {
    m.startPasskey.mockResolvedValue({ challenge: 'c2' } as PublicKeyCredentialCreationOptionsJSON)
    device.create.mockImplementation(cancelled)
    open()
    await userEvent.click(await within(await row()).findByRole('button', { name: 'Add' }))
    await waitFor(() => expect(device.create).toHaveBeenCalled())
    expect(m.finishPasskey).not.toHaveBeenCalled()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
  it('shows the passkey by its label and removes it only with that passkey', async () => {
    m.passkeys.mockResolvedValue([{ id: 'p1', label: 'iPad', created_at: '2026-12-08T12:00:00Z' }])
    m.passkeyRemoval.mockResolvedValue({ challenge: 'c3' } as PublicKeyCredentialRequestOptionsJSON)
    m.removePasskey.mockResolvedValue(undefined)
    device.get.mockResolvedValue({ toJSON: () => answer })
    open()
    expect(await screen.findByText('iPad')).toBeInTheDocument()
    await userEvent.click(within(await row()).getByRole('button', { name: 'Remove' }))
    expect(m.passkeyRemoval).not.toHaveBeenCalled()
    await userEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(m.removePasskey).toHaveBeenCalledWith('p1', answer))
    expect(m.passkeyRemoval).toHaveBeenCalledWith('p1')
    expect(device.get).toHaveBeenCalledWith({ publicKey: { challenge: 'c3', parsed: true } })
  })
  it('keeps the passkey when the owner cancels the sheet', async () => {
    m.passkeys.mockResolvedValue([{ id: 'p1', label: 'iPad', created_at: '2026-12-08T12:00:00Z' }])
    m.passkeyRemoval.mockResolvedValue({ challenge: 'c3' } as PublicKeyCredentialRequestOptionsJSON)
    device.get.mockImplementation(cancelled)
    open()
    await screen.findByText('iPad')
    await userEvent.click(within(await row()).getByRole('button', { name: 'Remove' }))
    await userEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(device.get).toHaveBeenCalled())
    expect(m.removePasskey).not.toHaveBeenCalled()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
  it('offers no Remove on a device that cannot sign with the passkey', async () => {
    vi.unstubAllGlobals()
    m.passkeys.mockResolvedValue([{ id: 'p1', label: 'iPad', created_at: '2026-12-08T12:00:00Z' }])
    open()
    expect(await screen.findByText('iPad')).toBeInTheDocument()
    expect(within(await row()).queryByRole('button')).not.toBeInTheDocument()
  })
  it('says Unavailable on a device without passkeys', async () => {
    vi.unstubAllGlobals()
    open()
    expect(await within(await row()).findByText('Unavailable')).toBeInTheDocument()
    expect(within(await row()).queryByRole('button')).not.toBeInTheDocument()
  })
  it('offers nothing until it knows whether there is a passkey', async () => {
    let answer: (list: never[]) => void = () => undefined
    m.passkeys.mockReturnValue(new Promise((resolve) => { answer = resolve }))
    open()
    expect(within(await row()).queryByRole('button')).not.toBeInTheDocument()
    answer([])
    expect(await within(await row()).findByRole('button', { name: 'Add' })).toBeInTheDocument()
  })
})

describe('The device name', () => {
  it('names the Apple device, the Mac and Windows', () => {
    expect(deviceName('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)', 5)).toBe('iPhone')
    expect(deviceName('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Version/18.0 Safari', 5)).toBe('iPad')
    expect(deviceName('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Version/18.0 Safari', 0)).toBe('Mac')
    expect(deviceName('Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0', 0)).toBe('Windows')
    expect(deviceName('curl/8.0', 0)).toBe('Computer')
  })
})
