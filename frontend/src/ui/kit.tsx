import { useEffect, useId, useImperativeHandle, useRef, useState, type ButtonHTMLAttributes, type FormEvent, type InputHTMLAttributes, type KeyboardEvent, type MouseEvent, type ReactNode, type Ref } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowUp, Armchair, Box, Camera, ChevronDown, ChevronLeft, ChevronRight, Cpu, Croissant, Info, Layers, Mic, Package, Paperclip, Shirt, Sprout, type LucideIcon } from 'lucide-react'
import type { Step, StepKey } from '../api'
import { ago, initial } from '../fmt'
import { Ring, Working } from './Ring'
import { CameraSheet, PhotoMenu, desktop } from './Camera'

export function Label({ children, count, amber, action }: { children: ReactNode; count?: number; amber?: boolean; action?: ReactNode }) {
  const on = amber ? 'bg-amber-deep text-white' : 'bg-brand text-white'
  return (
    <h2 className="mb-2 mt-6 flex items-center gap-2 text-[14px] font-semibold leading-5 text-mute">
      {children}
      {count !== undefined && (
        <span className={`grid h-5 min-w-5 place-items-center rounded-full px-1.5 text-[12px] font-bold ${count ? on : 'bg-sand text-mute'}`}>{count}</span>
      )}
      {action && <span className="ml-auto text-[15px]">{action}</span>}
    </h2>
  )
}

export const NeedsYou = () => <em className="font-semibold not-italic text-amber-deep">Needs you</em>

export const Card = ({ children, className = '' }: { children: ReactNode; className?: string }) => (
  <div className={`rounded-box bg-white shadow-card ${className}`}>{children}</div>
)
export const Clear = ({ children }: { children: ReactNode }) => (
  <p className="m-0 rounded-[14px] bg-chip px-4 py-3 text-[15px] font-semibold">{children}</p>
)
export const Group = ({ children, className = '' }: { children: ReactNode; className?: string }) => (
  <div className={`overflow-hidden rounded-box bg-white shadow-card ${className}`}>{children}</div>
)
export const Section = ({ title, children }: { title: string; children: ReactNode }) => (
  <section aria-label={title}>
    <Label>{title}</Label>
    <Group>{children}</Group>
  </section>
)

const ROW = 'flex min-h-[44px] items-center gap-2.5 border-t border-rule px-4 py-2 text-[15px] font-medium leading-5 text-ink no-underline first:border-t-0'
export function Row({ label, value, children, to }: { label?: ReactNode; value?: ReactNode; children?: ReactNode; to?: string }) {
  const body = (
    <>
      {label !== undefined && <span className="flex-none">{label}</span>}
      {children}
      {value !== undefined && <span className="ml-auto text-right text-mute">{value}</span>}
      {to && <ChevronRight size={16} className={`flex-none text-[#9AA39D] ${value === undefined ? 'ml-auto' : ''}`} aria-hidden="true" />}
    </>
  )
  return to ? <Link to={to} className={ROW}>{body}</Link> : <div className={ROW}>{body}</div>
}

export function ActionRow({ children, value, onClick, busy, danger }: { children: ReactNode; value?: ReactNode; onClick: () => void; busy?: boolean; danger?: boolean }) {
  return (
    <button type="button" disabled={busy} onClick={onClick} className={`${ROW.replace('text-ink', danger ? 'text-[#B42318]' : 'text-brand')} w-full text-left font-semibold disabled:text-[#8BA195]`}>
      {children}
      {value !== undefined && <span className="ml-auto text-right font-medium text-mute">{value}</span>}
    </button>
  )
}

export interface Why { why?: string; open?: boolean; onWhy?: () => void }

const WhyBtn = ({ label, open, onWhy }: { label: string; open?: boolean; onWhy?: () => void }) => (
  <button type="button" aria-expanded={!!open} aria-label={`Why this ${label.toLowerCase()}`} onClick={onWhy}
    className={`relative z-10 -ml-1 grid h-6 w-6 flex-none place-items-center rounded-full ${open ? 'text-brand' : 'text-[#9AA39D]'}`}>
    <Info size={15} strokeWidth={2.2} aria-hidden="true" />
  </button>
)

