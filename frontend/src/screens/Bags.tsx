import { useState, type FormEvent, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ScanLine } from 'lucide-react'
import { api, type OrderStatus, type PublicBag } from '../api'
import { useAuth } from '../auth'
import { euro, hm, span } from '../fmt'
import { HEADER, Panes, Wordmark } from '../ui/Shell'
import { BackBtn, Btn, Clear, Confirm, Group, Label, Problem, Row, RowInput, Status, Thumb } from '../ui/kit'
import { PassCard } from '../ui/Pass'
import { Loading } from '../ui/Bits'

const WORD: Record<OrderStatus, string> = { reserved: 'Reserved', paid: 'Paid', collected: 'Collected', cancelled: 'Cancelled' }
const STEP: Record<OrderStatus, number> = { reserved: 3, paid: 4, collected: 5, cancelled: 0 }

function Public({ children }: { children: ReactNode }) {
  const { me } = useAuth()
  if (me) return <Panes narrow>{children}</Panes>
  return (
    <div className="min-h-dvh bg-canvas pt-[env(safe-area-inset-top)]">
      <header className={HEADER}><Wordmark to="/bags" /></header>
      <main className="mx-auto max-w-[520px] px-5 pb-10 pt-1">{children}</main>
    </div>
  )
}

const place = (bag: PublicBag) => [bag.business.name, bag.business.area, bag.distance_km != null && `${bag.distance_km} km`].filter(Boolean).join(', ')

function Picture({ bag }: { bag: PublicBag }) {
  if (!bag.photo_url) return null
  return <Thumb title={bag.title} photo={bag.photo_url} category="food_beverage" className="mt-2 aspect-[3/2] w-full rounded-[20px]" />
}

const Price = ({ bag }: { bag: { price_cents: number; worth_cents: number } }) => (
  <><s className="mr-1.5 font-normal">{euro(bag.worth_cents)}</s><span className="font-semibold text-ink">{euro(bag.price_cents)}</span></>
)

function Heading({ bag }: { bag: PublicBag }) {
  return (
    <>
      <h1 className="mt-3 font-display text-[30px] font-bold leading-9 tracking-[-0.02em]">{bag.title}</h1>
      <p className="m-0 text-[16px] font-medium text-mute">{place(bag)}</p>
    </>
  )
}

const tied = (address: string) => address.replace(/ (\d+\w?)$/, '\u00a0$1')
const Back = ({ to }: { to: string }) => <div className="pb-2 pt-1"><BackBtn to={to} /></div>

export function BagsScreen() {
  const bags = useQuery({ queryKey: ['open-bags'], queryFn: api.openBags })
  return (
    <Public>
      <h1 className="mt-2 font-display text-[30px] font-bold leading-9 tracking-[-0.02em]">Bags</h1>
      {bags.isError && <div className="mt-3"><Problem error={bags.error} /></div>}
      {bags.isPending && <Loading />}
      {bags.data?.length === 0 && <p className="m-0 mt-3 rounded-[14px] bg-chip px-4 py-3 text-[15px] font-semibold">None today</p>}
      <div className="mt-3 flex flex-col gap-2.5">
        {bags.data?.map((bag) => (
          <Link key={bag.id} to={`/bags/${bag.id}`} className="gl-card block overflow-hidden rounded-[20px] bg-white text-ink no-underline">
            {bag.photo_url && <Thumb title={bag.title} photo={bag.photo_url} category="food_beverage" className="block aspect-[3/2] w-full" />}
            <span className="block px-4 pb-3 pt-2.5">
              <span className="block truncate text-[16px] font-semibold leading-[21px]">{bag.title}</span>
              <span className="block truncate text-[14px] leading-5 text-mute">{place(bag)}</span>
              <span className="block truncate text-[14px] leading-5 text-mute">
                <Price bag={bag} />, {span(bag.collect_from, bag.collect_to)}, {bag.left ? `${bag.left} left` : 'Sold out'}
              </span>
            </span>
          </Link>
        ))}
      </div>
    </Public>
  )
}

export function BagPage() {
  const { id = '' } = useParams()
  const nav = useNavigate()
  const { me } = useAuth()
  const [typed, setEmail] = useState('')
  const email = me?.email ?? typed
  const bag = useQuery({ queryKey: ['public-bag', id], queryFn: () => api.publicBag(id) })
  const reserve = useMutation({
    mutationFn: () => api.orderBag(id, email.trim()),
    onSuccess: ({ order, checkout_url }) => (checkout_url ? window.location.assign(checkout_url) : nav(`/orders/${order.token}`)),
  })
  const submit = (e: FormEvent) => { e.preventDefault(); reserve.mutate() }
  const b = bag.data
  const open = !!b && b.open && b.left > 0 && !b.mine
  const word = !b ? '' : !b.open ? 'Closed' : b.left === 0 ? 'Sold out' : b.price_cents ? `Reserve and pay ${euro(b.price_cents)}` : 'Reserve'
  return (
    <Public>
      <Back to={me ? '/browse' : '/bags'} />
      {bag.isError && <div className="mt-3"><Problem error={bag.error} /></div>}
      {bag.isPending && <Loading />}
      {b && (
        <form onSubmit={submit}>
          <Picture bag={b} />
          <Heading bag={b} />
          <Group className="mt-3">
            <Row label="Price" value={<Price bag={b} />} />
            <Row label="Collection" value={span(b.collect_from, b.collect_to)} />
            {b.business.address && <Row label="Address" value={tied(b.business.address)} />}
            <Row label="Bags left" value={`${b.left} of ${b.quantity}`} />
          </Group>
          {!me && (
            <Group className="mt-3">
              <RowInput label="Email" type="email" autoComplete="email" inputMode="email" placeholder="you@example.ie" required value={typed} onChange={(e) => setEmail(e.target.value)} />
            </Group>
          )}
          {reserve.isError && <div className="mt-3"><Problem error={reserve.error} /></div>}
          <div className="mt-4 grid">
            <Btn type="submit" busy={reserve.isPending} disabled={!open || !email.includes('@')}>{word}</Btn>
          </div>
        </form>
      )}
    </Public>
  )
}

