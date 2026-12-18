import { useEffect, useRef, useState, type ReactNode, type RefObject } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { Bell, Check, ChevronRight, Landmark, X } from 'lucide-react'
import { amount, api, originLine, shortName, unitPrice, type Bag, type BagOffer, type Business, type CollectionDay, type DealCard, type Listing, type RequestDraft, type Signal, type Start, type Stop } from '../api'
import { useAuth } from '../auth'
import { ago, day, euro, hm, until, weekday, when } from '../fmt'
import { shrink } from '../photo'
import { Logo } from '../ui/Logo'
import { LoopMap } from '../ui/Map'
import { Ring } from '../ui/Ring'
import { Loading } from '../ui/Bits'
import { Panes } from '../ui/Shell'
import { AgentBar, Btn, Card, type BarHandle, Chevron, Clear, ItemRow, Label, Named, Problem, Reason, RowInput, RowSelect, Steps, Thumb } from '../ui/kit'
import { usePush } from '../notify'
import { useApprove } from './Deal'
import { CONDITIONS, cents, changesOf, fieldsOf, type Fields } from './New'

export function greeting(me: Pick<Business, 'name' | 'kind' | 'person_name'>, hour = new Date().getHours()) {
  const part = hour < 12 ? 'Morning' : hour < 18 ? 'Afternoon' : 'Evening'
  const named = me.kind === 'individual' ? me.name.split(' ')[0] : /['’]s /.test(me.name) ? shortName(me.name) : ''
  const first = me.person_name?.trim() || named
  return first ? `${part}, ${first}.` : `${part}.`
}

const Lines = ({ title, lines, from }: { title: string; lines: ReactNode[]; from: string }) => (
  <div className="min-w-0 flex-1">
    <p className="m-0 text-[17px] font-semibold leading-[22px] first-letter:uppercase">{title}</p>
    {lines.filter(Boolean).map((line, i) => <p key={i} className="m-0 mt-0.5 text-[15px] font-medium leading-5 text-soft">{line}</p>)}
    {from && <p className="m-0 mt-1 text-[13px] font-medium leading-[18px] text-mute">{from}</p>}
  </div>
)

const Foot = ({ children }: { children: React.ReactNode }) => <div className="mt-3 flex justify-end gap-2">{children}</div>

function NeedCard({ deal }: { deal: DealCard }) {
  const approve = useApprove(deal.id)
  const [open, setOpen] = useState(false)
  const terms = [deal.price_cents ? euro(deal.price_cents) : 'Free', deal.pickup_at && when(deal.pickup_at)].filter(Boolean).join(', ')
  const from = deal.role === 'buyer' ? (deal.mode === 'manual' ? 'Reserved by you' : 'From your request') : originLine(deal.listing.origin)
  const steps = deal.steps ?? []
  const step = Math.max(0, steps.filter((s) => s.state === 'done').length)
  return (
    <Card className="gl-rise p-4">
      <div className="flex items-start gap-3">
        <Thumb title={deal.listing.title} photo={deal.listing.photo_url} category={deal.listing.category} className="h-14 w-14 rounded-xl" />
        <Lines title={amount(deal.quantity, deal.listing)} lines={[<Named text={`${deal.other.name}, ${deal.other.area}`} who={deal.other} />, terms]} from={from} />
        {steps.length > 0 && (
          <button type="button" aria-expanded={open} aria-label="Steps" onClick={() => setOpen(!open)} className="-mt-px flex items-center gap-2 text-mute">
            <Ring step={step} size={24} /><Chevron open={open} />
          </button>
        )}
      </div>
      {open && <div className="mt-4 border-t border-line pt-3"><Steps steps={steps} needsYou={deal.needs_you} /></div>}
      {approve.isError && <div className="mt-3"><Problem error={approve.error} /></div>}
      <Foot>
        <Btn kind="sec" small to={`/deals/${deal.id}`}>Details</Btn>
        <Btn small busy={approve.isPending} onClick={() => approve.mutate()}>{deal.next === 'pay' ? 'Pay' : 'Approve'}</Btn>
      </Foot>
    </Card>
  )
}

function RequestCard({ draft, error, busy, onChange, onCancel, onSave }: {
  draft: RequestDraft; error: unknown; busy: boolean; onChange: (d: RequestDraft) => void; onCancel: () => void; onSave: () => void
}) {
  const [limit, setLimit] = useState(draft.limit_cents ? `Up to ${euro(draft.limit_cents)}` : '')
  return (
    <Card className="gl-rise p-4">
      <div className="mb-1.5 flex items-baseline justify-between">
        <b className="text-[16px] font-semibold leading-[21px]">Request</b>
        <small className="text-[13px] font-medium leading-[18px] text-mute">From your words</small>
      </div>
      <div className="-mx-4">
        <RowInput label="Item" value={draft.item} onChange={(e) => onChange({ ...draft, item: e.target.value })} />
        <RowInput label="Quantity" inputMode="numeric" placeholder="Any" value={draft.quantity ?? ''}
          onChange={(e) => onChange({ ...draft, quantity: parseInt(e.target.value, 10) || null })} />
        <RowInput label={draft.suggested ? 'Limit, suggested' : 'Limit'} inputMode="decimal" placeholder="Free only" value={limit}
          onChange={(e) => { setLimit(e.target.value); onChange({ ...draft, limit_cents: cents(e.target.value), suggested: false }) }}
          suffix={draft.limit_cents ? 'each' : undefined} />
      </div>
      {!!error && <div className="mt-2.5"><Problem error={error} /></div>}
      <Foot>
        <Btn kind="sec" small onClick={onCancel}>Cancel</Btn>
        <Btn small busy={busy} disabled={draft.item.trim().length < 3} onClick={onSave}>Save</Btn>
      </Foot>
    </Card>
  )
}

export interface Draft { listing: Listing; from: string }

function DraftCard({ draft, onDone, onListed }: { draft: Draft; onDone: () => void; onListed: (id: string) => void }) {
  const qc = useQueryClient()
  const l = draft.listing
  const [f, setF] = useState<Fields>(() => fieldsOf(l))
  const set = (key: keyof Fields, value: string) => setF({ ...f, [key]: value })
  const list = useMutation({
    mutationFn: async () => {
      const changes = changesOf(f)
      const same = (Object.keys(changes) as (keyof typeof changes)[]).every((key) => changes[key] === l[key])
      if (!same) await api.editListing(l.id, changes)
      return api.publish(l.id)
    },
    onSuccess: ({ listing }) => { qc.invalidateQueries(); onDone(); onListed(listing.id) },
  })
  const drop = () => { api.withdraw(l.id).catch(() => undefined); onDone() }
  const priced = changesOf(f).price_cents > 0
  const [why, setWhy] = useState<'condition' | 'price' | null>(null)
  const flip = (key: 'condition' | 'price') => setWhy(why === key ? null : key)
  const by = l.ai_model && l.ai_model !== 'simulated' ? ` Read by ${l.ai_model}.` : ''
  return (
    <Card className="gl-rise p-4">
      <div className="flex items-start gap-3">
        <Thumb title={f.title} photo={l.photo_url} category={l.category} className="h-14 w-14 rounded-xl" />
        <Lines title={f.title} lines={[]} from={draft.from} />
      </div>
      <div className="-mx-4 mt-2">
        <RowInput label="Item" value={f.title} onChange={(e) => set('title', e.target.value)} />
        <RowInput label="Brand" placeholder="None" value={f.brand} onChange={(e) => set('brand', e.target.value)} />
        <RowInput label="Quantity" inputMode="numeric" value={f.quantity} onChange={(e) => set('quantity', e.target.value)} suffix={f.unit === 'pieces' ? undefined : f.unit} />
        <RowSelect label="Condition" value={f.condition} options={CONDITIONS.includes(f.condition) ? CONDITIONS : [f.condition, ...CONDITIONS]} onChange={(value) => set('condition', value)}
          why={l.condition_reason} open={why === 'condition'} onWhy={() => flip('condition')} />
        {why === 'condition' && l.condition_reason && <Reason text={`${l.condition_reason}${by}`} />}
        <RowInput label="Price" inputMode="decimal" value={f.price} onChange={(e) => set('price', e.target.value)} suffix={!priced ? undefined : f.unit === 'lot' ? 'the lot' : 'each'}
          why={l.price_reason} open={why === 'price'} onWhy={() => flip('price')} />
        {why === 'price' && l.price_reason && <Reason text={`${l.price_reason}${by}`} />}
      </div>
      {list.isError && <div className="mt-2.5"><Problem error={list.error} /></div>}
      <Foot>
        <Btn kind="sec" small onClick={drop}>Not now</Btn>
        <Btn small busy={list.isPending} disabled={!f.title.trim()} onClick={() => list.mutate()}>Approve</Btn>
      </Foot>
    </Card>
  )
}

const REASON: Record<string, string> = { bin_full: 'Full', left_at_close: 'Left at closing', not_selling: 'Not selling' }
const signalFrom = (s: Signal) => originLine({ kind: s.source === 'square' ? 'till' : 'bin', name: s.origin_name ?? '' })

function SignalCard({ signal, busy, onList }: { signal: Signal; busy: boolean; onList: () => void }) {
  return (
    <Card className="gl-rise p-4">
      <div className="flex items-start gap-3">
        <Thumb title={signal.item} category="food_beverage" className="h-14 w-14 rounded-xl" />
        <Lines title={`${signal.quantity}${signal.unit === 'pieces' ? '' : ` ${signal.unit}`} ${signal.item.toLowerCase()}`} lines={[REASON[signal.reason] ?? '']} from={signalFrom(signal)} />
      </div>
      <Foot><Btn small busy={busy} onClick={onList}>List</Btn></Foot>
    </Card>
  )
}

function TillCard({ signal, offer }: { signal: Signal; offer: BagOffer }) {
  const qc = useQueryClient()
  const open = useMutation({ mutationFn: () => api.bagSignal(signal.id), onSuccess: () => qc.invalidateQueries() })
  return (
    <Card className="gl-rise p-4">
      <div className="flex items-start gap-3">
        <Thumb title={signal.item} photo={offer.photo_url} category="food_beverage" className="h-14 w-14 rounded-xl" />
        <Lines title={`${signal.quantity} ${signal.item.toLowerCase()}`}
          lines={[`For the public, in ${offer.quantity} bags`, `${euro(offer.price_cents)} a bag, ${until(offer.collect_from, offer.collect_to).replace(/^Today/, 'today')}`]}
          from={signalFrom(signal)} />
        <span className="-mt-px text-mute"><Ring step={0} size={24} /></span>
      </div>
      {open.isError && <div className="mt-3"><Problem error={open.error} /></div>}
      <Foot><Btn small busy={open.isPending} onClick={() => open.mutate()}>Approve</Btn></Foot>
    </Card>
  )
}

const whoOf = (stop: Stop) => (stop.other_id ? { id: stop.other_id, name: stop.name } : null)

function Collections({ days }: { days: CollectionDay[] }) {
  return (
    <>
      {days.map((group) => {
        const first = group.collect[0]
        return (
          <div key={group.day}>
            {group.collect.length > 1 && (
              <ItemRow step={4} title={`${weekday(first.pickup_at, true)} round`} sub={`${group.collect.length} stops, ${group.kg} kg`}
                word={day(first.pickup_at)} time={hm(first.pickup_at)} to={`/round/${group.day}`} />
            )}
            {group.collect.length === 1 && (
              <ItemRow step={4} title={first.title} sub={`From ${first.name}`} word={day(first.pickup_at)} time={hm(first.pickup_at)} to={`/deals/${first.deal_id}`} who={whoOf(first)} />
            )}
            {group.hand_over.map((stop) => (
              <ItemRow key={stop.deal_id} step={4} title={stop.title} sub={`To ${stop.name}`} word={day(stop.pickup_at)} time={hm(stop.pickup_at)} to={`/deals/${stop.deal_id}`} who={whoOf(stop)} />
            ))}
          </div>
        )
      })}
    </>
  )
}

const HIDDEN = (id: string) => `gl_start_${id}`
const wasHidden = (id: string) => { try { return localStorage.getItem(HIDDEN(id)) === 'hidden' } catch { return false } }
const hide = (id: string) => { try { localStorage.setItem(HIDDEN(id), 'hidden') } catch { return } }
const LATER = (id: string, what: string) => `gl_later_${id}_${what}`
const wasLater = (id: string, what: string) => { try { return localStorage.getItem(LATER(id, what)) === 'later' } catch { return false } }
const putOff = (id: string, what: string) => { try { localStorage.setItem(LATER(id, what), 'later') } catch { return } }

function Ask({ icon, title, sub, action, busy, onAct, onLater }: {
  icon: ReactNode; title: string; sub: string; action?: string; busy?: boolean; onAct?: () => void; onLater: () => void
}) {
  return (
    <Card className="gl-rise mt-3 flex items-center gap-3 py-3 pl-4 pr-2">
      <span className="grid h-9 w-9 flex-none place-items-center rounded-full bg-chip text-brand">{icon}</span>
      <span className="min-w-0 flex-1">
        <span className="block text-[15px] font-semibold leading-5">{title}</span>
        <span className="block text-[13px] font-medium leading-[18px] text-mute">{sub}</span>
      </span>
      {action && <Btn small busy={busy} onClick={onAct}>{action}</Btn>}
      <button type="button" aria-label="Not now" onClick={onLater} className="grid h-9 w-9 flex-none place-items-center rounded-full text-mute">
        <X size={16} aria-hidden="true" />
      </button>
    </Card>
  )
}

interface Task { done: boolean; title: string; sub: string; act?: () => void }

function GetStarted({ start, bar, onHide }: { start: Start; bar: RefObject<BarHandle | null>; onHide: () => void }) {
  const tasks: Task[] = [
    { done: start.listed, title: 'List something you don’t need', sub: 'Take a photo of it', act: () => bar.current?.photo() },
    { done: start.asked, title: 'Ask for something you need', sub: 'Say what it is and what you’d pay', act: () => bar.current?.write('Find us ') },
  ]
  const done = tasks.filter((t) => t.done).length
  const row = 'flex min-h-[56px] w-full items-center gap-3 border-t border-rule px-4 py-2.5 text-left text-ink no-underline'
  return (
    <Card className="gl-rise mt-5 overflow-hidden">
      <div className="flex items-baseline gap-2 px-4 pb-2.5 pt-3.5">
        <b className="text-[17px] font-semibold leading-[22px]">Get started</b>
        <span className="text-[14px] font-medium text-mute">{done} of {tasks.length}</span>
        <button type="button" onClick={onHide} className="ml-auto text-[15px] font-semibold text-brand">Hide</button>
      </div>
      {tasks.map((t) => {
        const body = (
          <>
            <span className={`grid h-6 w-6 flex-none place-items-center rounded-full ${t.done ? 'bg-brand text-white' : 'border-2 border-[#C9C3B8]'}`}>
              {t.done && <Check size={14} strokeWidth={3} aria-hidden="true" />}
            </span>
            <span className="min-w-0 flex-1">
              <span className={`block text-[15px] font-semibold leading-5 ${t.done ? 'text-mute' : ''}`}>{t.title}</span>
              {!t.done && <span className="block text-[13px] font-medium leading-[18px] text-mute">{t.sub}</span>}
            </span>
            {!t.done && <ChevronRight size={16} className="flex-none text-[#9AA39D]" aria-hidden="true" />}
          </>
        )
        if (t.done) return <div key={t.title} className={row}>{body}<span className="sr-only">Done</span></div>
        return <button key={t.title} type="button" onClick={t.act} className={row}>{body}</button>
      })}
    </Card>
  )
}


const bagCount = (bag: Bag) =>
  bag.reserved > 0 && bag.collected === bag.reserved ? `${bag.collected} of ${bag.quantity} collected` : `${bag.reserved} of ${bag.quantity} ordered`

export function HomeScreen() {
  const { me } = useAuth()
  const qc = useQueryClient()
  // Source: https://tanstack.com/query/latest/docs/framework/react/guides/polling
  const today = useQuery({ queryKey: ['today'], queryFn: api.today, refetchInterval: 4000 })
  const loop = useQuery({ queryKey: ['loop'], queryFn: api.loop, refetchInterval: 4000 })
  const bags = useQuery({ queryKey: ['bags'], queryFn: api.bags, refetchInterval: 4000 })
  const [request, setRequest] = useState<RequestDraft | null>(null)
  const [drafts, setDrafts] = useState<Draft[]>([])
  const [note, setNote] = useState<{ text: string; to?: string } | null>(null)
  const bar = useRef<BarHandle>(null)
  const [reply, setReply] = useState('')
  const [hidden, setHidden] = useState(() => !!me && wasHidden(me.id))
  const [later, setLater] = useState<string[]>(() => (me ? ['notify', 'payouts'].filter((what) => wasLater(me.id, what)) : []))
  const push = usePush()
  const nav = useNavigate()
  const payouts = useMutation({
    mutationFn: api.startPayouts,
    onSuccess: ({ url }) => { qc.invalidateQueries({ queryKey: ['me'] }); if (url.startsWith('/') && !url.startsWith('/api')) nav(url); else window.location.assign(url) },
  })
  const add = (listings: Listing[], from: string) => setDrafts((old) => [...listings.map((listing) => ({ listing, from })), ...old])
  const save = useMutation({
    mutationFn: (d: RequestDraft) => api.addWant({ text: d.item.trim(), category: d.category, quantity: d.quantity, max_price_cents: d.limit_cents }),
    onSuccess: (made) => {
      setRequest(null)
      setNote(made.deal_id ? { text: 'Saved. A match was found already.', to: `/deals/${made.deal_id}` } : { text: 'Saved. It’s under Your requests.' })
      qc.invalidateQueries()
    },
  })
  const say = useMutation({
    mutationFn: (words: string) => api.say(words),
    onMutate: () => setReply(''),
    onSuccess: (said) => {
      if (said.kind === 'reply') setReply(said.text)
      else if (said.kind === 'request') { save.reset(); setRequest(said.draft) }
      else add(said.drafts, 'From your words')
    },
  })
  const photo = useMutation({
    mutationFn: async (picked: File) => api.draft(await shrink(picked)),
    onSuccess: ({ drafts: made }) => add(made, 'From your photo'),
  })
  const list = useMutation({ mutationFn: (s: Signal) => api.listSignal(s.id), onSuccess: ({ drafts: made }, s) => add(made, signalFrom(s)) })
  useEffect(() => {
    if (!note) return
    const timer = setTimeout(() => setNote(null), 6000)
    return () => clearTimeout(timer)
  }, [note])

  const t = today.data
  const current = bags.data?.filter((bag) => new Date(bag.collect_to) > new Date()) ?? []
  const needs = (t?.needs_you.length ?? 0) + (t?.suggestions.length ?? 0) + drafts.length + (request ? 1 : 0)
  const booked = (t?.collections.length ?? 0) + (t?.orders?.length ?? 0) + (me?.sells_food ? 0 : current.length)
  const moving = t?.in_progress ?? []
  const listings = t?.listings ?? []
  const requests = t?.requests ?? []
  const start = t?.start
  const starting = !!start && start.show && !hidden && !(start.listed && start.asked)
  const started = !!start && (start.listed || start.asked)
  const askNotify = !!me && started && (push.state === 'off' || push.state === 'home') && !later.includes('notify')
  const priced = listings.some((l) => !!l.price_cents)
  const askPayouts = !!me && me.kind !== 'individual' && !me.payouts_ready && priced && !later.includes('payouts')
  const putOffAsk = (what: string) => { if (me) putOff(me.id, what); setLater([...later, what]) }
  const failed = say.error ?? photo.error ?? list.error
  const footer = (
    <>
      {note && (
        <p role="status" className="gl-rise m-0 mb-2.5 text-center text-[14px] font-medium text-soft">
          {note.text}{note.to && <> <Link to={note.to} className="font-semibold text-brand no-underline">View</Link></>}
        </p>
      )}
      {reply && (
        <div role="status" className="gl-rise mb-2.5 flex items-start gap-2.5 rounded-[18px] bg-white px-4 py-3 shadow-card">
          <span className="mt-px flex"><Logo size={18} /></span>
          <p className="m-0 min-w-0 flex-1 text-[15px] font-medium leading-5">{reply}</p>
          <button type="button" aria-label="Close" onClick={() => setReply('')} className="-mr-1 grid h-6 w-6 flex-none place-items-center rounded-full text-mute">
            <X size={16} aria-hidden="true" />
          </button>
        </div>
      )}
      {failed && <div className="mb-2.5"><Problem error={failed} /></div>}
      <AgentBar ref={bar} busy={say.isPending || photo.isPending} reading={photo.isPending ? 'Reading your photo' : 'Reading what you wrote'}
        onSay={(words) => say.mutate(words)} onPhoto={(picked) => photo.mutate(picked)} />
    </>
  )
  return (
    <Panes map={<LoopMap loop={loop.data} />} footer={footer}>
      <h1 className="gl-greet pt-2">{me ? greeting(me) : ''}</h1>
      {today.isError && <div className="mt-4"><Problem error={today.error} /></div>}
      {today.isPending && <Loading />}
      {t && (
        <>
          {starting && me && (
            <GetStarted start={start} bar={bar} onHide={() => { hide(me.id); setHidden(true) }} />
          )}
          {askNotify && (
            <Ask icon={<Bell size={18} aria-hidden="true" />} title="Get told when something needs you"
              sub={push.state === 'home' ? 'In Safari, tap Share, then Add to Home Screen' : 'A match, a payment or a collection'}
              action={push.state === 'off' ? 'Turn on' : undefined} busy={push.busy} onAct={push.turnOn} onLater={() => putOffAsk('notify')} />
          )}
          {askPayouts && (
            <Ask icon={<Landmark size={18} aria-hidden="true" />} title="Set up payouts" sub="So buyers of your listings can pay you"
              action="Set up" busy={payouts.isPending} onAct={() => payouts.mutate()} onLater={() => putOffAsk('payouts')} />
          )}
          {payouts.isError && <div className="mt-3"><Problem error={payouts.error} /></div>}
          <Label count={needs} amber>Needs you</Label>
          <div className="flex flex-col gap-2">
            {request && (
              <RequestCard draft={request} error={save.error} busy={save.isPending} onChange={setRequest}
                onCancel={() => { setRequest(null); save.reset() }} onSave={() => save.mutate(request)} />
            )}
            {drafts.map((d) => (
              <DraftCard key={d.listing.id} draft={d} onDone={() => setDrafts((old) => old.filter((o) => o !== d))}
                onListed={(id) => setNote({ text: 'Listed. It’s under Your listings.', to: `/listings/${id}` })} />
            ))}
            {t.needs_you.map((deal) => <NeedCard key={deal.id} deal={deal} />)}
            {t.suggestions.map((s) => (s.bag
              ? <TillCard key={s.id} signal={s} offer={s.bag} />
              : <SignalCard key={s.id} signal={s} busy={list.isPending} onList={() => list.mutate(s)} />))}
            {needs === 0 && <Clear>All clear</Clear>}
          </div>
          {moving.length > 0 && (
            <>
              <Label count={moving.length}>In progress</Label>
              {moving.map((r) => (
                <ItemRow key={r.deal_id} step={r.step} title={r.title} sub={r.waiting} word={r.price_cents ? euro(r.price_cents) : 'Free'} who={r.other_id ? { id: r.other_id, name: r.other } : null}
                  time={r.selling ? 'Selling' : 'Buying'} to={`/deals/${r.deal_id}`} />
              ))}
            </>
          )}
          {booked > 0 && (
            <>
              <Label count={booked}>Collections</Label>
              {t.orders?.map((order) => (
                <ItemRow key={order.token} step={order.status === 'collected' ? 5 : 4} title={order.bag.title} sub={`From ${order.bag.business.name}`}
                  word={day(order.bag.collect_from)} time={`Until ${hm(order.bag.collect_to)}`} to={`/orders/${order.token}`} />
              ))}
              {!me?.sells_food && current.map((bag) => (
                <ItemRow key={bag.id} step={4} title={bag.title} sub={bagCount(bag)} word={day(bag.collect_from)} time={hm(bag.collect_from)} to={`/bag/${bag.id}`} />
              ))}
              <Collections days={t.collections} />
            </>
          )}
          {me?.sells_food && (
            <>
              <Label count={current.length || undefined} action={<Link to="/new" state={{ from: 'bag' }} className="font-semibold text-brand no-underline">New bag</Link>}>Bags</Label>
              {current.length === 0 && <Clear>None open</Clear>}
              {current.map((bag) => (
                <ItemRow key={bag.id} step={4} title={bag.title} sub={bagCount(bag)} word={day(bag.collect_from)} time={hm(bag.collect_from)} to={`/bag/${bag.id}`} />
              ))}
            </>
          )}
          {listings.length > 0 && (
            <>
              <Label count={listings.length}>Your listings</Label>
              {listings.map((l) => (
                <ItemRow key={l.listing_id} step={l.step} title={l.title} sub={l.status} word={unitPrice(l)} time={ago(l.at)} to={`/listings/${l.listing_id}`} />
              ))}
            </>
          )}
          {requests.length > 0 && (
            <>
              <Label count={requests.length}>Your requests</Label>
              {requests.map((r) => (
                <ItemRow key={r.want_id} step={r.matched ? 2 : 1} title={r.text} sub={r.matched ? 'Matched' : 'Open'}
                  word={r.max_price_cents ? `Up to ${euro(r.max_price_cents)}` : 'Free only'} time={ago(r.at)} to={`/requests/${r.want_id}`} />
              ))}
            </>
          )}
          <div className="h-4" />
        </>
      )}
    </Panes>
  )
}
