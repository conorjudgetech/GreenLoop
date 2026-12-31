import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { Camera } from 'lucide-react'
import { api, type Business } from '../api'
import { useAuth } from '../auth'
import { cap } from '../fmt'
import { shrink } from '../photo'
import { Panes } from '../ui/Shell'
import { AddressFinder } from '../ui/Address'
import { Working } from '../ui/Ring'
import { ActionRow, BackBtn, Btn, Confirm, Face, Group, Problem, Row, RowInput, RowSelect, Section, Toggle } from '../ui/kit'
import { NotificationRows } from '../notify'
import { PasskeyRow } from '../passkey'
import { AgentRules, BinRules, useRules } from './Rules'
const Act = ({ children, onClick, busy }: { children: ReactNode; onClick: () => void; busy?: boolean }) => (
  <button type="button" disabled={busy} onClick={onClick} className="ml-auto font-semibold text-brand disabled:text-[#8BA195]">{children}</button>
)
const Value = ({ children }: { children: ReactNode }) => <span className="ml-auto text-right text-mute">{children}</span>
const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
const halfHours = (from: number, count: number) => Array.from({ length: count }, (_, i) => `${String(from + Math.floor(i / 2)).padStart(2, '0')}:${i % 2 ? '30' : '00'}`)
const TIMES = halfHours(7, 25)
const CLOSING = ['Not set', ...halfHours(12, 24)]

