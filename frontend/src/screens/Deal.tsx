import { useState, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, Navigate, useNavigate, useParams } from 'react-router-dom'
import { ArrowUpRight, Ban, Bike, Check, Lock, Navigation, Package, QrCode, ScanLine, Truck, X } from 'lucide-react'
import { amount, api, ApiError, perUnit, shortName, type CourierBooking, type DealDetail, type DealEvent, type DealStatus, type Handover, type Move, type Place } from '../api'
import { approveDeal } from '../passkey'
import { useAuth } from '../auth'
import { directions } from '../directions'
import { cap, count, dayTime, euro, sum, when } from '../fmt'
import { LoopMap } from '../ui/Map'
import { PassCard } from '../ui/Pass'
import { Ring } from '../ui/Ring'
import { Loading } from '../ui/Bits'
import { Panes } from '../ui/Shell'
import { Avatar, BackBtn, Btn, Card, Chip, Confirm, Disclosure, Face, Problem, Segment, Steps, Thumb } from '../ui/kit'

export function useApprove(id: string) {
  const qc = useQueryClient()
  const nav = useNavigate()
  return useMutation({
    mutationFn: () => approveDeal(id),
    onError: (e) => { if (e instanceof ApiError && e.code === 'add_passkey') nav('/settings') },
    onSuccess: (result) => {
      if (!result) return
      if (result.checkout_url) window.location.assign(result.checkout_url)
      else {
        qc.setQueryData<DealDetail>(['deal', id], (old) => old && { ...old, ...result.deal })
        qc.invalidateQueries()
      }
    },
  })
}

// Source: https://tanstack.com/query/latest/docs/framework/react/guides/polling
export const useDeal = (id: string) => useQuery({ queryKey: ['deal', id], queryFn: () => api.deal(id), refetchInterval: 4000, enabled: !!id })
const useLoop = () => useQuery({ queryKey: ['loop'], queryFn: api.loop })

export function Thing({ deal }: { deal: DealDetail }) {
  return (
    <div className="mt-4 flex items-center gap-3">
      <Thumb title={deal.listing.title} photo={deal.listing.photo_url} category={deal.listing.category} className="h-[52px] w-[52px] rounded-xl" />
      <div className="min-w-0">
        <p className="m-0 truncate text-[16px] font-semibold leading-[21px] first-letter:uppercase">{amount(deal.quantity, deal.listing)}</p>
        <p className="m-0 text-[14px] leading-5 text-mute">{deal.listing.condition}</p>
      </div>
    </div>
  )
}

const COURIERS = [
  { name: 'Wheels We Deliver', note: 'Same day, motorbike or van', icon: Truck, url: 'https://wheelswedeliver.com/' },
  { name: 'An Post', note: 'Next day', icon: Package, url: 'https://www.anpost.com/Post-Parcels/Click-and-Post' },
  { name: 'DPD', note: 'Next day', icon: Package, url: 'https://www.dpd.ie/' },
]

export const minutes = (km: number) => Math.max(1, Math.round((km / 15) * 60))

export function jobFor(deal: DealDetail, me?: { name: string; address?: string | null; area: string; phone?: string | null } | null) {
  const weight = deal.weight_kg ? `, about ${deal.weight_kg} kg` : ''
  return [
    `Collect from: ${deal.other.name}, ${deal.other.address ?? deal.other.area}`,
    me && `Deliver to: ${me.name}, ${me.address ?? me.area}${me.phone ? `, ${me.phone}` : ''}`,
    `Item: ${amount(deal.quantity, deal.listing)}${weight}`,
    deal.pickup_at && `Ready: ${when(deal.pickup_at)}`,
  ].filter(Boolean).join('\n')
}

const OPEN: DealStatus[] = ['agreed', 'approved', 'paid']
const COURIER: Record<CourierBooking['status'], string> = { booked: 'Booked', collected: 'Collected', delivered: 'Delivered', cancelled: 'Cancelled' }
const priced = (cents: number, currency: string) => (currency === 'EUR' ? euro(cents) : new Intl.NumberFormat('en-IE', { style: 'currency', currency }).format(cents / 100))

