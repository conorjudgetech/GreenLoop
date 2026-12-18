import { useState, type FormEvent, type InputHTMLAttributes, type ReactNode } from 'react'
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ApiError, api, type Kind } from '../api'
import { AddressFinder } from '../ui/Address'
import { useAuth } from '../auth'
import { HEADER, Wordmark } from '../ui/Shell'
import { Btn, Segment, Toggle } from '../ui/kit'

const BOX = 'h-[52px] w-full rounded-[14px] border border-line bg-canvas px-4 text-[17px] text-ink outline-none placeholder:text-[#A9AFAB] focus:border-brand'

export function Page({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="min-h-dvh bg-canvas pt-[env(safe-area-inset-top)]">
      <header className={HEADER}><Wordmark to="/" /></header>
      <main className="px-4 pb-10 pt-2 md:pt-10">
        <div className="mx-auto w-full max-w-[540px] rounded-card bg-white p-6 shadow-card md:p-8">
          <h1 className="gl-greet">{title}</h1>
          {children}
        </div>
      </main>
    </div>
  )
}

export const Field = ({ label, ...rest }: InputHTMLAttributes<HTMLInputElement> & { label: string }) => (
  <label className="block">
    <span className="mb-1.5 block text-[15px] font-semibold leading-5 text-mute">{label}</span>
    <input {...rest} className={BOX} />
  </label>
)

function useSubmit(action: () => Promise<void>) {
  const nav = useNavigate()
  const from = (useLocation().state as { from?: string } | null)?.from ?? '/home'
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true); setError('')
    try { await action(); nav(from, { replace: true }) }
    catch (err) { setError(err instanceof ApiError ? err.message : 'Something went wrong. Please try again.') }
    finally { setBusy(false) }
  }
  return { submit, error, busy, from }
}

const PROVIDER: Record<string, string> = { google: 'Google', microsoft: 'Microsoft' }
const BACK: Record<string, string> = {
  cancelled: 'Sign-in was cancelled.',
  use_password: 'An account already uses that email. Sign in with your password.',
}

function Providers({ next, kind }: { next: string; kind?: Kind }) {
  const found = useQuery({ queryKey: ['providers'], queryFn: api.providers, staleTime: Infinity, retry: false })
  const names = (found.data ?? []).filter((name) => PROVIDER[name])
  if (!names.length) return null
  return (
    <div className="mt-6 flex flex-col gap-2.5">
      {names.map((name) => (
        <a key={name} href={`/api/auth/${name}/start?${new URLSearchParams({ next, ...(kind ? { kind } : {}) })}`}
          className="flex h-[52px] items-center justify-center rounded-full border border-line bg-white text-[17px] font-semibold text-ink no-underline">
          Continue with {PROVIDER[name]}
        </a>
      ))}
      <p className="m-0 mt-1 flex items-center gap-3 text-[14px] text-mute"><span className="h-px flex-1 bg-line" />or<span className="h-px flex-1 bg-line" /></p>
    </div>
  )
}

export function SignedIn() {
  const [to] = useState(() => {
    // Source: https://developer.mozilla.org/en-US/docs/Web/API/URLSearchParams/URLSearchParams
    const said = new URLSearchParams(window.location.hash.slice(1))
    const next = said.get('next') ?? '/home'
    return said.get('token') && next.startsWith('/') && !next.startsWith('//') ? next : '/login'
  })
  return <Navigate to={to} replace />
}

const ErrorLine = ({ text }: { text: string }) => (text ? <p role="alert" className="m-0 rounded-[14px] bg-[#FBEDE8] px-4 py-3 text-[15px] text-[#7A2E17]">{text}</p> : null)
const Alt = ({ children }: { children: ReactNode }) => <p className="m-0 text-center text-[17px] text-mute">{children}</p>