export const Reason = ({ text }: { text: string }) => (
  <p className="gl-rise m-0 px-4 pb-2.5 text-[13px] font-medium leading-[18px] text-soft">{text}</p>
)

export function RowInput({ label, suffix, why, open, onWhy, id, ...rest }: InputHTMLAttributes<HTMLInputElement> & { label: string; suffix?: string } & Why) {
  const made = useId()
  const field = id ?? made
  if (why) {
    return (
      <div className={ROW}>
        <label htmlFor={field} className="flex-none">{label}</label>
        <WhyBtn label={label} open={open} onWhy={onWhy} />
        <input id={field} {...rest} className="ml-auto min-w-0 flex-1 bg-transparent text-right text-[15px] font-medium text-mute outline-none placeholder:text-[#A9AFAB] focus:text-ink" />
        {suffix && <span className="flex-none text-mute">{suffix}</span>}
      </div>
    )
  }
  return (
    <label className={ROW}>
      <span className="flex-none">{label}</span>
      <input id={id} {...rest} className="ml-auto min-w-0 flex-1 bg-transparent text-right text-[15px] font-medium text-mute outline-none placeholder:text-[#A9AFAB] focus:text-ink" />
      {suffix && <span className="flex-none text-mute">{suffix}</span>}
    </label>
  )
}

export function RowSelect({ label, value, options, onChange, why, open, onWhy }: { label: string; value: string; options: string[]; onChange: (v: string) => void } & Why) {
  return (
    <div className={`${ROW} relative`}>
      <span className="flex-none">{label}</span>
      {why && <WhyBtn label={label} open={open} onWhy={onWhy} />}
      <span className="ml-auto text-right text-mute">{value}</span>
      <ChevronRight size={16} className="flex-none rotate-90 text-[#9AA39D]" aria-hidden="true" />
      <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} className="absolute inset-0 h-full w-full cursor-pointer opacity-0">
        {options.map((o) => <option key={o} value={o}>{o}</option>)}
      </select>
    </div>
  )
}

export const Status = ({ step, word }: { step: number; word: string }) => (
  <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-[14px] font-semibold"><Ring step={step} size={20} />{word}</span>
)

export function Named({ text, who }: { text: string; who?: { id: string; name: string } | null }) {
  const at = who ? text.indexOf(who.name) : -1
  if (!who || at < 0) return <>{text}</>
  return <>{text.slice(0, at)}<Link to={`/businesses/${who.id}`} className="relative z-10 text-inherit no-underline">{who.name}</Link>{text.slice(at + who.name.length)}</>
}

export function ItemRow({ step = 0, title, sub, word, time, to, who }: {
  step?: number; title: string; sub?: string | null; word: string; time?: string; to?: string | null; who?: { id: string; name: string } | null
}) {
  const named = !!to && !!who && !!sub?.includes(who.name)
  const heading = 'block truncate text-[16px] font-semibold leading-[21px] first-letter:uppercase'
  const body = (
    <>
      <Ring step={step} size={30} />
      <span className="min-w-0">
        {named && to ? <Link to={to} className={`${heading} text-ink no-underline after:absolute after:inset-0`}>{title}</Link> : <span className={heading}>{title}</span>}
        {sub && <span className="block truncate text-[14px] leading-5 text-mute">{named ? <Named text={sub} who={who} /> : sub}</span>}
      </span>
      <span className="text-right text-[14px] font-semibold leading-5">
        {word}
        {time && <span className="block text-[13px] font-normal text-mute">{time}</span>}
      </span>
    </>
  )
  const cls = 'grid grid-cols-[30px_minmax(0,1fr)_auto] items-center gap-3 py-2 text-ink no-underline'
  if (named) return <div className={`relative ${cls}`}>{body}</div>
  return to ? <Link to={to} className={cls}>{body}</Link> : <div className={cls}>{body}</div>
}

