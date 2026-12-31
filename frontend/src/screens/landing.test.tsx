import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { api, token } from '../api'
import { Landing } from './Landing'
import { Privacy } from './Privacy'
import { PublicListing } from './Public'

vi.mock('../api', async (orig) => {
  const real = await orig<typeof import('../api')>()
  return { ...real, api: { publicListing: vi.fn(), reserve: vi.fn() } }
})
const m = vi.mocked(api, true)

function show(path: string, route: string, ui: React.ReactElement) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Routes><Route path={route} element={ui} /><Route path="/home" element={<p>Home</p>} /><Route path="/register" element={<p>Create account page</p>} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

afterEach(() => token.clear())

describe('Landing', () => {
  it('is one screen: what GreenLoop is, Create account, Sign in and today\'s bags', () => {
    show('/', '/', <Landing />)
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Pass on what you don’t need.')
    const links = within(screen.getByRole('main')).getAllByRole('link')
    expect(links.map((link) => [link.textContent, link.getAttribute('href')])).toEqual([
      ['Create account', '/register'], ['Sign in', '/login'], ['See today’s bags', '/bags'],
    ])
    expect(screen.queryByRole('img')).toBeNull()
  })

  it('links to the privacy page from its footer', () => {
    show('/', '/', <Landing />)
    expect(within(screen.getByRole('contentinfo')).getByRole('link', { name: 'Privacy' })).toHaveAttribute('href', '/privacy')
  })

  it('has a privacy page that says what Google sign-in gives GreenLoop and who else sees data', () => {
    show('/privacy', '/privacy', <Privacy />)
    expect(screen.getByRole('heading', { name: 'Google and Microsoft sign-in' })).toBeInTheDocument()
    const sharing = screen.getByText(/^We share only the data each service needs/)
    for (const service of ['Azure OpenAI', 'Gemini', 'Stripe', 'Square', 'Gophr', 'Brevo', 'Photon', 'OpenFreeMap', 'Apple', 'Mozilla']) {
      expect(sharing).toHaveTextContent(service)
    }
    expect(screen.getByRole('link', { name: 'greenloop-support@googlegroups.com' })).toHaveAttribute('href', 'mailto:greenloop-support@googlegroups.com')
  })

  it('sends someone signed in to Home', () => {
    token.set('t')
    show('/', '/', <Landing />)
    expect(screen.getByText('Home')).toBeInTheDocument()
  })
})

describe('Public listing', () => {
  it('shows the listing with its seller, price and quantity, and asks a stranger to create an account to claim it', async () => {
    m.publicListing.mockResolvedValue({ id: 'l1', title: 'Glass jars', description: '', quantity: 30, unit: 'pieces', price_cents: 0, photo_url: null, category: 'packaging_containers', seller: { name: 'Finch and Marrow Deli', area: 'Smithfield' }, status: 'live' })
    show('/p/l1', '/p/:id', <PublicListing />)
    expect(await screen.findByRole('heading', { name: 'Glass jars' })).toBeInTheDocument()
    expect(screen.getByText('Finch and Marrow Deli, Smithfield')).toBeInTheDocument()
    expect(screen.getByText('Free')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Reserve' }))
    expect(await screen.findByText('Create account page')).toBeInTheDocument()
    expect(m.reserve).not.toHaveBeenCalled()
  })
})