function Gophr({ deal }: { deal: DealDetail }) {
  const qc = useQueryClient()
  const buyer = deal.role === 'buyer'
  const booking = useQuery({ queryKey: ['courier', deal.id], queryFn: () => api.courier(deal.id), refetchInterval: 15000 })
  const b = booking.data
  const open = OPEN.includes(deal.status)
  const quote = useQuery({ queryKey: ['courier', deal.id, 'quote'], queryFn: () => api.courierQuote(deal.id), enabled: buyer && open && b === null })
  const keep = (made: CourierBooking) => { qc.setQueryData(['courier', deal.id], made); qc.invalidateQueries({ queryKey: ['deal', deal.id] }) }
  const book = useMutation({ mutationFn: () => api.bookCourier(deal.id), onSuccess: keep })
  const move = useMutation({ mutationFn: () => api.moveCourier(deal.id), onSuccess: keep })
  const drop = useMutation({ mutationFn: () => api.cancelCourier(deal.id), onSuccess: () => { qc.setQueryData(['courier', deal.id], null); qc.invalidateQueries({ queryKey: ['deal', deal.id] }) } })
  if (!b && !(buyer && open)) return null
  const ready = deal.status === 'paid' || (deal.status === 'approved' && deal.price_cents === 0)
  const q = b ?? quote.data
  const sub = q ? [priced(q.price_cents, q.currency), q.delivery_eta && when(q.delivery_eta)].filter(Boolean).join(', ') : 'Same day, bike or van'
  const failed = book.error ?? move.error ?? drop.error ?? quote.error
  const cancellable = buyer && b?.status === 'booked'
  const stepping = buyer && !!b?.test && b.status !== 'delivered' && deal.status !== 'completed'
  return (
    <li className="border-t border-chip first:border-t-0">
      <div className="grid h-14 grid-cols-[36px_minmax(0,1fr)_auto] items-center gap-x-3">
        <i className="grid h-9 w-9 place-items-center rounded-full bg-chip text-soft"><Bike size={20} aria-hidden="true" /></i>
        <div className="min-w-0">
          <b className="block text-[15px] font-semibold leading-5">Gophr</b>
          <span className="block truncate text-[14px] font-medium leading-5 text-mute">{sub}</span>
        </div>
        {b ? <Chip green={b.status === 'delivered'}>{COURIER[b.status]}</Chip>
          : ready && <Btn small busy={book.isPending} disabled={!quote.data} onClick={() => book.mutate()}>Book</Btn>}
      </div>
      {b && (cancellable || b.tracker_url || stepping) && (
        <div className="flex justify-end gap-4 pb-2">
          {cancellable && <button type="button" aria-label="Cancel Gophr" disabled={drop.isPending} onClick={() => drop.mutate()} className="mr-auto text-[15px] font-semibold text-mute">Cancel</button>}
          {stepping && <button type="button" disabled={move.isPending} onClick={() => move.mutate()} className="text-[15px] font-semibold text-brand">Progress</button>}
          {b.tracker_url && <a href={b.tracker_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-[15px] font-semibold text-brand no-underline">Track<ArrowUpRight size={16} aria-hidden="true" /></a>}
        </div>
      )}
      {failed && <div className="pb-2"><Problem error={failed} /></div>}
    </li>
  )
}

function Couriers({ deal }: { deal: DealDetail }) {
  const { me } = useAuth()
  const [copied, setCopied] = useState('')
  const copy = (name: string) => {
    navigator.clipboard?.writeText(jobFor(deal, me)).then(() => setCopied(name), () => setCopied(''))
  }
  return (
    <>
      <ul className="m-0 mt-2 list-none p-0">
        <Gophr deal={deal} />
        {COURIERS.map((c) => (
          <li key={c.name} className="grid h-14 grid-cols-[36px_minmax(0,1fr)_auto] items-center gap-x-3 border-t border-chip first:border-t-0">
            <i className="grid h-9 w-9 place-items-center rounded-full bg-chip text-soft"><c.icon size={20} aria-hidden="true" /></i>
            <div className="min-w-0">
              <b className="block text-[15px] font-semibold leading-5">{c.name}</b>
              <span className="block text-[14px] font-medium leading-5 text-mute">{c.note}</span>
            </div>
            <a href={c.url} target="_blank" rel="noopener noreferrer" aria-label={`Book ${c.name}`} onClick={() => copy(c.name)}
              className="inline-flex items-center gap-1 text-[15px] font-semibold leading-5 text-brand no-underline">Book<ArrowUpRight size={16} aria-hidden="true" /></a>
          </li>
        ))}
      </ul>
      {copied && <p role="status" className="m-0 mt-1 text-[14px] font-medium leading-5 text-soft">The collection details are copied. Paste them into {copied}’s booking form.</p>}
    </>
  )
}

function Collection({ deal, place, home }: { deal: DealDetail; place?: Place; home?: Place }) {
  const qc = useQueryClient()
  const [way, setWay] = useState<Handover>(deal.handover ?? 'collect')
  const change = useMutation({
    mutationFn: (to: Handover) => api.handover(deal.id, to),
    onSuccess: (made) => { qc.setQueryData<DealDetail>(['deal', deal.id], (old) => old && { ...old, ...made }); qc.invalidateQueries({ queryKey: ['deal', deal.id] }) },
    onError: () => setWay(deal.handover ?? 'collect'),
  })
  const choose = (to: Handover) => { setWay(to); change.mutate(to) }
  const km = deal.other.distance_km
  const free = deal.role === 'buyer' && OPEN.includes(deal.status)
  return (
    <Card className="p-4">
      <span className="mb-1 block text-[14px] font-semibold leading-5 text-mute">Collection</span>
      <b className="block text-[16px] font-semibold leading-[21px]">{deal.pickup_at ? when(deal.pickup_at) : 'To agree'}</b>
      <span className="block text-[14px] font-medium leading-5 text-mute">{km} km, about {minutes(km)} {minutes(km) === 1 ? 'minute' : 'minutes'}</span>
      {free
        ? <div className="mt-4"><Segment label="Handover" options={[['collect', 'Collect'], ['delivery', 'Delivery']]} value={way} onChange={choose} /></div>
        : <span className="mt-1 block text-[14px] font-medium leading-5 text-mute">{way === 'delivery' ? 'Delivery' : 'Collect'}</span>}
      {change.isError && <div className="mt-3"><Problem error={change.error} /></div>}
      {way === 'collect' && deal.role === 'buyer' && place && <div className="mt-4 grid"><Btn kind="sec" small href={directions([place], home)}><Navigation size={16} aria-hidden="true" />Directions</Btn></div>}
      {way === 'delivery' && (deal.status === 'completed' ? <ul className="m-0 mt-2 list-none p-0"><Gophr deal={deal} /></ul> : <Couriers deal={deal} />)}
    </Card>
  )
}

function RulesChecked({ deal }: { deal: DealDetail }) {
  const rules = useQuery({ queryKey: ['rules'], queryFn: api.rules })
  const r = rules.data
  if (!r) return null
  const each = deal.quantity > 1 ? Math.round(deal.price_cents / deal.quantity) : deal.price_cents
  const paid = deal.price_cents ? euro(each) : 'Free'
  const distance: [string, string, string] = ['Your distance', `Up to ${r.max_distance_km} km`, `${deal.other.distance_km} km`]
  const limit: [string, string, string][] = deal.limit_cents == null ? [] : [['Your limit', deal.limit_cents ? `Up to ${euro(deal.limit_cents)} each` : 'Free', paid]]
  const floor: [string, string, string] = deal.floor_cents == null
    ? ['Your lowest price', `${r.floor_percent}% of the listed price`, paid]
    : ['Your lowest price', deal.floor_cents ? `${euro(deal.floor_cents)} each` : 'Free', paid]
  const budget: [string, string, string] = ['Your budget', r.monthly_budget_cents ? `${euro(r.monthly_budget_cents)} a month` : 'None set', sum(deal.price_cents)]
  const byHand = deal.mode === 'manual'
  const mine: [string, string, string][] = byHand
    ? [deal.role === 'buyer' ? ['You reserved it', 'Not your agent', paid] : ['Your price', 'The listed price', paid], distance]
    : deal.role === 'buyer' ? [...limit, budget, distance] : [floor, distance]
  const tick = <i className="grid h-6 w-6 flex-none place-items-center rounded-full bg-tint text-brand"><Check size={14} strokeWidth={3} aria-hidden="true" /></i>
  const cross = <i className="grid h-6 w-6 flex-none place-items-center rounded-full bg-chip text-[#B42318]"><X size={14} strokeWidth={3} aria-label="Not met" /></i>
  const met = (name: string) => deal.checks?.find((c) => c.name === name)?.passed !== false
  const row = 'grid h-11 grid-cols-[24px_minmax(0,1fr)_auto] items-center gap-x-3 border-t border-chip px-4 text-[15px] leading-5 md:grid-cols-[24px_148px_minmax(0,1fr)_auto]'
  return (
    <Disclosure title="Rules" summary={`${mine.filter(([name]) => met(name)).length} of yours passed`}>
      {mine.map(([name, limit, value]) => (
        <Link key={name} to="/settings#rules" className={`${row} text-ink no-underline`}>
          {met(name) ? tick : cross}<b className="whitespace-nowrap font-semibold">{name}</b>
          <span className="hidden truncate text-[14px] font-medium text-mute md:block">{limit}</span>
          <em className="whitespace-nowrap text-right font-semibold not-italic">{value}</em>
        </Link>
      ))}
      <div className={row}>{tick}<b className="truncate font-semibold md:col-span-2">{shortName(deal.other.name)}’s rules</b><em className="text-right font-semibold not-italic">Passed</em></div>
      {deal.role === 'buyer' && deal.price_cents > 0 && (
        <div className="flex h-11 items-center gap-3 border-t border-chip px-4 text-[15px] leading-5">
          <i className="grid h-6 w-6 flex-none place-items-center rounded-full bg-chip text-soft"><Lock size={14} strokeWidth={2.4} aria-hidden="true" /></i>
          <b className="font-semibold">Payment needs authentication</b>
        </div>
      )}
    </Disclosure>
  )
}

const tone = (result: string) => (/blocked/i.test(result) ? 'text-amber-deep' : 'text-brand')

const Moves = ({ moves }: { moves: Move[] }) => (
  <ul className="m-0 list-none rounded-xl bg-canvas px-3 py-1 text-[14px] leading-5">
    {moves.map((m, i) => (
      <li key={i} className="py-1">
        <div className="flex items-baseline gap-3">
          <span className="min-w-0 flex-1 truncate font-medium">{m.who}</span>
          <b className="whitespace-nowrap font-semibold">{[m.action, m.amount].filter(Boolean).join(' ')}</b>
        </div>
        {m.result && <p className={`m-0 font-medium ${tone(m.result)}`}>{m.result}</p>}
      </li>
    ))}
  </ul>
)

const offersLabel = (o: { count: number; blocked: number }) => o.count === 0 ? 'Fixed price' : `${o.count} ${o.count === 1 ? 'offer' : 'offers'}${o.blocked ? `, ${o.blocked} blocked` : ''}`

export function DealScreen() {
  const { id = '' } = useParams()
  const nav = useNavigate()
  const qc = useQueryClient()
  const detail = useDeal(id)
  const loop = useLoop()
  const approve = useApprove(id)
  const cancel = useMutation({ mutationFn: () => api.cancel(id), onSuccess: () => { qc.invalidateQueries(); nav('/home') } })
  const [asking, setAsking] = useState(false)
  const deal = detail.data
  const map = <LoopMap loop={loop.data} focus={deal?.other.id} />
  if (!deal) return <Panes map={map}>{detail.isError ? <><BackBtn to="/home" /><div className="mt-3"><Problem error={detail.error} /></div></> : <Loading />}</Panes>

  const deciding = deal.next === 'approve' || deal.next === 'pay'
  const done = deal.status === 'completed'
  const each = deal.quantity > 1 && deal.price_cents > 0 ? `${euro(Math.round(deal.price_cents / deal.quantity))} ${perUnit(deal.listing.unit)}` : ''
  const closed = deal.status === 'cancelled' || deal.status === 'expired'
  const agreed = deal.steps?.find((s) => s.key === 'agreed')
  const footer = deciding ? <div className="grid"><Btn busy={approve.isPending} onClick={() => approve.mutate()}>{deal.next === 'pay' ? 'Pay' : 'Approve'}</Btn></div>
    : deal.next === 'show_pass' ? <div className="grid"><Btn to={`/deals/${id}/pass`}><QrCode size={18} aria-hidden="true" />Pass</Btn></div>
      : deal.next === 'scan' ? <div className="grid"><Btn to={`/scan/${id}`}><ScanLine size={18} aria-hidden="true" />Scan</Btn></div>
        : undefined
  return (
    <Panes map={map} footer={footer}>
      <BackBtn to="/home" />
      <div className="mt-4 flex gap-4">
        <Thumb title={deal.listing.title} photo={deal.listing.photo_url} category={deal.listing.category} className="h-[104px] w-[104px] rounded-box" />
        <div className="min-w-0">
          <h1 className="text-[17px] font-semibold leading-[22px] first-letter:uppercase">{amount(deal.quantity, deal.listing)}</h1>
          <div className="mt-0.5 flex items-baseline gap-2">
            <strong className="text-[22px] font-bold leading-7 tracking-[-0.01em]">{euro(deal.price_cents)}</strong>
            {each && <span className="text-[15px] font-medium leading-5 text-mute">{each}</span>}
            {deal.status === 'paid' && <Chip green>Held</Chip>}
            {done && deal.price_cents > 0 && <Chip green>Paid</Chip>}
            {closed && <Chip>{deal.status === 'expired' ? 'Expired' : 'Cancelled'}</Chip>}
          </div>
          <Link to={`/businesses/${deal.other.id}`} className="mt-3 flex items-center gap-2.5 text-ink no-underline">
            <Face name={deal.other.name} url={deal.other.face_url} size={36} />
            <div className="min-w-0">
              <b className="block truncate text-[15px] font-semibold leading-5">{deal.other.name}</b>
              <span className="block text-[14px] font-medium leading-5 text-mute">{deal.other.area}, {deal.other.distance_km} km</span>
            </div>
          </Link>
        </div>
      </div>
      {(approve.isError || cancel.isError) && <div className="mt-3"><Problem error={approve.error ?? cancel.error} /></div>}
      <div className="mt-6 flex flex-col gap-3 pb-2">
        {deal.steps && (
          <Card className="px-4 py-3">
            <Steps steps={deal.steps} needsYou={deal.needs_you} opens
              agreed={deal.offers && agreed ? { label: offersLabel(deal.offers), body: deal.offers.moves?.length ? <Moves moves={deal.offers.moves} /> : null } : undefined} />
          </Card>
        )}
        <RulesChecked deal={deal} />
        {!closed && (!done || deal.handover === 'delivery') && <Collection deal={deal} place={loop.data?.links.find((l) => l.id === deal.other.id)} home={loop.data?.me} />}
        <div className="mx-auto flex items-center gap-1">
          <Link to={`/deals/${id}/history`} className="grid h-11 place-items-center px-4 text-[15px] font-semibold text-mute no-underline">History</Link>
          {deal.next !== 'none' && (
            <button type="button" onClick={() => setAsking(true)} className="h-11 px-4 text-[15px] font-semibold text-mute">{deciding ? 'Decline' : 'Cancel'}</button>
          )}
        </div>
      </div>
      {asking && (
        <Confirm title={deciding ? 'Decline this deal?' : 'Cancel this deal?'} action={deciding ? 'Decline' : 'Cancel the deal'} busy={cancel.isPending}
          onConfirm={() => cancel.mutate()} onClose={() => setAsking(false)} />
      )}
    </Panes>
  )
}

interface Line { icon: ReactNode; title: string; sub?: string; blocked?: boolean }
const tidy = (text: string) => text.replace(/\.$/, '')

function lineOf(e: DealEvent, deal: DealDetail, me: string): Line {
  const mine = e.actor === deal.role || e.actor === `${deal.role}_agent`
  const who = mine ? 'Your agent' : 'Their agent'
  const face = <Avatar name={mine ? me : deal.other.name} mine={mine} size={30} />
  const ring = (step: number) => <Ring step={step} size={30} />
  const move = e.data as { price_cents?: number; quantity?: number; pickup_at?: string | null }
  const each = move.price_cents && move.quantity ? `${euro(Math.round(move.price_cents / move.quantity))} each` : 'free'
  const some = count(move.quantity ?? 0, deal.listing.unit)
  switch (e.kind) {
    case 'spotted': return { icon: ring(1), title: 'Spotted', sub: cap(tidy(e.text.replace(/^Spotted /, ''))) }
    case 'drafted': return { icon: ring(1), title: 'Listed', sub: cap(tidy(e.text.replace(/^Drafted /, ''))) }
    case 'matched': return { icon: ring(2), title: 'Matched', sub: `${deal.other.name}, ${deal.other.distance_km} km` }
    case 'offer': return {
      icon: face, title: move.price_cents ? `${who} offered ${each}` : `${who} asked for ${some}, free`,
      sub: move.pickup_at ? `Collection ${dayTime(move.pickup_at)}` : undefined,
    }
    case 'counter': return { icon: face, title: `${who} countered ${each}` }
    case 'accepted': return { icon: face, title: `${who} accepted`, sub: move.quantity ? `${euro(move.price_cents ?? 0)} for ${some}` : undefined }
    case 'blocked': {
      const tried = e.data as { side?: string; move?: { action?: string; price_cents?: number; quantity?: number } }
      const did = { offer: 'offered', counter: 'countered', accept: 'accepted' }[tried.move?.action ?? '']
      const at = tried.move?.price_cents && tried.move.quantity ? `${euro(Math.round(tried.move.price_cents / tried.move.quantity))} each` : 'free'
      return {
        icon: <span className="grid h-[30px] w-[30px] place-items-center rounded-full bg-[#F2C063] text-[#5A3A06]"><Ban size={16} strokeWidth={2.6} aria-hidden="true" /></span>,
        title: did ? `${tried.side === deal.role ? 'Your agent' : 'Their agent'} ${did} ${at}` : 'Blocked by the rule check',
        sub: did ? tidy(e.text) : tidy(e.text.replace(/^Blocked: /, '')), blocked: true,
      }
    }
    case 'reserved': return { icon: ring(3), title: 'Reserved', sub: cap(tidy(e.text.replace(/^Reserved /, ''))) }
    case 'approved': return { icon: ring(3), title: 'Approved', sub: tidy(e.text.replace(/^Approved by /, 'By ').replace(`the rule ${me} set`, 'your rule').replace(`By ${me}`, 'By you')) }
    case 'paid': return { icon: ring(4), title: 'Held', sub: tidy(e.text) }
    case 'handed_over': return { icon: ring(5), title: 'Done', sub: tidy(e.text) }
    default: return { icon: ring(0), title: cap(e.kind.replace(/_/g, ' ')), sub: tidy(e.text) }
  }
}

export function HistoryScreen() {
  const { id = '' } = useParams()
  const { me } = useAuth()
  const detail = useDeal(id)
  const loop = useLoop()
  const deal = detail.data
  return (
    <Panes map={<LoopMap loop={loop.data} focus={deal?.other.id} />}>
      <div className="flex items-center gap-2.5">
        <BackBtn to={`/deals/${id}`} />
        <h1 className="text-[22px] font-bold leading-7 tracking-[-0.01em]">History</h1>
      </div>
      {detail.isError && <div className="mt-3"><Problem error={detail.error} /></div>}
      <ol className="-mx-2.5 mb-0 mt-3 list-none p-0">
        {deal?.events.map((e) => {
          const line = lineOf(e, deal, me?.name ?? '')
          return (
            <li key={e.id} className={`grid grid-cols-[30px_minmax(0,1fr)_auto] items-start gap-2.5 rounded-xl px-2.5 py-2 ${line.blocked ? 'bg-[#FBEFD9]' : ''}`}>
              {line.icon}
              <span className="min-w-0">
                <span className={`block text-[15px] font-semibold leading-5 ${line.blocked ? 'text-[#7A4D08]' : ''}`}>{line.title}</span>
                {line.sub && <span className={`block text-[14px] leading-5 ${line.blocked ? 'text-[#8A5A12]' : 'text-mute'}`}>{line.sub}</span>}
              </span>
              <time dateTime={e.at} className="whitespace-nowrap pt-0.5 text-[13px] text-mute">{dayTime(e.at)}</time>
            </li>
          )
        })}
      </ol>
    </Panes>
  )
}

export function PassScreen() {
  const { id = '' } = useParams()
  const detail = useDeal(id)
  const loop = useLoop()
  const deal = detail.data
  const pass = useQuery({ queryKey: ['pass', id], queryFn: () => api.pass(id), enabled: deal?.next === 'show_pass' })
  const p = pass.data
  if (deal && deal.next !== 'show_pass') return <Navigate to={`/deals/${id}`} replace />
  return (
    <Panes map={<LoopMap loop={loop.data} focus={deal?.other.id} />}>
      <BackBtn to={`/deals/${id}`} />
      {(detail.isError || pass.isError) && <div className="mt-3"><Problem error={detail.error ?? pass.error} /></div>}
      {deal && p && (
        <div className="mt-3.5">
          <PassCard item={p.item} from={p.from} to={p.to} number={p.number} url={p.scan_url} code={p.code}
            when={deal.pickup_at ? when(deal.pickup_at) : 'To agree'} price={euro(deal.price_cents)}
            note={deal.price_cents > 0 ? 'Payment is taken when this is scanned' : undefined} />
        </div>
      )}
    </Panes>
  )
}
