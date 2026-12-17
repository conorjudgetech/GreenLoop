import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { Camera, FolderOpen } from 'lucide-react'
import { QUALITY } from '../photo'
import { Btn, Pair } from './kit'

export const desktop = () => !!window.matchMedia?.('(pointer: fine)').matches && !navigator.maxTouchPoints

export function useEscape(onClose: () => void) {
  useEffect(() => {
    const press = (e: globalThis.KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', press)
    return () => window.removeEventListener('keydown', press)
  }, [onClose])
}

const ITEM = 'flex h-11 w-full items-center gap-2.5 px-4 text-left text-[15px] font-medium text-ink outline-none hover:bg-canvas focus-visible:bg-canvas'

export function PhotoMenu({ onTake, onChoose, onClose }: { onTake: () => void; onChoose: () => void; onClose: () => void }) {
  const box = useRef<HTMLDivElement>(null)
  useEscape(onClose)
  // Source: https://www.w3.org/WAI/ARIA/apg/patterns/menu-button/#keyboardinteraction
  useEffect(() => { box.current?.querySelector<HTMLButtonElement>('[role="menuitem"]')?.focus() }, [])
  // Source: https://www.w3.org/WAI/ARIA/apg/patterns/menubar/#keyboardinteraction
  const move = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
    e.preventDefault()
    const items = [...e.currentTarget.querySelectorAll<HTMLButtonElement>('[role="menuitem"]')]
    const at = items.indexOf(document.activeElement as HTMLButtonElement)
    items[(at + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length].focus()
  }
  return (
    <>
      <button type="button" aria-label="Close" tabIndex={-1} onClick={onClose} className="fixed inset-0 z-20 cursor-default" />
      <div ref={box} role="menu" aria-label="Photo" tabIndex={-1} onKeyDown={move}
        className="gl-rise absolute bottom-[calc(100%+8px)] right-0 z-30 w-[200px] overflow-hidden rounded-2xl bg-white py-1 shadow-card">
        <button type="button" role="menuitem" onClick={onTake} className={ITEM}><Camera size={18} aria-hidden="true" />Take photo</button>
        <button type="button" role="menuitem" onClick={onChoose} className={ITEM}><FolderOpen size={18} aria-hidden="true" />Choose file</button>
      </div>
    </>
  )
}

// Source: https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia#exceptions
const UNSEEN: Record<string, string> = {
  NotAllowedError: 'Camera not allowed for this site',
  NotFoundError: 'No camera found',
  OverconstrainedError: 'No camera found',
  NotReadableError: 'The camera is in use by another app',
}

const stop = (stream: MediaStream) => stream.getTracks().forEach((track) => track.stop())

export function CameraSheet({ onPhoto, onChoose, onClose }: { onPhoto: (file: File) => void; onChoose: () => void; onClose: () => void }) {
  const eye = useRef<HTMLVideoElement>(null)
  const still = useRef<HTMLCanvasElement>(null)
  const shutter = useRef<HTMLButtonElement>(null)
  const [live, setLive] = useState(false)
  const [shot, setShot] = useState(false)
  const [refused, setRefused] = useState('')
  const missing = !navigator.mediaDevices?.getUserMedia
  const problem = missing ? UNSEEN.NotFoundError : refused
  useEscape(onClose)
  useEffect(() => {
    if (missing) return
    let stream: MediaStream | null = null
    let closed = false
    navigator.mediaDevices.getUserMedia({ video: true, audio: false })
      .then((found) => {
        stream = found
        if (closed) return stop(found)
        if (eye.current) eye.current.srcObject = found
      })
      .catch((e: { name?: string }) => setRefused(UNSEEN[e.name ?? ''] ?? 'The camera did not start'))
    return () => {
      closed = true
      if (stream) stop(stream)
    }
  }, [missing])
  useEffect(() => { if (live && !shot) shutter.current?.focus() }, [live, shot])
  const take = () => {
    const video = eye.current
    const canvas = still.current
    if (!video?.videoWidth || !canvas) return
    canvas.width = video.videoWidth
    canvas.height = video.videoHeight
    canvas.getContext('2d')?.drawImage(video, 0, 0, canvas.width, canvas.height)
    setShot(true)
  }
  const use = () => still.current?.toBlob((blob) => {
    if (!blob) return
    onPhoto(new File([blob], 'photo.jpg', { type: 'image/jpeg' }))
    onClose()
  }, 'image/jpeg', QUALITY)
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center md:items-center">
      <button type="button" aria-label="Close" onClick={onClose} className="absolute inset-0 bg-black/30" />
      <div role="dialog" aria-modal="true" aria-label="Camera" className="gl-rise relative w-full rounded-t-[26px] bg-canvas p-4 pb-[max(1rem,env(safe-area-inset-bottom))] md:w-[520px] md:rounded-[26px]">
        {problem ? (
          <>
            <p role="alert" className="m-0 py-3 text-center text-[17px] font-semibold">{problem}</p>
            <div className="grid"><Btn onClick={onChoose}>Choose file</Btn></div>
          </>
        ) : (
          <>
            <div className="aspect-[4/3] overflow-hidden rounded-[18px] bg-ink">
              <video ref={eye} autoPlay playsInline muted aria-label="Camera preview" onPlaying={() => setLive(true)} className={`h-full w-full object-cover ${shot ? 'hidden' : 'block'}`} />
              <canvas ref={still} aria-label="Photo taken" className={`h-full w-full object-cover ${shot ? 'block' : 'hidden'}`} />
            </div>
            {shot ? (
              <div className="mt-4"><Pair><Btn kind="sec" onClick={() => setShot(false)}>Retake</Btn><Btn onClick={use}>Use photo</Btn></Pair></div>
            ) : (
              <div className="mt-4 flex justify-center">
                <button ref={shutter} type="button" aria-label="Take photo" disabled={!live} onClick={take}
                  className="grid h-[68px] w-[68px] place-items-center rounded-full border-[3px] border-ink disabled:opacity-40">
                  <span className="h-[54px] w-[54px] rounded-full bg-ink" />
                </button>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  )
}