export function collectionText(days = '3', at = '16:00') {
  const picked = days.split(',').filter(Boolean).map(Number).sort()
  const names = picked.map((day) => (picked.length > 2 ? DAYS[day].slice(0, 3) : `${DAYS[day]}s`))
  const list = names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}` : names[0]
  return `${list} at ${at}`
}

function Collection({ days, at, onSave }: { days: string; at: string; onSave: (days: string, at: string) => void }) {
  const [picked, setPicked] = useState(days.split(',').filter(Boolean).map(Number))
  const [time, setTime] = useState(at)
  const flip = (day: number) => setPicked(picked.includes(day) ? picked.filter((d) => d !== day) : [...picked, day])
  return (
    <div className="border-t border-rule px-4 py-3">
      <div role="group" aria-label="Collection days" className="flex gap-1.5">
        {DAYS.map((name, day) => (
          <button key={name} type="button" aria-pressed={picked.includes(day)} onClick={() => flip(day)}
            className={`h-9 flex-1 rounded-full text-[14px] font-semibold ${picked.includes(day) ? 'bg-brand text-white' : 'bg-canvas text-ink'}`}>{name.slice(0, 3)}</button>
        ))}
      </div>
      <div className="mt-3 flex items-center gap-2">
        <select aria-label="Collection time" value={time} onChange={(e) => setTime(e.target.value)} className="h-9 flex-1 rounded-full border border-line bg-canvas px-3 text-[15px]">
          {TIMES.map((t) => <option key={t}>{t}</option>)}
        </select>
        <Btn small disabled={!picked.length} onClick={() => onSave([...picked].sort().join(','), time)}>Save</Btn>
      </div>
    </div>
  )
}

function Profile({ me }: { me: Business }) {
  const qc = useQueryClient()
  const file = useRef<HTMLInputElement>(null)
  const done = (b: Business) => qc.setQueryData(['me'], b)
  const change = useMutation({ mutationFn: async (picked: File) => api.changeFace(await shrink(picked)), onSuccess: done })
  const remove = useMutation({ mutationFn: api.removeFace, onSuccess: done })
  const busy = change.isPending || remove.isPending
  return (
    <div className="mt-4">
      <div className="flex items-center gap-4">
        <button type="button" aria-label={me.face_url ? 'Change photo' : 'Add photo'} disabled={busy} onClick={() => file.current?.click()} className="relative flex-none rounded-full">
          <Face name={me.person_name || me.name} url={me.face_url} size={64} mine />
          <span className="absolute -bottom-0.5 -right-0.5 grid h-[26px] w-[26px] place-items-center rounded-full bg-white text-ink shadow-card">
            {busy ? <Working size={14} /> : <Camera size={14} aria-hidden="true" />}
          </span>
        </button>
        <div className="min-w-0">
          <p className="m-0 truncate text-[19px] font-semibold leading-6">{me.name}</p>
          <p className="m-0 truncate text-[14px] leading-5 text-mute">{me.email}</p>
          {me.face_url && <button type="button" disabled={busy} onClick={() => remove.mutate()} className="text-[14px] font-semibold text-brand">Remove photo</button>}
        </div>
      </div>
      <input ref={file} type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" tabIndex={-1} aria-label="Choose a profile photo"
        onChange={(e) => { const picked = e.target.files?.[0]; e.target.value = ''; if (picked) change.mutate(picked) }} />
      {(change.error || remove.error) && <div className="mt-3"><Problem error={change.error ?? remove.error} /></div>}
    </div>
  )
}

type Adding = 'bin' | 'system' | 'square' | 'assistant'
const OPTIONS: [Adding, string, string][] = [
  ['bin', 'Bin or scale', 'Lists what is in it when it is full'],
  ['square', 'Till', 'Square'],
  ['assistant', 'Assistant', 'Any app that takes a connector link'],
  ['system', 'Other system', 'Sends readings with its own key'],
]

function AddConnection({ have, onPick, onClose }: { have: Adding[]; onPick: (what: Adding) => void; onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center md:items-center">
      <button type="button" aria-label="Close" onClick={onClose} className="absolute inset-0 bg-black/30" />
      <div role="dialog" aria-modal="true" aria-label="Add a connection" className="gl-rise relative w-full rounded-t-[26px] bg-canvas p-4 pb-[max(1rem,env(safe-area-inset-bottom))] md:w-[380px] md:rounded-[26px]">
        <p className="m-0 py-3 text-center text-[17px] font-semibold">Add a connection</p>
        <Group>
          {OPTIONS.filter(([what]) => !have.includes(what)).map(([what, title, sub]) => (
            <button key={what} type="button" onClick={() => onPick(what)} className="flex min-h-[56px] w-full flex-col justify-center border-t border-rule px-4 py-2 text-left first:border-t-0">
              <span className="text-[15px] font-semibold leading-5">{title}</span>
              <span className="text-[13px] leading-[18px] text-mute">{sub}</span>
            </button>
          ))}
        </Group>
      </div>
    </div>
  )
}

const Last = ({ children, onClick }: { children: ReactNode; onClick: () => void }) => (
  <Group className="mt-6">
    <button type="button" onClick={onClick} className="flex min-h-[44px] w-full items-center justify-center px-4 py-2 text-[15px] font-semibold text-[#B42318]">{children}</button>
  </Group>
)

export function SettingsScreen() {
  const { me, logout } = useAuth()
  const qc = useQueryClient()
  const nav = useNavigate()
  const [f, setF] = useState({ name: '', phone: '', person: '' })
  const [moving, setMoving] = useState(false)
  const [timing, setTiming] = useState(false)
  const [where, setWhere] = useState('')
  const [sure, setSure] = useState(false)
  const [note, setNote] = useState('')
  const [removing, setRemoving] = useState(false)
  const [params, setParams] = useSearchParams()
  const cardSession = params.get('card_session')
  const cardAdded = params.get('card') === 'added'
  const [seen, setSeen] = useState<typeof me>()
  if (me && me !== seen) {
    setSeen(me)
    setF({ name: me.name, phone: me.phone ?? '', person: me.person_name ?? '' })
  }
  const conn = useQuery({ queryKey: ['connections'], queryFn: api.connections })
  const square = conn.data?.find((c) => c.provider === 'square')
  const assistant = conn.data?.find((c) => c.provider === 'assistant')
  const [link, setLink] = useState('')
  const [copied, setCopied] = useState(false)
  const [turningOff, setTurningOff] = useState(false)

  const agent = useRules()
  const { hash } = useLocation()
  const ready = !!agent.rules
  useEffect(() => { if (ready && hash) document.getElementById(hash.slice(1))?.scrollIntoView() }, [ready, hash])
  const save = useMutation({
    mutationFn: (next: Parameters<typeof api.updateMe>[0]) => api.updateMe(next),
    onSuccess: (b) => { qc.setQueryData(['me'], b); qc.invalidateQueries({ queryKey: ['loop'] }) },
  })
  const connect = useMutation({ mutationFn: api.startSquare, onSuccess: ({ url }) => window.location.assign(url) })
  const sync = useMutation({
    mutationFn: api.syncSquare,
    onSuccess: (s) => { setNote(s.length ? `${s.length} added to Needs you` : 'Nothing new'); qc.invalidateQueries({ queryKey: ['today'] }) },
  })
  const makeLink = useMutation({
    mutationFn: api.makeAssistantLink,
    onSuccess: ({ url }) => { setLink(url); setCopied(false); qc.invalidateQueries({ queryKey: ['connections'] }) },
  })
  const turnOff = useMutation({
    mutationFn: api.turnOffAssistant,
    onSuccess: () => { setTurningOff(false); qc.invalidateQueries({ queryKey: ['connections'] }) },
  })
  // Source: https://developer.mozilla.org/en-US/docs/Web/API/Clipboard/writeText
  const copy = () => navigator.clipboard.writeText(link).then(() => setCopied(true))
  const [adding, setAdding] = useState(false)
  const [dropping, setDropping] = useState<string>()
  const devices = conn.data?.filter((c) => c.provider === 'bin' || c.provider === 'system') ?? []
  const addDevice = useMutation({
    mutationFn: (kind: 'bin' | 'system') => {
      const same = devices.filter((d) => d.provider === kind).length + 1
      return api.addDevice(kind, kind === 'bin' ? `Bin ${same}` : `System ${same}`)
    },
    onSuccess: (made) => { setLink(made.key); setCopied(false); qc.invalidateQueries({ queryKey: ['connections'] }) },
  })
  const removeDevice = useMutation({
    mutationFn: (id: string) => api.removeDevice(id),
    onSuccess: () => { setDropping(undefined); qc.invalidateQueries({ queryKey: ['connections'] }) },
  })
  const pick = (what: Adding) => {
    setAdding(false)
    if (what === 'square') connect.mutate()
    else if (what === 'assistant') makeLink.mutate()
    else addDevice.mutate(what)
  }
  const payouts = useMutation({
    mutationFn: api.startPayouts,
    onSuccess: ({ url }) => { qc.invalidateQueries({ queryKey: ['me'] }); if (url.startsWith('/') && !url.startsWith('/api')) nav(url); else window.location.assign(url) },
  })
  const addCard = useMutation({
    mutationFn: api.startCard,
    onSuccess: ({ url }) => { qc.invalidateQueries({ queryKey: ['me'] }); if (url.startsWith('/') && !url.startsWith('/api')) nav(url); else window.location.assign(url) },
  })
  const { mutate: finishCard, error: finishError } = useMutation({
    mutationFn: api.finishCard,
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['me'] }); setParams({}, { replace: true }) },
  })
  useEffect(() => { if (cardSession) finishCard(cardSession) }, [cardSession, finishCard])
  useEffect(() => {
    if (!cardAdded) return
    qc.invalidateQueries({ queryKey: ['me'] })
    setParams({}, { replace: true })
  }, [cardAdded, qc, setParams])
  const removeCard = useMutation({ mutationFn: api.removeCard, onSuccess: () => { setRemoving(false); qc.invalidateQueries({ queryKey: ['me'] }) } })
  const download = useMutation({
    mutationFn: api.exportMe,
    onSuccess: (data) => {
      const a = document.createElement('a')
      a.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
      a.download = 'greenloop-export.json'
      a.click()
    },
  })
  const remove = useMutation({ mutationFn: api.deleteMe, onSuccess: () => { logout(); nav('/') } })
  const err = addDevice.error ?? removeDevice.error ?? connect.error ?? sync.error ?? makeLink.error ?? turnOff.error ?? payouts.error ?? addCard.error ?? finishError ?? removeCard.error ?? download.error ?? remove.error

  const saveIf = (next: typeof f) => {
    if (!me || !next.name.trim()) return
    const changed = next.name.trim() !== me.name || next.phone.trim() !== (me.phone ?? '') || next.person.trim() !== (me.person_name ?? '')
    if (changed) save.mutate({ name: next.name.trim(), phone: next.phone.trim() || undefined, person_name: next.person.trim() })
  }
  const bins = devices.filter((c) => c.provider === 'bin')

  return (
    <Panes narrow>
      <div className="flex items-center gap-3 pt-1">
        <BackBtn to="/home" />
        <h1 className="font-display text-[30px] font-bold leading-9 tracking-[-0.02em]">Settings</h1>
      </div>
      {me && <Profile me={me} />}
      {me?.operator && <Section title="GreenLoop"><Row label="Operator page" to="/admin" /></Section>}
      <Section title={me?.kind === 'individual' ? 'You' : 'Business'}>
        <RowInput label="Name" required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} onBlur={() => saveIf(f)} />
        {me?.kind !== 'individual' && (
          <RowInput label="First name" placeholder="None" value={f.person} onChange={(e) => setF({ ...f, person: e.target.value })} onBlur={() => saveIf(f)} />
        )}
        {me?.kind === 'business' && (
          <Row label="Sells food"><span className="ml-auto" /><Toggle on={!!me.sells_food} label="Sells food" onChange={(sells_food) => save.mutate({ sells_food })} /></Row>
        )}
        <Row label="Address">
          <span className="ml-auto min-w-0 truncate text-right text-mute">{me?.address ?? me?.area}</span>
          <button type="button" aria-label={moving ? 'Cancel' : 'Change address'} className="flex-none font-semibold text-brand" onClick={() => { setWhere(me?.address ?? ''); setMoving(!moving) }}>{moving ? 'Cancel' : 'Change'}</button>
        </Row>
        {moving && (
          <div className="border-t border-rule px-4 py-3">
            <AddressFinder value={where} onChange={setWhere} onPick={(address) => { save.mutate({ address }); setMoving(false) }} />
          </div>
        )}
        {me?.kind !== 'individual' && (
          <Row label="Collection">
            <span className="ml-auto min-w-0 truncate text-right text-mute">{collectionText(me?.collect_days, me?.collect_at)}</span>
            <button type="button" aria-label={timing ? 'Cancel' : 'Change collection'} className="flex-none font-semibold text-brand" onClick={() => setTiming(!timing)}>{timing ? 'Cancel' : 'Change'}</button>
          </Row>
        )}
        {timing && me && <Collection days={me.collect_days ?? '3'} at={me.collect_at ?? '16:00'} onSave={(collect_days, collect_at) => { save.mutate({ collect_days, collect_at }); setTiming(false) }} />}
        {me?.kind === 'business' && (
          <RowSelect label="Closes at" value={me.closes_at ?? CLOSING[0]} options={[...new Set([...CLOSING, me.closes_at ?? CLOSING[0]])]} onChange={(at) => save.mutate({ closes_at: at === CLOSING[0] ? null : at })} />
        )}
        <RowInput label="Phone" type="tel" placeholder="None" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} onBlur={() => saveIf(f)} />
        {save.isSuccess && <Row><span role="status" className="text-brand">Saved</span></Row>}
      </Section>
      {agent.rules && <AgentRules rules={agent.rules} change={agent.change} />}
      {agent.error && <div className="mt-4"><Problem error={agent.error} /></div>}
      <Section title="Connections">
        {devices.map((d) => (
          <Row key={d.id} label={d.name || 'Bin'}>
            <Value>Connected</Value>
            <button type="button" className="font-semibold text-[#B42318]" onClick={() => setDropping(d.id)}>Remove</button>
          </Row>
        ))}
        {bins.length > 0 && agent.rules && <BinRules rules={agent.rules} change={agent.change} />}
        <Row label="Till">
          {square
            ? <><Value>Square</Value><button type="button" className="font-semibold text-brand disabled:text-[#8BA195]" disabled={sync.isPending} onClick={() => sync.mutate()}>Check now</button></>
            : <Act busy={connect.isPending} onClick={() => connect.mutate()}>Connect Square</Act>}
        </Row>
        {note && <Row><span role="status" className="text-brand">{note}</span></Row>}
        <Row label="Assistant">
          {link
            ? <Act onClick={copy}>{copied ? 'Copied' : 'Copy'}</Act>
            : assistant
              ? <><Value>Connected</Value><button type="button" className="font-semibold text-[#B42318]" onClick={() => setTurningOff(true)}>Turn off</button></>
              : <Act busy={makeLink.isPending} onClick={() => makeLink.mutate()}>Create link</Act>}
        </Row>
        {link && (
          <div className="border-t border-rule px-4 py-3">
            <input readOnly aria-label="Link" value={link} onFocus={(e) => e.target.select()} className="w-full rounded-xl bg-canvas px-3 py-2 font-mono text-[13px] outline-none" />
            <p className="m-0 mt-2 text-[14px] text-mute">Copy it now. It is shown only once.</p>
          </div>
        )}
        <Row><button type="button" disabled={addDevice.isPending} onClick={() => setAdding(true)} className="font-semibold text-brand">Add a connection</button></Row>
      </Section>
      <Section title="Money">
        <Row label="Card">
          {me?.card_last4
            ? <><Value>{cap(me.card_brand ?? '')} {me.card_last4}</Value><button type="button" className="font-semibold text-[#B42318]" onClick={() => setRemoving(true)}>Remove</button></>
            : <Act busy={addCard.isPending} onClick={() => addCard.mutate()}>Add</Act>}
        </Row>
        <Row label="Payouts">
          {me?.payouts_ready ? <Value>Ready</Value> : <Act busy={payouts.isPending} onClick={() => payouts.mutate()}>Set up</Act>}
        </Row>
      </Section>
      <Section title="Notifications">
        <NotificationRows />
      </Section>
      <Section title="Security">
        <PasskeyRow />
      </Section>
      <Section title="Data">
        <ActionRow busy={download.isPending} onClick={() => download.mutate()}>Download my data</ActionRow>
        <ActionRow danger onClick={() => setSure(true)}>Delete account</ActionRow>
      </Section>
      {err && <div className="mt-4"><Problem error={err} /></div>}
      {save.isError && <div className="mt-4"><Problem error={save.error} /></div>}
      <Last onClick={logout}>Sign out</Last>
      <div className="h-6" />
      {sure && <Confirm title="Delete this account?" action="Delete" busy={remove.isPending} onConfirm={() => remove.mutate()} onClose={() => setSure(false)} />}
      {adding && (
        <AddConnection have={[...(square ? ['square' as const] : []), ...(assistant ? ['assistant' as const] : [])]} onPick={pick} onClose={() => setAdding(false)} />
      )}
      {dropping && <Confirm title="Remove this connection?" action="Remove" busy={removeDevice.isPending} onConfirm={() => removeDevice.mutate(dropping)} onClose={() => setDropping(undefined)} />}
      {turningOff && <Confirm title="Turn off the assistant link?" action="Turn off" busy={turnOff.isPending} onConfirm={() => turnOff.mutate()} onClose={() => setTurningOff(false)} />}
      {removing && <Confirm title="Remove this card?" action="Remove" busy={removeCard.isPending} onConfirm={() => removeCard.mutate()} onClose={() => setRemoving(false)} />}
    </Panes>
  )
}
