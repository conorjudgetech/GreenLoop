import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { api, type AdminPage } from '../api'
import { AdminScreen } from './Admin'

vi.mock('../auth', () => ({ useAuth: () => ({ me: { id: 'o1', name: 'Operator' }, logout: vi.fn() }) }))
vi.mock('../api', async (orig) => {
  const real = await orig<typeof import('../api')>()
  return { ...real, api: { admin: vi.fn() } }
})
const m = vi.mocked(api, true)

const page: AdminPage = {
  days: 30,
  accounts: { businesses: 9, organisations: 1, individuals: 2, active_this_week: 4, signups: [{ day: '2026-12-13', count: 3 }] },
  market: { listings_live: 7, requests_open: 5, deals: { agreed: 2, completed: 11 }, kg_kept: 84.5 },
  agents: { deals: 6, moves_per_deal: 3.2, blocked: 2 },
  models: [{ call: 'Agent move', model: 'gpt-4.1-mini', calls: 40, failed: 1, input_tokens: 52000, output_tokens: 3100, ms: 1800, usd: 0.0258 }],
  model_usd: 0.0258,
  pages: [{ path: '/home', views: 31 }],
  views: [{ day: '2026-12-13', count: 31 }],
  outbox: [{ id: 'm1', email: 'ciara@example.ie', subject: 'Your bag from Áine’s Café', text: 'Pastries and a sandwich\nCode 4821', status: 'Not sent', reason: 'SMTP_HOST is not set.', at: '2026-12-13T17:00:00Z' }],
}

const show = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><AdminScreen /></MemoryRouter>
  </QueryClientProvider>,
)

describe('Operator page', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2026-12-13T12:00:00Z'))
  })
  afterEach(() => vi.useRealTimers())

  it('draws a bar for each of the last 30 days with the total over them', async () => {
    m.admin.mockResolvedValue(page)
    show()
    const signups = await screen.findByRole('region', { name: 'Sign-ups' })
    expect(within(signups).getAllByRole('listitem')).toHaveLength(30)
    expect(within(signups).getByLabelText('14 Nov: 0')).toBeInTheDocument()
    expect(within(signups).getByText('3')).toBeInTheDocument()
    expect(within(signups).getByText('Today')).toBeInTheDocument()
  })
  it('adds up the accounts and shows handovers and what the models cost', async () => {
    m.admin.mockResolvedValue(page)
    show()
    expect(await screen.findByText('Accounts', { selector: 'span' })).toBeInTheDocument()
    expect(screen.getByText('12')).toBeInTheDocument()
    expect(screen.getAllByText('$0.0258')).toHaveLength(3)
    expect(screen.getByLabelText('13 Dec: 3')).toBeInTheDocument()
  })
  it('lists every kind of model call with its tokens, failures and time', async () => {
    m.admin.mockResolvedValue(page)
    show()
    const table = await screen.findByRole('table', { name: 'Model calls' })
    const [, row] = within(table).getAllByRole('row')
    expect(within(row).getAllByRole('cell').map((c) => c.textContent)).toEqual(['Agent move', 'gpt-4.1-mini', '40', '1', '52,000', '3,100', '1.8 s', '$0.0258'])
  })
  it('shows each email in the outbox with its status and opens it to the message and why it was not sent', async () => {
    m.admin.mockResolvedValue(page)
    show()
    const mail = await screen.findByRole('button', { name: /ciara@example.ie/ })
    expect(mail).toHaveTextContent('Not sent')
    await userEvent.click(mail)
    expect(screen.getByText('Your bag from Áine’s Café')).toBeInTheDocument()
    expect(screen.getByText(/Code 4821/)).toBeInTheDocument()
    expect(screen.getByText('SMTP_HOST is not set.')).toBeInTheDocument()
  })
  it('says when nobody may see it', async () => {
    m.admin.mockRejectedValue(new Error('This page is for GreenLoop\'s operators.'))
    show()
    expect(await screen.findByRole('alert')).toHaveTextContent('This page is for GreenLoop\'s operators.')
  })
})