export function Login() {
  const { me, login } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const { submit, error, busy, from } = useSubmit(() => login(email, password))
  const [params] = useSearchParams()
  if (me) return <Navigate to="/home" replace />
  return (
    <Page title="Sign in">
      <Providers next={from} />
      <form onSubmit={submit} className="mt-6 flex flex-col gap-4">
        <ErrorLine text={BACK[params.get('sign_in') ?? ''] ?? ''} />
        <Field label="Email" type="email" autoComplete="email" placeholder="you@example.ie" required value={email} onChange={(e) => setEmail(e.target.value)} />
        <Field label="Password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        <ErrorLine text={error} />
        <Btn type="submit" busy={busy} className="mt-2 h-[52px] text-[17px]">Sign in</Btn>
        <Alt>New here? <Link to="/register" state={{ from }} className="font-semibold no-underline">Create account</Link></Alt>
      </form>
    </Page>
  )
}

const KINDS: [Kind, string][] = [['business', 'Business'], ['charity', 'Organisation'], ['individual', 'Individual']]

export function Register() {
  const { me, register } = useAuth()
  const [params] = useSearchParams()
  const signed = params.get('with') ?? ''
  const who = useQuery({ queryKey: ['identity', signed], queryFn: () => api.identity(signed), enabled: !!signed, retry: false })
  const [f, setF] = useState({ name: '', person: '', email: '', password: '', kind: (params.get('kind') ?? 'business') as Kind, address: '', food: false })
  const [named, setNamed] = useState(false)
  if (who.data && !named) {
    setNamed(true)
    setF({ ...f, name: f.name || who.data.name, person: f.person || who.data.name.split(' ')[0] })
  }
  const set = (k: 'name' | 'person' | 'email' | 'password') => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  const one = f.kind === 'individual'
  const { submit, error, busy, from } = useSubmit(() => register({
    name: f.name, email: f.email, password: f.password, kind: f.kind, address: f.address,
    person_name: one ? '' : f.person.trim(), sells_food: f.kind === 'business' && f.food,
    ...(who.data ? { identity: signed } : {}),
  }))
  if (me) return <Navigate to="/home" replace />
  return (
    <Page title="Create account">
      {!signed && <Providers next={from} kind={f.kind} />}
      <form onSubmit={submit} className="mt-6 flex flex-col gap-4">
        {who.data && (
          <p className="m-0 flex items-center gap-2 rounded-[14px] bg-chip px-4 py-3 text-[15px]">
            <span className="min-w-0 flex-1 truncate">With {who.data.provider} as {who.data.email}</span>
            <Link to="/register" className="flex-none font-semibold text-brand no-underline">Use email</Link>
          </p>
        )}
        {who.isError && <ErrorLine text="That sign-in has expired. Try again." />}
        <Segment label="Account" options={KINDS} value={f.kind} onChange={(kind) => setF({ ...f, kind })} />
        <Field label={one ? 'Name' : f.kind === 'charity' ? 'Organisation name' : 'Business name'} required value={f.name} onChange={set('name')} autoComplete={one ? 'name' : 'organization'} />
        {!one && <Field label="First name" value={f.person} onChange={set('person')} autoComplete="given-name" />}
        {f.kind === 'business' && (
          <div className="flex items-center gap-3 rounded-xl bg-white px-4 py-3 shadow-card">
            <span className="min-w-0 flex-1 text-[15px] font-semibold leading-5">Sells food</span>
            <Toggle on={f.food} label="Sells food" onChange={(food) => setF({ ...f, food })} />
          </div>
        )}
        <div>
          <span className="mb-1.5 block text-[15px] font-semibold leading-5 text-mute">{one ? 'Area' : 'Address'}</span>
          <AddressFinder label={one ? 'Area' : 'Address'} placeholder={one ? 'Stoneybatter' : 'Start typing your address'}
            value={f.address} onChange={(address) => setF({ ...f, address })} />
        </div>
        {!who.data && (
          <>
            <Field label="Email" type="email" required value={f.email} onChange={set('email')} autoComplete="email" />
            <Field label="Password" type="password" required minLength={8} value={f.password} onChange={set('password')} autoComplete="new-password" />
          </>
        )}
        <ErrorLine text={error} />
        <Btn type="submit" busy={busy} className="mt-2 h-[52px] text-[17px]">Create account</Btn>
        <Alt>Have an account? <Link to="/login" state={{ from }} className="font-semibold no-underline">Sign in</Link></Alt>
      </form>
    </Page>
  )
}
