import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Lock } from 'lucide-react'
import { api, type Rules } from '../api'
import { Row, Section, Toggle } from '../ui/kit'

export type Change = (patch: Partial<Rules>) => void

export function Choice({ label, value, choices, onChange }: { label: string; value: number; choices: [number, string][]; onChange: (v: number) => void }) {
  const all = choices.some(([n]) => n === value) ? choices : [...choices, [value, String(value)] as [number, string]]
  return (
    <span className="relative -my-2 ml-auto min-w-0 truncate py-2 pl-6 text-right text-mute">
      {all.find(([n]) => n === value)?.[1]}
      <select aria-label={label} value={value} onChange={(e) => onChange(Number(e.target.value))} className="absolute inset-0 h-full w-full cursor-pointer opacity-0">
        {all.map(([n, text]) => <option key={n} value={n}>{text}</option>)}
      </select>
    </span>
  )
}

export function useRules() {
  const qc = useQueryClient()
  const found = useQuery({ queryKey: ['rules'], queryFn: api.rules })
  const [rules, setRules] = useState<Rules | null>(null)
  const [seen, setSeen] = useState<Rules>()
  if (found.data && found.data !== seen) {
    setSeen(found.data)
    setRules(found.data)
  }
  // Source: https://tanstack.com/query/latest/docs/framework/react/guides/updates-from-mutation-responses
  const save = useMutation({ mutationFn: (next: Rules) => api.saveRules(next), onSuccess: (saved) => qc.setQueryData(['rules'], saved) })
  const change: Change = (patch) => {
    if (!rules) return
    const next = { ...rules, ...patch }
    setRules(next)
    save.mutate(next)
  }
  return { rules, change, error: found.error ?? save.error }
}

function Budget({ cents, onSave }: { cents: number; onSave: (cents: number) => void }) {
  const [text, setText] = useState(`€${cents / 100}`)
  const [seen, setSeen] = useState(cents)
  if (cents !== seen) {
    setSeen(cents)
    setText(`€${cents / 100}`)
  }
  const spend = () => {
    const next = Math.max(0, Math.round(parseFloat(text.replace(/[^0-9.,]/g, '').replace(',', '.')) * 100) || 0)
    setText(`€${next / 100}`)
    if (next !== cents) onSave(next)
  }
  return (
    <input aria-label="Monthly budget" inputMode="decimal" value={text} onChange={(e) => setText(e.target.value)} onBlur={spend}
      onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
      className="ml-auto w-28 min-w-0 bg-transparent text-right font-medium text-mute outline-none focus:text-ink" />
  )
}

export function AgentRules({ rules: r, change }: { rules: Rules; change: Change }) {
  return (
    <div id="rules">
      <h2 className="mb-[-8px] mt-8 text-[20px] font-bold leading-7 tracking-[-0.01em]">Rules</h2>
      <Section title="Selling">
        <Row label="Lowest price">
          <Choice label="Lowest price" value={r.floor_percent} onChange={(v) => change({ floor_percent: v })}
            choices={[50, 60, 70, 75, 80, 85, 90, 95, 100].map((n) => [n, n === 100 ? 'The listed price' : `${n}% of the listed price`])} />
        </Row>
      </Section>
      <Section title="Buying">
        <Row label="Monthly budget"><Budget cents={r.monthly_budget_cents} onSave={(cents) => change({ monthly_budget_cents: cents })} /></Row>
        <Row label="Distance">
          <Choice label="Distance" value={r.max_distance_km} onChange={(v) => change({ max_distance_km: v })} choices={[1, 2, 3, 5, 8, 10, 15, 20].map((n) => [n, `${n} km`])} />
        </Row>
      </Section>
      <Section title="Without asking me">
        <Row label="Free items"><span className="ml-auto" /><Toggle on={r.auto_approve_free} label="Free items" onChange={(v) => change({ auto_approve_free: v })} /></Row>
        <Row label="Sales at my price"><span className="ml-auto" /><Toggle on={!!r.auto_approve_sales} label="Sales at my price" onChange={(v) => change({ auto_approve_sales: v })} /></Row>
        <Row label="Donations to charities"><span className="ml-auto" /><Toggle on={r.auto_approve_donations} label="Donations to charities" onChange={(v) => change({ auto_approve_donations: v })} /></Row>
      </Section>
      <Section title="Always asks me">
        <Row label="Payment needs authentication">
          <span className="ml-auto inline-flex items-center gap-1.5 text-mute"><Lock size={14} aria-hidden="true" />Locked</span>
        </Row>
      </Section>
    </div>
  )
}

export function BinRules({ rules: r, change }: { rules: Rules; change: Change }) {
  return (
    <>
      <Row label="Full at">
        <Choice label="Full at" value={r.bin_full_kg} onChange={(v) => change({ bin_full_kg: v })} choices={[1, 2, 5, 10, 20, 50].map((n) => [n, `${n} kg`])} />
      </Row>
      <Row label="List when full without asking">
        <span className="ml-auto" />
        <Toggle on={r.auto_list_signals} label="List when full without asking" onChange={(v) => change({ auto_list_signals: v })} />
      </Row>
    </>
  )
}
