import type { ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api, type Daily, type ModelRow } from '../api'
import { Loading } from '../ui/Bits'
import { Panes } from '../ui/Shell'
import { BackBtn, Clear, Disclosure, Label, Problem, Row, Section } from '../ui/kit'

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const dayName = (day: string) => `${Number(day.slice(8, 10))} ${MONTHS[Number(day.slice(5, 7)) - 1] ?? ''}`
const count = (n: number) => n.toLocaleString('en-IE')
const usd = (n: number) => (n === 0 ? '$0' : `$${n < 1 ? n.toFixed(4) : n.toFixed(2)}`)
const DEALS: [string, string][] = [['agreed', 'Agreed'], ['approved', 'Approved'], ['completed', 'Handed over'], ['cancelled', 'Cancelled']]

const Total = ({ value, label }: { value: string; label: string }) => (
  <div className="rounded-box bg-white px-4 py-3 shadow-card">
    <b className="block font-display text-[26px] font-bold leading-8 tracking-[-0.01em]">{value}</b>
    <span className="block text-[15px] font-medium leading-5 text-mute">{label}</span>
  </div>
)

function lastDays(days: Daily[], span: number): Daily[] {
  const counts = new Map(days.map((d) => [d.day, d.count]))
  return Array.from({ length: span }, (_, i) => {
    const day = new Date(Date.now() - (span - 1 - i) * 86_400_000).toISOString().slice(0, 10)
    return { day, count: counts.get(day) ?? 0 }
  })
}

function Days({ title, days, span }: { title: string; days: Daily[]; span: number }) {
  const slots = lastDays(days, span)
  const top = Math.max(1, ...slots.map((d) => d.count))
  const total = slots.reduce((sum, d) => sum + d.count, 0)
  return (
    <section aria-label={title} className="rounded-card bg-white p-5 shadow-card">
      <div className="mb-4 flex items-baseline">
        <h2 className="text-[15px] font-semibold leading-5 text-mute">{title}</h2>
        <span className="ml-auto text-[17px] font-semibold tabular-nums">{total}</span>
      </div>
      <ul className="m-0 flex h-[120px] list-none items-end gap-[3px] p-0">
        {slots.map((d) => (
          <li key={d.day} aria-label={`${dayName(d.day)}: ${d.count}`} title={`${dayName(d.day)}: ${d.count}`} className="flex h-full min-w-0 flex-1 flex-col justify-end">
            <span className={`block w-full rounded-t-[3px] ${d.count ? 'bg-brand' : 'bg-chip'}`} style={{ height: d.count ? `${Math.max(6, (d.count / top) * 100)}%` : '3px' }} />
          </li>
        ))}
      </ul>
      <div className="mt-2 flex text-[13px] font-medium text-mute"><span>{dayName(slots[0].day)}</span><span className="ml-auto">Today</span></div>
    </section>
  )
}

const Cell = ({ children, wide }: { children: ReactNode; wide?: boolean }) => (
  <td className={`border-t border-rule px-3 py-2.5 text-[14px] ${wide ? 'text-left font-medium' : 'text-right tabular-nums text-soft'}`}>{children}</td>
)

function Models({ rows, total }: { rows: ModelRow[]; total: number }) {
  if (!rows.length) return <Clear>None yet</Clear>
  return (
    <div className="overflow-x-auto rounded-box bg-white shadow-card">
      <table className="w-full border-collapse">
        <caption className="sr-only">Model calls</caption>
        <thead>
          <tr className="text-[13px] font-semibold text-mute">
            {['Call', 'Model', 'Calls', 'Failed', 'Tokens in', 'Tokens out', 'Average', 'Cost'].map((h, i) => (
              <th key={h} scope="col" className={`px-3 py-2.5 ${i < 2 ? 'text-left' : 'text-right'}`}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={`${r.call}-${r.model}`}>
              <Cell wide>{r.call}</Cell>
              <Cell wide>{r.model}</Cell>
              <Cell>{count(r.calls)}</Cell>
              <Cell>{r.failed ? count(r.failed) : '0'}</Cell>
              <Cell>{count(r.input_tokens)}</Cell>
              <Cell>{count(r.output_tokens)}</Cell>
              <Cell>{(r.ms / 1000).toFixed(1)} s</Cell>
              <Cell>{usd(r.usd)}</Cell>
            </tr>
          ))}
          <tr>
            <td colSpan={7} className="border-t border-rule px-3 py-2.5 text-[14px] font-semibold">Total</td>
            <td className="border-t border-rule px-3 py-2.5 text-right text-[14px] font-semibold tabular-nums">{usd(total)}</td>
          </tr>
        </tbody>
      </table>
    </div>
  )
}

