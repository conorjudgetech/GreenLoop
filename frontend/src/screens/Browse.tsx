import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { Check, Search, SlidersHorizontal } from 'lucide-react'
import { api, ApiError, count, perUnit, type Listing } from '../api'
import { useAuth } from '../auth'
import { euro } from '../fmt'
import { LoopMap, PinMap, type Pin } from '../ui/Map'
import { Loading } from '../ui/Bits'
import { Panes } from '../ui/Shell'
import { BackBtn, Btn, Chips, Clear, Confirm, Face, Group, Label, Named, Problem, Row, Status, Thumb, Toggle } from '../ui/kit'

const pinOf = (l: Listing): Pin[] => (l.seller?.lat == null || l.seller.lon == null ? [] : [{ id: l.id, lat: l.seller.lat, lon: l.seller.lon, label: euro(l.price_cents) }])
const useLoop = () => useQuery({ queryKey: ['loop'], queryFn: api.loop })

export const SHORT: Record<string, string> = {
  food_beverage: 'Food', packaging_containers: 'Packaging', furniture_equipment: 'Furniture', textiles: 'Textiles', raw_materials: 'Materials',
  horticulture_organic: 'Growing', office_supplies: 'Office', electronics: 'Electronics', other: 'Other',
}
type Order = 'nearest' | 'low' | 'high' | 'newest'
const ORDERS: [Order, string][] = [['nearest', 'Nearest'], ['low', 'Price, low to high'], ['high', 'Price, high to low'], ['newest', 'Newest']]
interface Show { free: boolean; near: boolean; today: boolean }
const SHOWS: [keyof Show, string][] = [['free', 'Free only'], ['near', 'Within 2 km'], ['today', 'Collect today']]
const NEAR_KM = 2

const newest = (l: Listing) => new Date(l.published_at ?? l.created_at).getTime()
const BY: Record<Order, (a: Listing, b: Listing) => number> = {
  nearest: (a, b) => (a.distance_km ?? 0) - (b.distance_km ?? 0),
  low: (a, b) => a.price_cents - b.price_cents,
  high: (a, b) => b.price_cents - a.price_cents,
  newest: (a, b) => newest(b) - newest(a),
}

export function arrange(listings: Listing[], order: Order, show: Show) {
  return listings
    .filter((l) => (!show.free || l.price_cents === 0) && (!show.near || l.distance_km == null || l.distance_km <= NEAR_KM))
    .sort(BY[order])
}

export function grouped(listings: Listing[]) {
  const groups: [string, Listing[]][] = []
  for (const l of listings) {
    const found = groups.find(([category]) => category === l.category)
    if (found) found[1].push(l)
    else groups.push([l.category, [l]])
  }
  return groups
}

function Options({ order, show, onOrder, onShow, onClose }: {
  order: Order; show: Show; onOrder: (o: Order) => void; onShow: (s: Show) => void; onClose: () => void
}) {
  const cap = 'block px-1 pb-1 pt-2 text-[14px] font-semibold leading-5 text-mute'
  return (
    <>
      <button type="button" aria-label="Close" onClick={onClose} className="fixed inset-0 z-30 cursor-default" />
      <div role="dialog" aria-label="Sort and show" className="absolute right-0 top-[54px] z-40 w-[284px] rounded-box bg-white px-4 py-2 shadow-float">
        <span className={cap}>Sort by</span>
        <div role="radiogroup" aria-label="Sort by">
          {ORDERS.map(([key, text]) => (
            <button key={key} type="button" role="radio" aria-checked={key === order} onClick={() => onOrder(key)}
              className="flex h-11 w-full items-center px-1 text-left text-[16px] font-medium">
              {text}{key === order && <Check size={16} strokeWidth={3} className="ml-auto text-brand" aria-hidden="true" />}
            </button>
          ))}
        </div>
        <span className={cap}>Show</span>
        {SHOWS.map(([key, text]) => (
          <div key={key} className="flex h-11 items-center px-1 text-[16px] font-medium">
            {text}<span className="ml-auto"><Toggle on={show[key]} label={text} onChange={(on) => onShow({ ...show, [key]: on })} /></span>
          </div>
        ))}
      </div>
    </>
  )
}