type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & { kind?: 'pri' | 'sec' | 'txt' | 'red'; small?: boolean; to?: string; href?: string; busy?: boolean }
const KIND = {
  pri: 'bg-brand text-white active:bg-brand-dark disabled:bg-[#8BA195]',
  sec: 'bg-sand text-ink active:bg-[#DDD8CE] disabled:bg-[#F0EDE7] disabled:text-[#8B8C89]',
  txt: 'text-brand disabled:text-[#8BA195]',
  red: 'bg-[#B42318] text-white disabled:bg-[#D58C84]',
}
export function Btn({ kind = 'pri', small, to, href, busy, className = '', children, disabled, ...rest }: BtnProps) {
  const cls = `inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-full font-semibold no-underline transition-colors ${small ? 'h-9 px-4 text-[15px]' : 'h-11 px-5 text-[15px]'} ${KIND[kind]} ${className}`
  if (to) return <Link to={to} className={cls}>{children}</Link>
  if (href) return <a href={href} target="_blank" rel="noreferrer" className={cls}>{children}</a>
  return (
    <button type="button" {...rest} disabled={disabled || busy} aria-busy={busy || undefined} className={cls}>
      {busy && <Working size={16} tone={kind === 'pri' || kind === 'red' ? 'ink' : 'paper'} />}{children}
    </button>
  )
}
export const Pair = ({ children }: { children: ReactNode }) => <div className="grid grid-cols-2 gap-2">{children}</div>

export const Chip = ({ children, green }: { children: ReactNode; green?: boolean }) => (
  <span className={`inline-flex h-[26px] items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 text-[13px] font-semibold ${green ? 'bg-tint text-brand' : 'bg-chip'}`}>{children}</span>
)

export function Chips({ label, options, value, onChange }: { label: string; options: string[]; value: string; onChange: (v: string) => void }) {
  return (
    <div role="group" aria-label={label} className="flex gap-2 overflow-x-auto [scrollbar-width:none] md:flex-wrap md:overflow-visible">
      {options.map((o) => (
        <button key={o} type="button" aria-pressed={o === value} onClick={() => onChange(o)}
          className={`h-8 flex-none rounded-full px-3.5 text-[15px] leading-5 ${o === value ? 'bg-brand font-semibold text-white' : 'bg-sand font-medium text-ink'}`}>{o}</button>
      ))}
    </div>
  )
}

export function Segment<T extends string>({ label, options, value, onChange }: { label: string; options: [T, string][]; value: T; onChange: (v: T) => void }) {
  return (
    <div role="radiogroup" aria-label={label} className="grid auto-cols-fr grid-flow-col gap-0.5 rounded-full bg-sand p-[3px]">
      {options.map(([key, text]) => (
        <button key={key} type="button" role="radio" aria-checked={key === value} onClick={() => onChange(key)}
          className={`rounded-full py-[7px] text-center text-[15px] leading-5 transition-colors ${key === value ? 'bg-white font-semibold text-ink shadow-pill' : 'font-medium text-soft'}`}>{text}</button>
      ))}
    </div>
  )
}

export const Chevron = ({ open, className = '' }: { open: boolean; className?: string }) => (
  <ChevronDown size={16} aria-hidden="true" className={`flex-none transition-transform ${open ? 'rotate-180' : ''} ${className}`} />
)

export const Note = ({ lines }: { lines: string[] }) => (
  <div className="rounded-xl bg-canvas px-3 py-2 text-[14px] font-medium leading-5 text-soft">
    {lines.map((line, i) => <span key={i} className={`block ${i === 0 ? 'text-ink' : ''}`}>{line}</span>)}
  </div>
)

const WORD: Record<StepKey, string> = { listed: 'Listed', matched: 'Matched', agreed: 'Agreed', approved: 'Approved', done: 'Done' }

