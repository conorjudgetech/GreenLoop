import { useEffect, useRef } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, ApiError, count, unitPrice, token } from '../api'
import { HEADER, Wordmark } from '../ui/Shell'
import { Btn, Clear, Group, Problem, Row, Thumb } from '../ui/kit'
import { Loading } from '../ui/Bits'

export function PublicListing() {
  const { id = '' } = useParams()
  const [params] = useSearchParams()
  const nav = useNavigate()
  const q = useQuery({ queryKey: ['public', id], queryFn: () => api.publicListing(id) })
  const reserve = useMutation({
    mutationFn: () => api.reserve(id, { price_cents: q.data?.price_cents, listed: q.data?.quantity }),
    onSuccess: (d) => nav(`/deals/${d.id}`, { replace: true }),
    onError: (e) => { if (e instanceof ApiError && e.code === 'add_passkey') nav('/settings'); else q.refetch() },
  })
  const auto = useRef(false)
  const l = q.data
  const signedIn = !!token.get()

  const claimNow = reserve.mutate
  useEffect(() => {
    if (l?.status === 'live' && signedIn && params.get('claim') && !auto.current) { auto.current = true; claimNow() }
  }, [l, signedIn, params, claimNow])

  const claim = () => (signedIn ? reserve.mutate() : nav('/register', { state: { from: `/p/${id}?claim=1` } }))
  return (
    <div className="min-h-dvh bg-canvas pt-[env(safe-area-inset-top)]">
      <header className={HEADER}>
        <Wordmark to="/" />
        {!signedIn && <Link to="/login" className="ml-auto flex h-11 items-center text-[17px] font-semibold no-underline">Sign in</Link>}
      </header>
      <main className="mx-auto max-w-[520px] px-5 pb-10 pt-1">
        {q.isError && <Problem error={q.error} />}
        {q.isPending && <Loading />}
        {l && (
          <>
            {l.photo_url && <Thumb title={l.title} photo={l.photo_url} category={l.category} className="mt-2 aspect-[3/2] w-full rounded-[20px]" />}
            <h1 className="mt-3 font-display text-[30px] font-bold leading-9 tracking-[-0.02em]">{l.title}</h1>
            <p className="m-0 text-[16px] font-medium text-mute">{l.seller.name}, {l.seller.area}</p>
            <Group className="mt-3">
              <Row label="Price" value={unitPrice(l)} />
              <Row label="Quantity" value={count(l)} />
              {l.description && <Row label="Note" value={l.description} />}
            </Group>
            {reserve.isError && <div className="mt-3"><Problem error={reserve.error} /></div>}
            <div className="mt-4 grid">
              {l.status === 'live'
                ? <Btn onClick={claim} busy={reserve.isPending}>Reserve</Btn>
                : <Clear>Gone</Clear>}
            </div>
          </>
        )}
      </main>
    </div>
  )
}
