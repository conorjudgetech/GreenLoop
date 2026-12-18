import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Download, Users } from 'lucide-react'
import { amount, api, type Impact, type Past, type Period } from '../api'
import { euro, sum } from '../fmt'
import { Panes } from '../ui/Shell'
import { Loading } from '../ui/Bits'
import { Btn, Chips, Clear, Face, Named, Problem, Segment, Thumb } from '../ui/kit'

const PERIODS: [Period, string][] = [['month', 'Month'], ['year', 'Year'], ['all', 'All']]
const ROLES = ['All', 'Sold', 'Bought', 'Given', 'Received']
const TO: Record<Past['role'], string> = { sold: 'Sold to', bought: 'Bought from', given: 'Given to', received: 'Received from' }
const ROLE: Record<string, Past['role']> = { Sold: 'sold', Bought: 'bought', Given: 'given', Received: 'received' }

const kg = (n: number) => `${Math.round(n * 10) / 10} kg`
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const monthName = (m: string) => MONTHS[Number(m.slice(5, 7)) - 1] ?? m
const date = (iso: string) => new Date(iso).toLocaleDateString('en-IE', { day: 'numeric', month: 'short', timeZone: 'Europe/Dublin' })
const handovers = (n: number) => `${n} ${n === 1 ? 'handover' : 'handovers'}`

const Total = ({ value, label }: { value: string; label: string }) => (
  <div className="rounded-box bg-white px-4 py-3 shadow-card md:px-5 md:py-4">
    <b className="block font-display text-[26px] font-bold leading-8 tracking-[-0.01em] md:text-[30px] md:leading-9">{value}</b>
    <span className="block text-[15px] font-medium leading-5 text-mute md:text-[16px]">{label}</span>
  </div>
)

const Tile = ({ title, children, className = '' }: { title: string; children: ReactNode; className?: string }) => (
  <section aria-label={title} className={`rounded-card bg-white p-5 shadow-card md:p-6 ${className}`}>
    <h2 className="mb-4 text-[15px] font-semibold leading-5 text-mute">{title}</h2>
    {children}
  </section>
)

function ByMonth({ months }: { months: Impact['by_month'] }) {
  const top = Math.max(1, ...months.map((m) => m.kg))
  if (!months.length) return <Clear>None yet</Clear>
  return (
    <ul className="m-0 flex h-[232px] list-none items-end gap-6 p-0">
      {months.map((m) => (
        <li key={m.month} aria-label={`${monthName(m.month)}: ${kg(m.kg)}`} className="flex h-full min-w-0 flex-1 flex-col justify-end text-center">
          <span className="text-[15px] font-medium text-soft">{kg(m.kg)}</span>
          <span className="mt-2 block w-full rounded-t-[10px] bg-brand" style={{ height: `${Math.max(3, (m.kg / top) * 72)}%` }} />
          <span className="mt-2 text-[15px] font-medium text-soft">{monthName(m.month)}</span>
        </li>
      ))}
    </ul>
  )
}

function ByItem({ items }: { items: NonNullable<Impact['by_item']> }) {
  const top = Math.max(1, ...items.map((i) => i.kg))
  if (!items.length) return <Clear>None yet</Clear>
  return (
    <ul className="m-0 flex list-none flex-col gap-5 p-0">
      {items.map((i) => (
        <li key={i.item} className="grid grid-cols-[52px_minmax(0,1fr)_auto] items-center gap-4">
          <Thumb title={i.item} photo={i.photo_url} className="h-[52px] w-[52px] rounded-xl" />
          <span className="min-w-0">
            <b className="block truncate text-[17px] font-medium leading-6">{i.item}</b>
            <span className="mt-1.5 block h-2 overflow-hidden rounded-full bg-chip"><span className="block h-full rounded-full bg-brand" style={{ width: `${(i.kg / top) * 100}%` }} /></span>
          </span>
          <b className="text-[17px] font-semibold">{kg(i.kg)}</b>
        </li>
      ))}
    </ul>
  )
}

function Partners({ partners }: { partners: NonNullable<Impact['partners']> }) {
  if (!partners.length) return <Clear>None yet</Clear>
  return (
    <ul className="m-0 list-none p-0">
      {partners.map((p) => (
        <li key={p.name} className="relative flex min-h-[78px] items-center gap-4 border-t border-rule py-3 first:border-t-0 first:pt-0">
          {p.id || p.face_url
            ? <Face name={p.name} url={p.face_url} size={52} />
            : <span className="grid h-[52px] w-[52px] flex-none place-items-center rounded-full bg-sand text-ink"><Users size={22} aria-hidden="true" /></span>}
          <span className="min-w-0 flex-1 md:flex-none md:basis-[38%]">
            {p.id
              ? <Link to={`/businesses/${p.id}`} className="block truncate text-[17px] font-medium leading-6 text-ink no-underline after:absolute after:inset-0">{p.name}</Link>
              : <b className="block truncate text-[17px] font-medium leading-6">{p.name}</b>}
            {p.area && <span className="block truncate text-[16px] leading-[22px] text-mute">{p.area}</span>}
          </span>
          <span className="hidden min-w-0 flex-1 truncate text-[16px] font-medium text-mute md:block">{p.items?.join(', ')}</span>
          <span className="hidden w-[130px] text-[16px] font-medium text-mute md:block">{handovers(p.count)}</span>
          <b className="whitespace-nowrap text-right text-[17px] font-semibold md:w-[64px]">{p.kg != null ? kg(p.kg) : <span className="font-medium text-mute md:hidden">{handovers(p.count)}</span>}</b>
        </li>
      ))}
    </ul>
  )
}