export function AdminScreen() {
  // Source: https://tanstack.com/query/latest/docs/framework/react/guides/polling
  const q = useQuery({ queryKey: ['admin'], queryFn: api.admin, refetchInterval: 15000 })
  const d = q.data
  const accounts = d ? d.accounts.businesses + d.accounts.organisations + d.accounts.individuals : 0
  return (
    <Panes>
      <div className="flex items-center gap-3 pt-1">
        <BackBtn to="/settings" />
        <h1 className="font-display text-[30px] font-bold leading-9 tracking-[-0.02em]">Operator</h1>
        {d && <span className="ml-auto text-[14px] font-semibold text-mute">Last {d.days} days</span>}
      </div>
      {q.isError && <div className="mt-4"><Problem error={q.error} /></div>}
      {q.isPending && <Loading />}
      {d && (
        <>
          <div className="mt-5 grid grid-cols-2 gap-2.5 md:grid-cols-4">
            <Total value={count(accounts)} label="Accounts" />
            <Total value={count(d.accounts.active_this_week)} label="Active this week" />
            <Total value={count(d.market.deals.completed ?? 0)} label="Handovers" />
            <Total value={usd(d.model_usd)} label="Model cost" />
          </div>
          <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
            <Days title="Sign-ups" days={d.accounts.signups} span={d.days} />
            <Days title="Page views" days={d.views} span={d.days} />
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 md:gap-4">
            <Section title="Accounts">
              <Row label="Businesses" value={count(d.accounts.businesses)} />
              <Row label="Organisations" value={count(d.accounts.organisations)} />
              <Row label="Individuals" value={count(d.accounts.individuals)} />
            </Section>
            <Section title="Marketplace">
              <Row label="Listings live" value={count(d.market.listings_live)} />
              <Row label="Requests open" value={count(d.market.requests_open)} />
              <Row label="Kept from waste" value={`${d.market.kg_kept} kg`} />
            </Section>
            <Section title="Deals">
              {DEALS.map(([key, label]) => <Row key={key} label={label} value={count(d.market.deals[key] ?? 0)} />)}
            </Section>
            <Section title="Agents">
              <Row label="Deals agreed by agents" value={count(d.agents.deals)} />
              <Row label="Moves per deal" value={String(d.agents.moves_per_deal)} />
              <Row label="Blocked moves" value={count(d.agents.blocked)} />
            </Section>
          </div>
          <h2 className="mb-2 mt-6 text-[14px] font-semibold leading-5 text-mute">Model calls</h2>
          <Models rows={d.models} total={d.model_usd} />
          <Section title="Pages">
            {d.pages.length === 0 && <Row label="None yet" />}
            {d.pages.map((p) => <Row key={p.path} label={p.path} value={count(p.views)} />)}
          </Section>
          <Label>Outbox</Label>
          {d.outbox.length === 0 && <Clear>None yet</Clear>}
          <div className="flex flex-col gap-2.5">
            {d.outbox.map((mail) => (
              <Disclosure key={mail.id} title={mail.email} summary={mail.status}>
                <div className="border-t border-rule px-4 py-3 text-[14px] leading-5">
                  <p className="m-0 font-semibold">{mail.subject}</p>
                  <p className="m-0 mt-1 whitespace-pre-line text-soft">{mail.text}</p>
                  {mail.reason && <p className="m-0 mt-2 font-medium text-[#B42318]">{mail.reason}</p>}
                </div>
              </Disclosure>
            ))}
          </div>
          <div className="h-6" />
        </>
      )}
    </Panes>
  )
}
