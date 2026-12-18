import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { Camera } from 'lucide-react'
import { api, type Bag, type Listing } from '../api'
import { euro } from '../fmt'
import { shrink } from '../photo'
import { LoopMap } from '../ui/Map'
import { Panes } from '../ui/Shell'
import { Btn, Group, Pair, Problem, Row, RowInput, RowSelect } from '../ui/kit'

export const CONDITIONS = ['New', 'Good', 'Imperfect', 'By-product']
export interface Fields { title: string; quantity: string; unit: string; condition: string; price: string; description: string; brand: string }

export const cents = (text: string) => Math.max(0, Math.round(parseFloat(text.replace(/[^0-9.,]/g, '').replace(',', '.')) * 100) || 0)

export const fieldsOf = (l: Listing): Fields => ({
  title: l.title, quantity: String(l.quantity), unit: l.unit, condition: l.condition, price: euro(l.price_cents), description: l.description,
  brand: l.brand ?? '',
})
export const changesOf = (f: Fields) => ({
  title: f.title.trim(), quantity: Math.max(1, parseInt(f.quantity, 10) || 1), unit: f.unit, condition: f.condition, description: f.description,
  price_cents: cents(f.price), brand: f.brand.trim(),
})

function on(time: string, days: number) {
  const [h, m] = time.split(':').map(Number)
  const moment = new Date()
  moment.setDate(moment.getDate() + days)
  moment.setHours(h, m, 0, 0)
  return moment.toISOString()
}

const TIMES = Array.from({ length: 96 }, (_, i) => `${String(Math.floor(i / 4)).padStart(2, '0')}:${String((i % 4) * 15).padStart(2, '0')}`)

const EVENING = TIMES.indexOf('17:30')

export function nextWindow(now = new Date()) {
  const next = Math.ceil((now.getHours() * 60 + now.getMinutes() + 1) / 15)
  const late = next > TIMES.length - 3
  const from = late ? EVENING : Math.max(EVENING, next)
  return { from: TIMES[from], to: TIMES[from + 2], days: late ? 1 : 0 }
}

function NewBag() {
  const nav = useNavigate()
  const qc = useQueryClient()
  const picker = useRef<HTMLInputElement>(null)
  const made = useRef<Bag | null>(null)
  const [title, setTitle] = useState('')
  const [photo, setPhoto] = useState<File | null>(null)
  const [preview, setPreview] = useState('')
  const [price, setPrice] = useState('€4')
  const [worth, setWorth] = useState('€12')
  const [quantity, setQuantity] = useState('3')
  const [{ from, to, days }, setWindow] = useState(() => nextWindow())
  const loop = useQuery({ queryKey: ['loop'], queryFn: api.loop })
  const save = useMutation({
    mutationFn: async () => {
      const bag = made.current ?? await api.newBag({
        title: title.trim(), price_cents: cents(price), worth_cents: cents(worth), quantity: Math.max(1, parseInt(quantity, 10) || 1),
        collect_from: on(from, days), collect_to: on(to, days),
      })
      made.current = bag
      return photo ? api.bagPhoto(bag.id, photo) : bag
    },
    onSuccess: (bag) => { qc.invalidateQueries(); nav(`/bag/${bag.id}`, { replace: true }) },
  })
  // Source: https://developer.mozilla.org/en-US/docs/Web/API/URL/createObjectURL_static
  const pick = async (file: File) => {
    const small = await shrink(file)
    if (preview) URL.revokeObjectURL(preview)
    setPhoto(small)
    setPreview(URL.createObjectURL(small))
  }
  return (
    <Panes map={<LoopMap loop={loop.data} />}
      footer={<Pair><Btn kind="sec" onClick={() => nav('/home')}>Cancel</Btn><Btn busy={save.isPending} disabled={!title.trim()} onClick={() => save.mutate()}>List</Btn></Pair>}>
      <h1 className="text-[22px] font-bold leading-9 tracking-[-0.01em]">New bag</h1>
      {save.isError && <div className="mt-3"><Problem error={save.error} /></div>}
      <button type="button" onClick={() => picker.current?.click()} aria-label={photo ? 'Change photo' : 'Add photo'}
        className="mt-2 grid aspect-[3/2] w-full place-items-center overflow-hidden rounded-[18px] bg-sand text-soft">
        {preview
          ? <img src={preview} alt="" className="h-full w-full object-cover" />
          : <span className="flex flex-col items-center gap-1 text-[15px] font-semibold"><Camera size={26} aria-hidden="true" />Add photo</span>}
      </button>
      <input ref={picker} type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" tabIndex={-1} aria-label="Choose a photo"
        onChange={(e) => { const picked = e.target.files?.[0]; e.target.value = ''; if (picked) pick(picked) }} />
      <Group className="mt-3">
        <RowInput label="Contents" placeholder="Pastries and a sandwich" value={title} onChange={(e) => setTitle(e.target.value)} />
      </Group>
      <Group className="mt-3">
        <RowInput label="Price" inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} />
        <RowInput label="Worth" inputMode="decimal" value={worth} onChange={(e) => setWorth(e.target.value)} />
        <Row label="Day" value={days ? 'Tomorrow' : 'Today'} />
        <RowSelect label="From" value={from} options={TIMES} onChange={(value) => setWindow({ from: value, to, days })} />
        <RowSelect label="To" value={to} options={TIMES} onChange={(value) => setWindow({ from, to: value, days })} />
        <RowInput label="Quantity" inputMode="numeric" value={quantity} onChange={(e) => setQuantity(e.target.value)} />
      </Group>
    </Panes>
  )
}

export function NewScreen() {
  const from = (useLocation().state as { from?: string } | null)?.from
  return from === 'bag' ? <NewBag /> : <Navigate to="/home" replace />
}
