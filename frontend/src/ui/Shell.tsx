import { useState, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { ChartColumn, House, List, Map as MapIcon, Search } from 'lucide-react'
import { useAuth } from '../auth'
import { useEscape } from './Camera'
import { Face } from './kit'
import { Logo } from './Logo'

const TABS = [
  { to: '/home', label: 'Home', icon: House, also: ['/deals', '/round', '/new', '/scan', '/listings', '/requests', '/bag/', '/orders'] },
  { to: '/browse', label: 'Browse', icon: Search, also: ['/bags', '/businesses'] },
  { to: '/impact', label: 'Activity', icon: ChartColumn, also: [] as string[] },
]

function useTab() {
  const { pathname } = useLocation()
  return TABS.find((t) => [t.to, ...t.also].some((path) => pathname.startsWith(path)))?.to
}

export const Wordmark = ({ to = '/home' }: { to?: string }) => (
  <Link to={to} className="flex items-center gap-2.5 text-ink no-underline">
    <Logo size={28} />
    <span className="font-display text-[23px] font-bold leading-7 tracking-[-0.01em]">GreenLoop</span>
  </Link>
)

export const HEADER = 'flex h-14 flex-none items-center gap-2 px-4 md:h-[72px] md:px-8'

function AccountMenu({ onClose }: { onClose: () => void }) {
  const { me, logout } = useAuth()
  useEscape(onClose)
  const item = 'flex h-11 w-full items-center border-t border-chip text-left text-[15px] font-medium text-ink no-underline'
  return (
    <>
      <button type="button" aria-label="Close" tabIndex={-1} onClick={onClose} className="fixed inset-0 z-30 cursor-default" />
      <div role="menu" aria-label="Account" className="absolute right-4 top-[52px] z-40 w-60 rounded-box bg-white px-4 py-1.5 shadow-float md:right-8 md:top-[62px]">
        <div className="flex h-[60px] flex-col justify-center">
          <p className="m-0 truncate text-[15px] font-semibold leading-5">{me?.name}</p>
          <p className="m-0 truncate text-[13px] font-medium leading-[18px] text-mute">{me?.email}</p>
        </div>
        <Link role="menuitem" to="/settings" onClick={onClose} className={item}>Settings</Link>
        <button type="button" role="menuitem" onClick={logout} className={item}>Sign out</button>
      </div>
    </>
  )
}

function Account() {
  const { me } = useAuth()
  const [open, setOpen] = useState(false)
  return (
    <>
      <button type="button" aria-label="Account" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)} className="rounded-full">
        <Face name={me?.person_name || me?.name || ''} url={me?.face_url} size={36} mine />
      </button>
      {open && <AccountMenu onClose={() => setOpen(false)} />}
    </>
  )
}

function TopBar({ extra }: { extra?: ReactNode }) {
  const tab = useTab()
  return (
    <header className={`relative z-30 ${HEADER}`}>
      <Wordmark />
      <nav aria-label="Main" className="absolute left-1/2 top-1/2 hidden -translate-x-1/2 -translate-y-1/2 gap-0.5 rounded-full bg-sand p-[3px] md:flex">
        {TABS.map((t) => (
          <Link key={t.to} to={t.to} aria-current={tab === t.to ? 'page' : undefined}
            className={`rounded-full px-[18px] py-[7px] text-[15px] leading-5 no-underline transition-colors ${tab === t.to ? 'bg-white font-semibold text-ink shadow-pill' : 'font-medium text-soft'}`}>{t.label}</Link>
        ))}
      </nav>
      <div className="ml-auto flex items-center gap-2">
        {extra}
        <Account />
      </div>
    </header>
  )
}

function BottomTabs() {
  const tab = useTab()
  return (
    <nav aria-label="Main" className="grid flex-none grid-cols-3 border-t border-line bg-white pb-[env(safe-area-inset-bottom)] md:hidden">
      {TABS.map((t) => (
        <Link key={t.to} to={t.to} aria-current={tab === t.to ? 'page' : undefined}
          className={`flex flex-col items-center gap-[3px] pb-2 pt-2.5 text-[12px] font-semibold leading-4 no-underline ${tab === t.to ? 'text-brand' : 'text-mute'}`}>
          <t.icon size={24} aria-hidden="true" />{t.label}
        </Link>
      ))}
    </nav>
  )
}

const FRAME = 'flex h-dvh flex-col bg-canvas pt-[env(safe-area-inset-top)]'

export function Panes({ children, footer, map, narrow }: { children: ReactNode; footer?: ReactNode; map?: ReactNode; narrow?: boolean }) {
  const [showMap, setShowMap] = useState(false)
  const toggle = map && (
    <button type="button" onClick={() => setShowMap(!showMap)} className="inline-flex h-[34px] items-center gap-1.5 rounded-full bg-sand px-3 text-[14px] font-semibold md:hidden">
      {showMap ? <><List size={16} aria-hidden="true" />List</> : <><MapIcon size={16} aria-hidden="true" />Map</>}
    </button>
  )
  return (
    <div className={FRAME}>
      <TopBar extra={toggle} />
      <div className="flex min-h-0 flex-1 md:gap-6 md:px-8 md:pb-8">
        <main className={`min-h-0 w-full flex-col ${map ? 'flex-none md:w-[400px] lg:w-[472px]' : narrow ? 'mx-auto max-w-[600px]' : 'mx-auto max-w-[960px]'} ${showMap ? 'hidden md:flex' : 'flex'}`}>
          <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-4 md:px-0">{children}</div>
          {footer && <div className="flex-none px-4 pb-4 pt-2 md:px-0 md:pb-0">{footer}</div>}
        </main>
        {map && (
          <div className={`min-h-0 flex-1 md:block ${showMap ? 'block' : 'hidden'}`}>
            <div className="relative h-full overflow-hidden md:rounded-[22px]">{map}</div>
          </div>
        )}
      </div>
      <BottomTabs />
    </div>
  )
}
