import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { Panes } from './Shell'

const auth = vi.hoisted(() => ({ me: { id: 'a1', name: "Áine's Café", email: 'aine@greenloop.example', area: 'Stoneybatter', face_url: '/seed/face-aine.jpg' as string | null, person_name: undefined as string | undefined }, logout: vi.fn() }))
vi.mock('../auth', () => ({ useAuth: () => auth }))

const show = (path = '/home') => render(<MemoryRouter initialEntries={[path]}><Panes map={<p>the map</p>}><p>the content</p></Panes></MemoryRouter>)

describe('the shell', () => {
  it('has the tabs Home, Browse and Activity and no tab for Rules or the round', () => {
    show()
    const tabs = within(screen.getAllByRole('navigation', { name: 'Main' })[0]).getAllByRole('link').map((tab) => tab.textContent)
    expect(tabs).toEqual(['Home', 'Browse', 'Activity'])
  })
  it('marks the tab of the screen that is open', () => {
    show('/deals/d1')
    const home = within(screen.getAllByRole('navigation', { name: 'Main' })[0]).getByRole('link', { name: 'Home' })
    expect(home).toHaveAttribute('aria-current', 'page')
  })
  it('opens a menu from the owner\'s face with who is signed in, Settings and Sign out', async () => {
    show()
    const face = screen.getByRole('button', { name: 'Account' })
    expect(face.querySelector('img')).toHaveAttribute('src', '/seed/face-aine.jpg')
    expect(screen.queryByRole('menu')).toBeNull()
    await userEvent.click(face)
    const menu = screen.getByRole('menu', { name: 'Account' })
    expect(menu).toHaveTextContent('aine@greenloop.example')
    expect(within(menu).getAllByRole('menuitem').map((item) => item.textContent)).toEqual(['Settings', 'Sign out'])
    expect(within(menu).getByRole('menuitem', { name: 'Settings' })).toHaveAttribute('href', '/settings')
    await userEvent.click(within(menu).getByRole('menuitem', { name: 'Sign out' }))
    expect(auth.logout).toHaveBeenCalled()
  })
  it('closes the menu on Escape', async () => {
    show()
    await userEvent.click(screen.getByRole('button', { name: 'Account' }))
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('menu')).toBeNull()
  })
  it('shows the initial of the person when there is no face yet', () => {
    auth.me.face_url = null
    const { unmount } = show()
    expect(screen.getByRole('button', { name: 'Account' })).toHaveTextContent('Á')
    unmount()
    auth.me.person_name = 'Conor'
    show()
    expect(screen.getByRole('button', { name: 'Account' })).toHaveTextContent('C')
    auth.me.person_name = undefined
    auth.me.face_url = '/seed/face-aine.jpg'
  })
  it('puts the content first and the map beside it', () => {
    show()
    expect(screen.getByText('the content').compareDocumentPosition(screen.getByText('the map')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })
})
