import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, token, type Business, type Registration } from './api'
import { ErrorNote, Loading } from './ui/Bits'

interface Auth {
  me: Business | undefined
  error: Error | null
  login: (email: string, password: string) => Promise<void>
  register: (b: Registration) => Promise<void>
  logout: () => void
}
const Ctx = createContext<Auth | null>(null)
export const useAuth = () => {
  const c = useContext(Ctx)
  if (!c) throw new Error('useAuth needs AuthProvider')
  return c
}

const handedBack = () => {
  if (window.location.pathname !== '/signed-in') return
  const signed = new URLSearchParams(window.location.hash.slice(1)).get('token')
  if (signed) token.set(signed)
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient()
  const [signedIn, setSignedIn] = useState(() => { handedBack(); return !!token.get() })
  const { data: me, error } = useQuery({ queryKey: ['me'], queryFn: api.me, enabled: signedIn, retry: false })

  const logout = () => { token.clear(); qc.clear(); setSignedIn(false) }
  useEffect(() => {
    window.addEventListener('gl-signed-out', logout)
    return () => window.removeEventListener('gl-signed-out', logout)
  })
  const enter = (r: { token: string; business: Business }) => {
    qc.clear(); token.set(r.token); qc.setQueryData(['me'], r.business); setSignedIn(true)
  }
  const value: Auth = {
    me: signedIn ? me : undefined,
    error: signedIn ? error : null,
    login: async (email, password) => enter(await api.login({ email, password })),
    register: async (b) => enter(await api.register(b)),
    logout,
  }
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function RequireAuth({ children }: { children: ReactNode }) {
  const { me, error } = useAuth()
  const loc = useLocation()
  if (!token.get()) return <Navigate to="/login" state={{ from: loc.pathname + loc.search }} replace />
  if (error) return <main className="p-5"><ErrorNote error={error} retry={() => window.location.reload()} /></main>
  if (!me) return <Loading />
  return <>{children}</>
}
