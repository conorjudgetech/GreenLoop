import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Login, Register } from './Auth'

const auth = vi.hoisted(() => ({ login: vi.fn(), register: vi.fn() }))
vi.mock('../auth', () => ({ useAuth: () => ({ me: undefined, login: auth.login, register: auth.register }) }))
const places = vi.hoisted(() => vi.fn())
const providers = vi.hoisted(() => vi.fn())
const identity = vi.hoisted(() => vi.fn())
vi.mock('../api', async (real) => ({ ...(await real<typeof import('../api')>()), api: { places, providers, identity } }))

function show(path: string) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route path="/home" element={<p>Home</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => { vi.clearAllMocks(); providers.mockResolvedValue([]) })

describe('Google and Microsoft', () => {
  it('offers each sign-in that is set up above the email form', async () => {
    providers.mockResolvedValue(['google', 'microsoft'])
    show('/login')
    expect(await screen.findByRole('link', { name: 'Continue with Google' })).toHaveAttribute('href', '/api/auth/google/start?next=%2Fhome')
    expect(screen.getByRole('link', { name: 'Continue with Microsoft' })).toHaveAttribute('href', '/api/auth/microsoft/start?next=%2Fhome')
  })
  it('says why a sign-in came back without signing in', async () => {
    show('/login?sign_in=use_password')
    expect(screen.getByRole('alert')).toHaveTextContent('An account already uses that email. Sign in with your password.')
  })
  it('finishes an account from a Google sign-in with no email or password to type', async () => {
    auth.register.mockResolvedValue(undefined)
    identity.mockResolvedValue({ provider: 'Google', email: 'ciara@example.ie', name: 'Ciara Walsh' })
    show('/register?with=signed-1&kind=individual')
    expect(await screen.findByText('With Google as ciara@example.ie')).toBeInTheDocument()
    expect(screen.getByLabelText('Name')).toHaveValue('Ciara Walsh')
    expect(screen.queryByLabelText('Password')).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Continue with/ })).not.toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Area'), 'Stoneybatter')
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))
    expect(auth.register).toHaveBeenCalledWith(expect.objectContaining({ identity: 'signed-1', kind: 'individual', name: 'Ciara Walsh' }))
  })
})

describe('Sign in', () => {
  it('signs in with an email and a password and opens Home', async () => {
    auth.login.mockResolvedValue(undefined)
    show('/login')
    expect(screen.getByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Email'), 'aine@ainescafe.ie')
    await userEvent.type(screen.getByLabelText('Password'), 'harbour-lantern')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(auth.login).toHaveBeenCalledWith('aine@ainescafe.ie', 'harbour-lantern')
    expect(await screen.findByText('Home')).toBeInTheDocument()
  })

  it('links to Create account and draws no map', () => {
    show('/login')
    expect(screen.getByRole('link', { name: 'Create account' })).toHaveAttribute('href', '/register')
    expect(screen.queryByRole('region', { name: /map/i })).not.toBeInTheDocument()
  })
})

describe('Create account', () => {
  const fill = async (name: string) => {
    await userEvent.type(screen.getByLabelText(/^(Business name|Name)$/), name)
    await userEvent.type(screen.getByLabelText('Email'), 'a@example.ie')
    await userEvent.type(screen.getByLabelText('Password'), 'long-enough')
  }

  it('offers a business, an organisation or an individual, with a business first', () => {
    show('/register')
    const radios = screen.getAllByRole('radio').map((r) => r.textContent)
    expect(radios).toEqual(['Business', 'Organisation', 'Individual'])
    expect(screen.getByRole('radio', { name: 'Business' })).toHaveAttribute('aria-checked', 'true')
  })

  it('suggests addresses after a pause in typing and uses the one picked', async () => {
    auth.register.mockResolvedValue(undefined)
    places.mockResolvedValue([
      { label: 'Manor Street, Stoneybatter, Dublin', area: 'Stoneybatter', lat: 53.35, lon: -6.28 },
      { label: 'Manor Place, Stoneybatter, Dublin', area: 'Stoneybatter', lat: 53.35, lon: -6.29 },
    ])
    show('/register')
    await fill('Áine’s Café')
    await userEvent.type(screen.getByLabelText('First name'), 'Áine')
    await userEvent.click(screen.getByRole('switch', { name: 'Sells food' }))
    await userEvent.type(screen.getByLabelText('Address'), 'manor street')
    await userEvent.click(await screen.findByRole('option', { name: 'Manor Street, Stoneybatter, Dublin' }))
    expect(places).toHaveBeenCalledTimes(1)
    expect(places).toHaveBeenCalledWith('manor street')
    expect(screen.queryByRole('listbox', { name: 'Addresses found' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))
    expect(auth.register).toHaveBeenCalledWith({
      name: 'Áine’s Café', email: 'a@example.ie', password: 'long-enough', kind: 'business', address: 'Manor Street, Stoneybatter, Dublin',
      person_name: 'Áine', sells_food: true,
    })
  })

  it('picks a suggestion with the arrow keys and Enter', async () => {
    places.mockResolvedValue([
      { label: 'Manor Street, Stoneybatter, Dublin', area: 'Stoneybatter', lat: 53.35, lon: -6.28 },
      { label: 'Manor Place, Stoneybatter, Dublin', area: 'Stoneybatter', lat: 53.35, lon: -6.29 },
    ])
    show('/register')
    const box = screen.getByLabelText('Address')
    await userEvent.type(box, 'manor')
    expect(await screen.findByText('Addresses © OpenStreetMap contributors')).toBeInTheDocument()
    await userEvent.keyboard('{ArrowDown}{ArrowDown}{Enter}')
    expect(box).toHaveValue('Manor Place, Stoneybatter, Dublin')
  })

  it('waits for three letters before suggesting anything', async () => {
    show('/register')
    await userEvent.type(screen.getByLabelText('Address'), 'ma')
    await new Promise((done) => setTimeout(done, 400))
    expect(places).not.toHaveBeenCalled()
  })

  it('takes an individual\'s address as typed when nothing is looked up', async () => {
    auth.register.mockResolvedValue(undefined)
    show('/register')
    await userEvent.click(screen.getByRole('radio', { name: 'Individual' }))
    await fill('John Byrne')
    places.mockResolvedValue([])
    await userEvent.type(screen.getByLabelText('Area'), 'Manor Street, Dublin 7')
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))
    expect(auth.register).toHaveBeenCalledWith({
      name: 'John Byrne', email: 'a@example.ie', password: 'long-enough', kind: 'individual', address: 'Manor Street, Dublin 7',
      person_name: '', sells_food: false,
    })
    expect(screen.queryByLabelText('First name')).not.toBeInTheDocument()
  })
})