export function Steps({ steps, needsYou, opens, agreed }: {
  steps: Step[]; needsYou?: boolean; opens?: boolean; agreed?: { label: string; body: ReactNode | null }
}) {
  const [open, setOpen] = useState<StepKey[]>([])
  const flip = (key: StepKey) => setOpen(open.includes(key) ? open.filter((k) => k !== key) : [...open, key])
  return (
    <ol className="m-0 list-none p-0">
      {steps.map((step, i) => {
        const waiting = step.state === 'waiting'
        const shut = !open.includes(step.key)
        const time = step.at ? ago(step.at) : ''
        const body = step.key === 'agreed' && agreed ? agreed.body : step.detail.length ? <Note lines={step.detail} /> : null
        const right = opens && step.key === 'agreed' && agreed && !agreed.body
          ? <span className="whitespace-nowrap pr-[18px] text-[14px] font-medium text-mute">{agreed.label}</span>
          : opens && step.key === 'agreed' && agreed
          ? <button type="button" aria-expanded={!shut} onClick={() => flip(step.key)} className="inline-flex items-center gap-0.5 whitespace-nowrap text-[14px] font-medium text-brand">{agreed.label}<Chevron open={!shut} /></button>
          : opens && body
            ? <button type="button" aria-expanded={!shut} aria-label={`${WORD[step.key]}, ${time}`} onClick={() => flip(step.key)} className="inline-flex items-center gap-0.5 whitespace-nowrap text-[13px] font-medium text-mute">{time}<Chevron open={!shut} /></button>
            : <time className={`whitespace-nowrap text-[13px] font-medium text-mute ${opens ? 'pr-[18px]' : ''}`}>{time}</time>
        return (
          <li key={step.key}>
            <div className="grid h-8 grid-cols-[22px_72px_minmax(0,1fr)_auto] items-center gap-x-2.5 md:grid-cols-[22px_80px_minmax(0,1fr)_auto]">
              <span className={step.state === 'done' ? '' : 'opacity-45'}><Ring step={i + 1} size={22} /></span>
              <b className={`text-[15px] leading-5 ${waiting ? 'font-medium text-mute' : 'font-semibold'}`}>{WORD[step.key]}</b>
              <span className="flex min-w-0 items-center gap-1.5 text-[14px] font-medium leading-5 text-mute">
                {step.text && <><span className="truncate">{step.text}</span>{' '}</>}
                {step.state === 'current' && needsYou && <span className="flex-none"><NeedsYou /></span>}
              </span>
              {right}
            </div>
            {opens && !shut && body && <div className="pb-2 pl-8 pt-0.5">{body}</div>}
          </li>
        )
      })}
    </ol>
  )
}

export function Disclosure({ title, summary, children }: { title: string; summary: string; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="overflow-hidden rounded-box bg-white shadow-card">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex h-12 w-full items-center gap-2 px-4 text-left">
        <b className="text-[15px] font-semibold leading-5">{title}</b>
        <span className="ml-auto text-[14px] font-medium leading-5 text-mute">{summary}</span>
        <Chevron open={open} className="text-mute" />
      </button>
      {open && children}
    </div>
  )
}