export function OrderPage() {
  const { token = '' } = useParams()
  const [params] = useSearchParams()
  const sessionId = params.get('session_id') ?? undefined
  const order = useQuery({
    queryKey: ['order', token],
    queryFn: () => api.order(token, sessionId),
    refetchInterval: (q) => (q.state.data?.status === 'reserved' ? 3000 : false),
  })
  const { me } = useAuth()
  const o = order.data
  return (
    <Public>
      {me && <Back to="/home" />}
      {order.isError && <div className="mt-3"><Problem error={order.error} /></div>}
      {order.isPending && <Loading />}
      {o?.pass && (
        <div className="mt-2">
          <PassCard item={o.pass.item} from={o.pass.from} to={o.pass.to} number={o.pass.number} url={o.pass.scan_url} code={o.pass.code}
            when={span(o.bag.collect_from, o.bag.collect_to)} price={`${euro(o.bag.price_cents)}, paid`} note="Show this at the counter" used={o.status === 'collected'} />
          {o.bag.business.address && <Group className="mt-3"><Row label="Address" value={tied(o.bag.business.address)} /></Group>}
        </div>
      )}
      {o && !o.pass && (
        <>
          <Picture bag={o.bag} />
          <Heading bag={o.bag} />
          <div className="gl-card mt-4 rounded-[20px] bg-white px-4 py-5 text-center">
            <p className="m-0 text-[13px] text-mute">Code</p>
            <p className="m-0 font-mono text-[64px] font-semibold leading-[72px] tracking-[0.12em]">{o.code ?? '····'}</p>
            <span className="mt-1 inline-flex"><Status step={STEP[o.status]} word={WORD[o.status]} /></span>
          </div>
          <Group className="mt-3">
            <Row label="Price" value={euro(o.bag.price_cents)} />
            <Row label="Collection" value={span(o.bag.collect_from, o.bag.collect_to)} />
          </Group>
        </>
      )}
    </Public>
  )
}

export function BagScreen() {
  const { id = '' } = useParams()
  const qc = useQueryClient()
  const [closing, setClosing] = useState(false)
  // Source: https://tanstack.com/query/latest/docs/framework/react/guides/polling
  const bag = useQuery({ queryKey: ['bag', id], queryFn: () => api.bag(id), refetchInterval: 4000 })
  const done = () => qc.invalidateQueries()
  const close = useMutation({ mutationFn: () => api.closeBag(id), onSuccess: () => { setClosing(false); done() } })
  const b = bag.data
  const waiting = b ? b.orders.filter((order) => order.status === 'paid').length : 0
  const footer = b && waiting > 0 && <div className="grid"><Btn to={`/scan/bags/${id}`}><ScanLine size={18} aria-hidden="true" />Scan</Btn></div>
  return (
    <Panes narrow footer={footer}>
      <div className="flex items-center gap-2.5">
        <BackBtn to="/home" />
        <h1 className="min-w-0 truncate text-[22px] font-bold leading-7 tracking-[-0.01em]">{b?.title ?? 'Bag'}</h1>
        {b && <span className="ml-auto"><Status step={b.status === 'open' ? 2 : 0} word={b.status === 'open' ? 'Open' : 'Withdrawn'} /></span>}
      </div>
      {bag.isError && <div className="mt-3"><Problem error={bag.error} /></div>}
      {bag.isPending && <Loading />}
      {b && (
        <>
          {b.photo_url && <Thumb title={b.title} photo={b.photo_url} category="food_beverage" className="mt-3 aspect-[3/2] w-full rounded-[18px]" />}
          <Group className="mt-3">
            <Row label="Price" value={<Price bag={b} />} />
            <Row label="Collection" value={span(b.collect_from, b.collect_to)} />
            <Row label="Ordered" value={`${b.reserved} of ${b.quantity}`} />
            <Row label="Collected" value={b.collected} />
            <Row label="See it as customers do" to={`/bags/${b.id}`} />
          </Group>
          <Label count={b.orders.length}>Orders</Label>
          {b.orders.length === 0 && <Clear>None yet</Clear>}
          {b.orders.length > 0 && (
            <Group>
              {b.orders.map((order) => (
                <Row key={order.id} label={order.email} value={<>{WORD[order.status]}<span className="block text-[13px] font-normal text-mute">{hm(order.collected_at ?? order.paid_at ?? order.created_at)}</span></>} />
              ))}
            </Group>
          )}
          {b.status === 'open' && <div className="mt-5 grid pb-4"><button type="button" onClick={() => setClosing(true)} className="h-11 text-[15px] font-semibold text-[#B42318]">Withdraw bag</button></div>}
        </>
      )}
      {closing && <Confirm title="Withdraw this bag?" action="Withdraw" busy={close.isPending} onConfirm={() => close.mutate()} onClose={() => setClosing(false)} />}
    </Panes>
  )
}
