import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useParams, useSearchParams } from 'react-router-dom'
import jsQR from 'jsqr'
import { api } from '../api'
import { dayTime, euro } from '../fmt'
import { Panes } from '../ui/Shell'
import { BackBtn, Btn, Card, Group, Problem, Row, RowInput, Status } from '../ui/kit'
import { Thing, useDeal } from './Deal'

export interface Scanned { kind: 'deal' | 'bag'; id: string; code: string }

export function passIn(text: string): Scanned | null {
  try {
    const url = new URL(text, window.location.origin)
    const code = url.searchParams.get('code')
    if (!code || !/^\d{4}$/.test(code)) return null
    const bag = url.pathname.match(/\/scan\/bags\/([^/]+)$/)
    if (bag) return { kind: 'bag', id: bag[1], code }
    const deal = url.pathname.match(/\/scan\/([^/]+)$/)
    return deal ? { kind: 'deal', id: deal[1], code } : null
  } catch {
    return null
  }
}

export function CodeForm({ busy, onCode }: { busy: boolean; onCode: (code: string) => void }) {
  const [code, setCode] = useState('')
  const submit = (e: FormEvent) => { e.preventDefault(); onCode(code) }
  return (
    <form onSubmit={submit} className="mt-3 flex flex-col gap-3">
      <Group>
        <RowInput label="Code" inputMode="numeric" autoComplete="one-time-code" maxLength={4} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} />
      </Group>
      <Btn type="submit" busy={busy} disabled={code.length !== 4}>Done</Btn>
    </form>
  )
}

function Camera({ onPass }: { onPass: (pass: Scanned) => void }) {
  const video = useRef<HTMLVideoElement>(null)
  const [off, setOff] = useState(false)
  useEffect(() => {
    let stopped = false
    let stream: MediaStream | undefined
    const frame = document.createElement('canvas')
    const watch = async () => {
      try {
        // Source: https://developer.mozilla.org/en-US/docs/Web/API/MediaTrackConstraints/facingMode
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } })
        const el = video.current
        if (stopped || !el) return stream.getTracks().forEach((track) => track.stop())
        el.srcObject = stream
        await el.play()
        const pen = frame.getContext('2d', { willReadFrequently: true })
        while (!stopped && pen) {
          if (el.videoWidth) {
            frame.width = el.videoWidth
            frame.height = el.videoHeight
            pen.drawImage(el, 0, 0)
            // Source: https://github.com/cozmo/jsQR#usage
            const found = jsQR(pen.getImageData(0, 0, frame.width, frame.height).data, frame.width, frame.height)
            const pass = found && passIn(found.data)
            if (pass) return onPass(pass)
          }
          await new Promise((resolve) => setTimeout(resolve, 250))
        }
      } catch {
        setOff(true)
      }
    }
    watch()
    return () => {
      stopped = true
      stream?.getTracks().forEach((track) => track.stop())
    }
  }, [onPass])
  return (
    <div className="relative mt-4 aspect-square w-full overflow-hidden rounded-[22px] bg-[#35322E] md:aspect-[4/3]">
      <video ref={video} muted playsInline aria-label="Camera" className="h-full w-full object-cover" />
      <svg width="190" height="190" viewBox="0 0 176 176" fill="none" stroke="#fff" strokeWidth="3.5" strokeLinecap="round" aria-hidden="true"
        className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2">
        <path d="M2 34V14A12 12 0 0114 2h20M142 2h20a12 12 0 0112 12v20M174 142v20a12 12 0 01-12 12h-20M34 174H14A12 12 0 012 162v-20" />
      </svg>
      {off && <p className="absolute inset-x-0 bottom-4 m-0 text-center text-[14px] text-white/80">Camera off</p>}
    </div>
  )
}

const Title = ({ back, children }: { back?: string; children: string }) => (
  <div className="flex items-center gap-3">
    {back && <BackBtn to={back} />}
    <h1 className="flex-1 font-display text-[30px] font-bold leading-9 tracking-[-0.02em]">{children}</h1>
  </div>
)

export function ScanScreen() {
  const { id = '', bag = '' } = useParams()
  const [params] = useSearchParams()
  const qc = useQueryClient()
  const expected: Scanned['kind'] = bag ? 'bag' : 'deal'
  const [target, setTarget] = useState({ kind: expected, id: bag || id })
  const [typing, setTyping] = useState(false)
  const sent = useRef(false)
  const detail = useDeal(target.kind === 'deal' ? target.id : '')
  const bagInfo = useQuery({ queryKey: ['bag', target.id], queryFn: () => api.bag(target.id), enabled: target.kind === 'bag' })
  const { mutate, isSuccess, isPending, isError, error } = useMutation({
    mutationFn: async (pass: Scanned) => { if (pass.kind === 'bag') await api.collectBag(pass.id, pass.code); else await api.scan(pass.id, pass.code) },
    onSuccess: () => qc.invalidateQueries(),
  })
  const send = useCallback((pass: Scanned) => {
    if (sent.current) return
    sent.current = true
    setTarget({ kind: pass.kind, id: pass.id })
    mutate(pass, { onError: () => { sent.current = false } })
  }, [mutate])

  const linked = params.get('code') ?? ''
  useEffect(() => {
    if (/^\d{4}$/.test(linked)) send({ kind: expected, id: bag || id, code: linked })
  }, [linked, bag, id, expected, send])

  const deal = target.kind === 'deal' ? detail.data : undefined
  const b = target.kind === 'bag' ? bagInfo.data : undefined
  if (isSuccess && (deal || b)) {
    return (
      <Panes footer={<div className="grid"><Btn kind="sec" to="/home">Home</Btn></div>} narrow>
        <div className="flex items-center justify-between">
          <Title>Handover</Title>
          <Status step={5} word="Done" />
        </div>
        <p className="m-0 mt-7 font-display text-[52px] font-bold leading-none tracking-[-0.02em]">{euro(deal ? deal.price_cents : b!.price_cents)}</p>
        <p className="m-0 mt-2 text-[15px] font-medium text-mute">{(deal ? deal.price_cents : b!.price_cents) ? 'Paid' : 'Given'}</p>
        {deal && <div className="mt-7"><Thing deal={deal} /></div>}
        <Group className="mt-3">
          {deal ? <Row label="To" value={deal.other.name} /> : <Row label="Item" value={b!.title} />}
          <Row label="Collected" value={dayTime(deal?.completed_at ?? new Date().toISOString())} />
        </Group>
      </Panes>
    )
  }
  const back = target.kind === 'bag' ? `/bag/${target.id}` : `/deals/${target.id}`
  return (
    <Panes narrow footer={!typing && <div className="grid"><Btn kind="txt" onClick={() => setTyping(true)}>Enter the code</Btn></div>}>
      <Title back={back}>Scan</Title>
      {!typing && <Camera onPass={send} />}
      {typing && <CodeForm busy={isPending} onCode={(code) => send({ kind: target.kind, id: target.id, code })} />}
      {isError && <div className="mt-3"><Problem error={error} /></div>}
      {detail.isError && <div className="mt-3"><Problem error={detail.error} /></div>}
      {deal && (
        <Card className="mt-3 px-4 pb-1">
          <div className="pt-px"><Thing deal={deal} /></div>
          <div className="-mx-4 mt-3">
            <Row label="To" value={deal.other.name} />
            <Row label="Price" value={euro(deal.price_cents)} />
          </div>
        </Card>
      )}
      {b && (
        <Card className="mt-3">
          <Row label="Item" value={b.title} />
          <Row label="Price" value={euro(b.price_cents)} />
        </Card>
      )}
    </Panes>
  )
}
