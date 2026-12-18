import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react'
import { ApiError, api, type Found } from '../api'
import { Working } from './Ring'

const BOX = 'h-[52px] w-full rounded-[14px] border border-line bg-canvas px-4 pr-11 text-[17px] text-ink outline-none placeholder:text-[#A9AFAB] focus:border-brand'
const PAUSE_MS = 300

// See also: https://www.w3.org/WAI/ARIA/apg/patterns/combobox/
export function AddressFinder({ value, onChange, onPick, label = 'Address', placeholder = 'Start typing your address' }: {
  value: string; onChange: (text: string) => void; onPick?: (label: string) => void; label?: string; placeholder?: string
}) {
  const [found, setFound] = useState<Found[]>([])
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  const [active, setActive] = useState(-1)
  const [typed, setTyped] = useState('')
  const latest = useRef('')
  const list = useId()

  useEffect(() => {
    const q = typed.trim()
    latest.current = q
    if (q.length < 3) return
    const wait = setTimeout(async () => {
      setBusy(true)
      try {
        const places = await api.places(q)
        if (latest.current !== q) return
        setFound(places)
        setActive(-1)
        setNote(places.length ? '' : 'No address found. Add the area or the Dublin district.')
      } catch (e) {
        if (latest.current !== q) return
        setFound([])
        setNote(e instanceof ApiError ? e.message : 'Address lookup is not answering. Try again in a minute.')
      } finally {
        if (latest.current === q) setBusy(false)
      }
    }, PAUSE_MS)
    return () => clearTimeout(wait)
  }, [typed])

  const type = (text: string) => {
    onChange(text)
    setTyped(text)
    setFound([])
    setNote('')
    setBusy(false)
  }
  const pick = (place: Found) => {
    latest.current = ''
    onChange(place.label)
    onPick?.(place.label)
    setFound([])
    setTyped('')
  }
  const keys = (e: KeyboardEvent<HTMLInputElement>) => {
    if (!found.length) return
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      const step = e.key === 'ArrowDown' ? 1 : -1
      setActive((at) => (at + step + found.length) % found.length)
    } else if (e.key === 'Enter' && active >= 0) {
      e.preventDefault()
      pick(found[active])
    } else if (e.key === 'Escape') {
      setFound([])
    }
  }
  return (
    <div>
      <div className="relative">
        <input aria-label={label} required value={value} autoComplete="off" placeholder={placeholder} className={BOX}
          role="combobox" aria-expanded={found.length > 0} aria-controls={list} aria-autocomplete="list"
          aria-activedescendant={active >= 0 ? `${list}-${active}` : undefined}
          onChange={(e) => type(e.target.value)} onKeyDown={keys} />
        {busy && <span className="pointer-events-none absolute right-4 top-1/2 flex -translate-y-1/2"><Working size={18} /></span>}
      </div>
      {found.length > 0 && (
        <div className="mt-2 overflow-hidden rounded-[14px] border border-line bg-white">
          <ul id={list} role="listbox" aria-label="Addresses found">
            {found.map((place, at) => (
              <li key={place.label} role="presentation" className="border-b border-line last:border-b-0">
                <button type="button" id={`${list}-${at}`} role="option" aria-selected={at === active} tabIndex={-1}
                  onMouseDown={(e) => e.preventDefault()} onClick={() => pick(place)}
                  className={`block w-full px-4 py-3 text-left text-[15px] leading-5 text-ink ${at === active ? 'bg-chip' : ''}`}>
                  {place.label}
                </button>
              </li>
            ))}
          </ul>
          <p className="border-t border-line px-4 py-2 text-[12.5px] text-soft">Addresses © OpenStreetMap contributors</p>
        </div>
      )}
      {note && <p role="status" className="mt-2 text-[14px] text-mute">{note}</p>}
    </div>
  )
}