export function BrowseScreen() {
  const { me } = useAuth()
  const nav = useNavigate()
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  const [category, setCategory] = useState('All')
  const [order, setOrder] = useState<Order>('nearest')
  const [show, setShow] = useState<Show>({ free: false, near: false, today: false })
  const [options, setOptions] = useState(false)
  useEffect(() => {
    const timer = setTimeout(() => setQ(text.trim()), 300)
    return () => clearTimeout(timer)
  }, [text])
  const sort = order === 'low' || order === 'high' ? 'price' : order
  const asked = { q: q || undefined, sort, free: show.free || undefined, within_km: show.near ? NEAR_KM : undefined, collect_today: show.today || undefined } as const
  const list = useQuery({ queryKey: ['browse', asked], queryFn: () => api.browse(asked) })
  const loop = useLoop()
  const all = arrange(list.data ?? [], order, show)
  const bags = useQuery({ queryKey: ['open-bags'], queryFn: api.openBags })
  const here = new Set(all.map((l) => SHORT[l.category] ?? SHORT.other))
  const chips = ['All', ...[...new Set(Object.values(SHORT))].filter((name) => here.has(name))]
  const items = all.filter((l) => category === 'All' || (SHORT[l.category] ?? SHORT.other) === category)
  const groups = category === 'All' && sort !== 'price' ? grouped(items) : [['', items] as [string, Listing[]]]
  const changed = order !== 'nearest' || show.free || show.near || show.today
  return (
    <Panes map={<PinMap me={loop.data?.me} name={me?.name ?? ''} pins={items.flatMap(pinOf)} onSelect={(id) => nav(`/browse/${id}`)} />}>
      <h1 className="gl-greet pt-2">Browse</h1>
      <div className="relative mt-1 flex items-center gap-3">
        <label className="flex h-12 min-w-0 flex-1 items-center gap-2.5 rounded-full border border-line bg-white px-4">
          <Search size={18} className="flex-none text-soft" aria-hidden="true" />
          <input type="search" aria-label="Search" placeholder="Search" value={text} onChange={(e) => setText(e.target.value)}
            className="min-w-0 flex-1 bg-transparent text-[17px] outline-none placeholder:text-soft [&::-webkit-search-cancel-button]:appearance-none" />
        </label>
        <button type="button" aria-label="Sort and show" aria-expanded={options} onClick={() => setOptions(!options)}
          className={`grid h-11 w-11 flex-none place-items-center rounded-full shadow-card ${options || changed ? 'bg-brand text-white' : 'bg-white text-ink'}`}>
          <SlidersHorizontal size={18} aria-hidden="true" />
        </button>
        {options && <Options order={order} show={show} onOrder={setOrder} onShow={setShow} onClose={() => setOptions(false)} />}
      </div>
      <div className="mt-4"><Chips label="Category" options={chips.includes(category) ? chips : [...chips, category]} value={category} onChange={setCategory} /></div>
      {!!bags.data?.length && <Group className="mt-4"><Row to="/bags" label="Bags" value={`${bags.data.length} today`} /></Group>}
      {list.isError && <div className="mt-3"><Problem error={list.error} /></div>}
      {list.isPending && <Loading />}
      {list.data && items.length === 0 && <div className="mt-3"><Clear>None listed</Clear></div>}
      {groups.map(([group, listings]) => (
        <section key={group || 'one'} aria-label={group ? SHORT[group] ?? SHORT.other : undefined}>
          {group ? <Label>{SHORT[group] ?? SHORT.other}</Label> : <div className="h-3" />}
          <ul className="m-0 flex list-none flex-col gap-1 p-0">
            {listings.map((l) => (
              <li key={l.id} className="relative -mx-2 grid grid-cols-[84px_minmax(0,1fr)_auto] items-center gap-3 rounded-2xl p-2">
                <Thumb title={l.title} photo={l.photo_url} category={l.category} className="h-[60px] w-[84px] rounded-xl" />
                <span className="min-w-0">
                  <Link to={`/browse/${l.id}`} className="block truncate text-[18px] font-medium leading-6 text-ink no-underline after:absolute after:inset-0 first-letter:uppercase">{l.title}</Link>
                  <span className="block truncate text-[16px] leading-[22px] text-mute">
                    <Named text={[l.seller?.name, l.distance_km != null && `${l.distance_km} km`].filter(Boolean).join(', ')} who={l.seller} />
                  </span>
                </span>
                <span className="text-[17px] font-semibold">{euro(l.price_cents)}</span>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </Panes>
  )
}

const STATE: Record<Listing['status'], [number, string]> = { draft: [0, 'Draft'], live: [1, 'Listed'], agreed: [3, 'Agreed'], closed: [5, 'Done'], withdrawn: [0, 'Withdrawn'] }

export function ItemScreen() {
  const { id = '' } = useParams()
  const { me } = useAuth()
  const nav = useNavigate()
  const qc = useQueryClient()
  const browsing = useLocation().pathname.startsWith('/browse')
  const found = useQuery({ queryKey: ['listing', id], queryFn: () => api.listing(id) })
  const loop = useLoop()
  const reserve = useMutation({
    mutationFn: () => api.reserve(id, { price_cents: found.data?.price_cents, listed: found.data?.quantity }),
    onSuccess: (deal) => { qc.invalidateQueries(); nav(`/deals/${deal.id}`) },
    onError: (e) => { if (e instanceof ApiError && e.code === 'add_passkey') nav('/settings'); else qc.invalidateQueries({ queryKey: ['listing', id] }) },
  })
  // Source: https://tanstack.com/query/latest/docs/framework/react/guides/invalidations-from-mutations
  const withdraw = useMutation({ mutationFn: () => api.withdraw(id), onSuccess: () => { qc.invalidateQueries(); nav('/home') } })
  const [asking, setAsking] = useState(false)
  const [copied, setCopied] = useState(false)
  // Source: https://developer.mozilla.org/en-US/docs/Web/API/Clipboard/writeText
  const copyLink = () => navigator.clipboard?.writeText(`${window.location.origin}/p/${id}`).then(() => setCopied(true), () => undefined)
  const l = found.data
  const mine = !!l && l.seller_id === me?.id
  const map = !l || mine ? <LoopMap loop={loop.data} /> : <PinMap me={loop.data?.me} name={me?.name ?? ''} pins={pinOf(l)} selected={l.id} onSelect={() => undefined} />
  if (!l) return <Panes map={map}>{found.isError ? <><BackBtn to="/browse" /><div className="mt-3"><Problem error={found.error} /></div></> : <Loading />}</Panes>

  const footer = mine
    ? (l.status === 'live' || l.status === 'draft') && <div className="grid"><Btn kind="sec" busy={withdraw.isPending} onClick={() => setAsking(true)}>Withdraw</Btn></div>
    : l.status === 'live' && <div className="grid"><Btn busy={reserve.isPending} onClick={() => reserve.mutate()}>Reserve</Btn></div>
  const many = count(l)
  return (
    <Panes map={map} footer={footer}>
      <div className="flex items-center">
        <BackBtn to={browsing ? '/browse' : '/home'} />
        {mine && <span className="ml-auto"><Status step={STATE[l.status][0]} word={STATE[l.status][1]} /></span>}
      </div>
      {l.photo_url && <Thumb title={l.title} photo={l.photo_url} category={l.category} className="mt-3 aspect-[3/2] w-full rounded-[18px]" />}
      <div className="mt-3 flex items-baseline gap-2">
        <h1 className="min-w-0 flex-1 text-[22px] font-bold leading-7 tracking-[-0.01em]">{l.title}</h1>
        <span className="text-[22px] font-bold leading-7">{euro(l.price_cents)}</span>
      </div>
      {(reserve.isError || withdraw.isError) && <div className="mt-3"><Problem error={reserve.error ?? withdraw.error} /></div>}
      {!mine && l.seller && (
        <Group className="mt-3">
          <Row to={`/businesses/${l.seller.id}`}>
            <Face name={l.seller.name} url={l.seller.face_url} size={28} />
            <span className="min-w-0 flex-1 truncate font-semibold">{l.seller.name}</span>
            <span className="flex-none text-mute">{l.distance_km} km</span>
          </Row>
          {!!l.seller.handovers && <Row label="Handovers" value={l.seller.handovers} />}
        </Group>
      )}
      <Group className="mt-2.5">
        <Row label="Quantity" value={l.price_cents && l.quantity > 1 ? `${many} at ${euro(l.price_cents)} ${perUnit(l.unit)}` : many} />
        {l.brand && <Row label="Brand" value={l.brand} />}
        <Row label="Condition" value={l.condition} />
        {l.description && <Row label="Note"><span className="ml-auto text-right font-medium text-mute">{l.description}</span></Row>}
      </Group>
      {mine && l.status === 'live' && (
        <Group className="mt-2.5">
          <Row label="Public link"><button type="button" className="ml-auto font-semibold text-brand" onClick={copyLink}>{copied ? 'Copied' : 'Copy'}</button></Row>
        </Group>
      )}
      {asking && <Confirm title="Withdraw this listing?" action="Withdraw" busy={withdraw.isPending} onConfirm={() => withdraw.mutate()} onClose={() => setAsking(false)} />}
    </Panes>
  )
}