function Tiles({ d }: { d: Impact }) {
  return (
    <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2 md:gap-5">
      <Tile title="By month"><ByMonth months={d.by_month} /></Tile>
      <Tile title="By item"><ByItem items={d.by_item ?? []} /></Tile>
      <Tile title="Partners" className="md:col-span-2"><Partners partners={d.partners ?? []} /></Tile>
    </div>
  )
}

function History({ rows }: { rows: Past[] }) {
  if (!rows.length) return <Clear>None yet</Clear>
  return (
    <ul className="m-0 flex list-none flex-col gap-1 p-0">
      {rows.map((r) => (
        <li key={r.id} className="relative grid grid-cols-[84px_minmax(0,1fr)_auto] items-center gap-3 py-1">
          <Thumb title={r.item} photo={r.photo_url} className="h-[60px] w-[84px] rounded-xl" />
          <span className="min-w-0">
            <Link to={r.unit === 'bags' ? `/bag/${r.id}` : `/deals/${r.id}`} className="block truncate text-[18px] font-medium leading-6 text-ink no-underline after:absolute after:inset-0 first-letter:uppercase">
              {amount(r.quantity, { unit: r.unit, title: r.item })}
            </Link>
            <span className="block truncate text-[16px] leading-[22px] text-mute">
              <Named text={`${TO[r.role]} ${r.partner === 'The public' ? 'the public' : r.partner}`} who={r.partner_id ? { id: r.partner_id, name: r.partner } : null} />
            </span>
          </span>
          <span className="text-right">
            <b className="block text-[17px] font-semibold leading-6">{euro(r.price_cents)}</b>
            <span className="block text-[15px] leading-5 text-mute">{date(r.at)}</span>
          </span>
        </li>
      ))}
    </ul>
  )
}

function save({ name, blob }: { name: string; blob: Blob }) {
  // Source: https://developer.mozilla.org/en-US/docs/Web/API/URL/createObjectURL_static
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  URL.revokeObjectURL(url)
}

export function ActivityScreen() {
  const [period, setPeriod] = useState<Period>('year')
  const [role, setRole] = useState('All')
  const q = useQuery({ queryKey: ['impact', period], queryFn: () => api.impact(period) })
  const exporting = useMutation({ mutationFn: () => api.exportImpact(period), onSuccess: save })
  const d = q.data
  const rows = (d?.history ?? []).filter((r) => role === 'All' || r.role === ROLE[role])
  return (
    <Panes>
      <div className="flex flex-wrap items-center gap-3 pt-2">
        <h1 className="gl-greet">Activity</h1>
        <div className="ml-auto flex items-center gap-2">
          <Btn kind="sec" small busy={exporting.isPending} onClick={() => exporting.mutate()}><Download size={16} aria-hidden="true" />Export</Btn>
          <div className="w-[190px] md:w-[260px]"><Segment label="Period" options={PERIODS} value={period} onChange={setPeriod} /></div>
        </div>
      </div>
      {exporting.isError && <div className="mt-4"><Problem error={exporting.error} /></div>}
      {q.isError && <div className="mt-4"><Problem error={q.error} /></div>}
      {q.isPending && <Loading />}
      {d && (
        <>
          <div className="mt-5 grid grid-cols-2 gap-2.5 md:grid-cols-4">
            <Total value={kg(d.kg_diverted)} label="Kept from waste" />
            <Total value={kg(d.kg_co2e_avoided)} label="CO₂e avoided" />
            <Total value={sum(d.euro_reclaimed_cents)} label="Earned" />
            <Total value={String(d.completed)} label="Handovers" />
          </div>
          <Tiles d={d} />
          <div className="mb-2 mt-6 flex items-center gap-2">
            <h2 className="text-[15px] font-semibold leading-5 text-mute">History</h2>
            <div className="ml-auto"><Chips label="History" options={ROLES} value={role} onChange={setRole} /></div>
          </div>
          <History rows={rows} />
          <div className="h-6" />
        </>
      )}
    </Panes>
  )
}