interface Recogniser {
  lang: string; interimResults: boolean; continuous: boolean
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null
  onerror: ((e: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void; stop(): void
}

// Source: https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognitionErrorEvent/error
const UNHEARD: Record<string, string> = {
  'not-allowed': 'Allow the microphone in your browser settings or type',
  'service-not-allowed': 'Allow the microphone in your browser settings or type',
  'no-speech': 'Nothing heard. Tap the microphone and speak',
  'audio-capture': 'No microphone found. Type instead',
  network: 'Speech needs a connection. Type instead',
  'language-not-supported': 'Speech is not available in this language here. Type instead',
}

export interface BarHandle { photo: () => void; write: (words: string) => void }

export function AgentBar({ busy, reading, onSay, onPhoto, ref }: {
  busy: boolean; reading?: string; onSay: (words: string) => void; onPhoto: (file: File) => void; ref?: Ref<BarHandle>
}) {
  const [text, setText] = useState('')
  const [hearing, setHearing] = useState(false)
  const [unheard, setUnheard] = useState('')
  const [menu, setMenu] = useState(false)
  const [camera, setCamera] = useState(false)
  const file = useRef<HTMLInputElement>(null)
  const lens = useRef<HTMLButtonElement>(null)
  const box = useRef<HTMLTextAreaElement>(null)
  const ear = useRef<Recogniser | null>(null)
  useEffect(() => {
    const el = box.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight}px`
  }, [text])
  useImperativeHandle(ref, () => ({
    photo: () => (desktop() ? setMenu(true) : file.current?.click()),
    write: (words: string) => {
      setText(words)
      const el = box.current
      if (!el) return
      el.focus()
      requestAnimationFrame(() => el.setSelectionRange(words.length, words.length))
    },
  }), [])
  const speech = window as unknown as { SpeechRecognition?: new () => Recogniser; webkitSpeechRecognition?: new () => Recogniser }
  const Listen = speech.SpeechRecognition ?? speech.webkitSpeechRecognition
  const listen = () => {
    if (hearing) return ear.current?.stop()
    if (!Listen) return
    const heard = new Listen()
    heard.lang = navigator.language || 'en-IE'
    heard.interimResults = true
    heard.continuous = true
    heard.onresult = (e) => setText(Array.from(e.results).map((result) => result[0].transcript).join(' '))
    heard.onerror = (e) => { if (e.error !== 'aborted') setUnheard(UNHEARD[e.error] ?? 'Speech stopped. Type instead') }
    heard.onend = () => setHearing(false)
    ear.current = heard
    setUnheard('')
    setHearing(true)
    heard.start()
  }
  const fine = desktop()
  const choose = () => { setMenu(false); setCamera(false); file.current?.click() }
  const shut = () => { setMenu(false); lens.current?.focus() }
  const send = () => { if (text.trim().length > 2 && !busy) { onSay(text.trim()); setText('') } }
  const submit = (e: FormEvent) => { e.preventDefault(); send() }
  const enter = (e: KeyboardEvent) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }
  const round = 'grid h-10 w-10 flex-none place-items-center self-end rounded-full'
  return (
    <form onSubmit={submit} className={`relative flex min-h-[52px] items-center gap-1 rounded-[26px] bg-white p-1.5 pl-4 shadow-card ${text ? 'ring-[3px] ring-brand/20' : ''}`}>
      {busy && <span className="mr-1.5 flex"><Working size={22} /></span>}
      <textarea ref={box} rows={1} aria-label="Tell your agent" value={busy ? '' : text} disabled={busy} onChange={(e) => setText(e.target.value)} onKeyDown={enter}
        placeholder={busy ? reading ?? 'Working' : hearing ? 'Listening. Tap the microphone to stop' : unheard || 'What do you have or need?'}
        className="max-h-32 min-w-0 flex-1 resize-none bg-transparent py-2 text-[16px] leading-[22px] outline-none placeholder:text-mute" />
      <input ref={file} type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" tabIndex={-1} aria-label="Choose a photo"
        onChange={(e) => { const picked = e.target.files?.[0]; e.target.value = ''; if (picked) onPhoto(picked) }} />
      {!text && (
        <button ref={lens} type="button" aria-label="Photo" aria-haspopup={fine ? 'menu' : undefined} aria-expanded={fine ? menu : undefined} disabled={busy}
          onClick={() => (fine ? setMenu(!menu) : file.current?.click())} className={`${round} text-soft`}><Camera size={22} aria-hidden="true" /></button>
      )}
      {menu && <PhotoMenu onTake={() => { setMenu(false); setCamera(true) }} onChoose={choose} onClose={shut} />}
      {camera && <CameraSheet onPhoto={onPhoto} onChoose={choose} onClose={() => { setCamera(false); lens.current?.focus() }} />}
      {text && !hearing ? (
        <button type="submit" aria-label="Send" disabled={busy} className={`${round} bg-brand text-white`}><ArrowUp size={20} strokeWidth={2.6} aria-hidden="true" /></button>
      ) : (
        <button type="button" aria-label={hearing ? 'Stop listening' : 'Speak'} disabled={!Listen} onClick={listen} className={`${round} text-white ${hearing ? 'bg-[#B42318]' : 'bg-brand'}`}>
          <Mic size={19} aria-hidden="true" />
        </button>
      )}
    </form>
  )
}

const BACK = 'grid h-9 w-9 flex-none place-items-center rounded-full bg-sand text-ink'
export const BackBtn = ({ to }: { to: string }) => {
  const nav = useNavigate()
  const earlier = (e: MouseEvent) => {
    if (!((window.history.state as { idx?: number } | null)?.idx)) return
    e.preventDefault()
    nav(-1)
  }
  return <Link to={to} aria-label="Back" onClick={earlier} className={BACK}><ChevronLeft size={20} strokeWidth={2.4} aria-hidden="true" /></Link>
}

export const Face = ({ name, url, mine, size = 36 }: { name: string; url?: string | null; mine?: boolean; size?: number }) => (
  url
    ? <img src={url} alt="" style={{ width: size, height: size }} className="block flex-none rounded-full bg-sand object-cover" />
    : <Avatar name={name} mine={mine} size={size} />
)

export const Avatar = ({ name, mine, size = 28 }: { name: string; mine?: boolean; size?: number }) => (
  <span aria-hidden="true" style={{ width: size, height: size, fontSize: size * 0.43 }}
    className={`grid flex-none place-items-center rounded-full font-bold ${mine ? 'bg-tint text-brand' : 'bg-chip text-ink'}`}>{initial(name)}</span>
)

const ICONS: Record<string, LucideIcon> = {
  food_beverage: Croissant, packaging_containers: Package, furniture_equipment: Armchair, textiles: Shirt, raw_materials: Layers,
  horticulture_organic: Sprout, office_supplies: Paperclip, electronics: Cpu, other: Box,
}
const TILES = ['#E8EFEA', '#F1E9DA', '#E6ECF0', '#F2E4DD']
export function Thumb({ title, photo, category = 'other', className = '' }: { title: string; photo?: string | null; category?: string; className?: string }) {
  if (photo) return <img src={photo} alt="" className={`flex-none object-cover ${className}`} />
  const Icon = ICONS[category] ?? Box
  const tile = TILES[[...title].reduce((sum, c) => sum + c.charCodeAt(0), 0) % TILES.length]
  return <span aria-hidden="true" style={{ background: tile }} className={`grid flex-none place-items-center text-brand ${className}`}><Icon size={26} strokeWidth={1.6} /></span>
}

export function Toggle({ on, label, onChange }: { on: boolean; label: string; onChange: (v: boolean) => void }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} onClick={() => onChange(!on)}
      className={`relative h-[31px] w-[51px] flex-none rounded-full transition-colors ${on ? 'bg-brand' : 'bg-[#D5D0C6]'}`}>
      <span className={`absolute top-[2px] h-[27px] w-[27px] rounded-full bg-white shadow-[0_1px_3px_rgba(0,0,0,.3)] transition-all ${on ? 'left-[22px]' : 'left-[2px]'}`} />
    </button>
  )
}

export function Confirm({ title, action, busy, onConfirm, onClose }: { title: string; action: string; busy?: boolean; onConfirm: () => void; onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center md:items-center">
      <button type="button" aria-label="Close" onClick={onClose} className="absolute inset-0 bg-black/30" />
      <div role="alertdialog" aria-modal="true" aria-label={title} className="gl-rise relative w-full rounded-t-[26px] bg-canvas p-4 pb-[max(1rem,env(safe-area-inset-bottom))] md:w-[320px] md:rounded-[26px]">
        <p className="m-0 py-3 text-center text-[17px] font-semibold">{title}</p>
        <div className="flex flex-col gap-2">
          <Btn kind="red" busy={busy} onClick={onConfirm}>{action}</Btn>
          <Btn kind="sec" onClick={onClose}>Keep</Btn>
        </div>
      </div>
    </div>
  )
}

export const Problem = ({ error }: { error: unknown }) => (
  <p role="alert" className="m-0 rounded-[14px] bg-[#FBEDE8] px-4 py-3 text-[15px] text-[#7A2E17]">
    {error instanceof Error && error.message ? error.message : 'Something went wrong. Try again.'}
  </p>
)
