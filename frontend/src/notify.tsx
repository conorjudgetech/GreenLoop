import { useEffect, useState } from 'react'
import { api } from './api'
import { ActionRow, Row } from './ui/kit'

type State = 'checking' | 'on' | 'off' | 'blocked' | 'home' | 'none'
const WORDS: Record<State, string> = {
  checking: '',
  on: 'On',
  off: 'Off',
  blocked: 'Blocked in your browser settings',
  home: 'Add GreenLoop to your Home Screen first',
  none: 'Not available in this browser',
}

const supported = () => 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window
const apple = () => /iPhone|iPad/.test(navigator.userAgent)
const first = (): State => (!supported() ? (apple() ? 'home' : 'none') : Notification.permission === 'denied' ? 'blocked' : 'checking')
const key = (text: string) => Uint8Array.from(atob(text.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (text.length % 4)) % 4)), (c) => c.charCodeAt(0))

export function usePush() {
  const [state, setState] = useState<State>(first)
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (first() !== 'checking') return
    navigator.serviceWorker.getRegistration()
      .then((reg) => reg?.pushManager.getSubscription())
      .then((sub) => setState(sub ? 'on' : 'off'), () => setState('off'))
  }, [])
  const turnOn = async () => {
    setBusy(true)
    try {
      if ((await Notification.requestPermission()) !== 'granted') return setState('blocked')
      const reg = await navigator.serviceWorker.register('/sw.js')
      await navigator.serviceWorker.ready
      // Source: https://developer.mozilla.org/en-US/docs/Web/API/PushManager/subscribe
      const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key((await api.pushKey()).key) })
      await api.pushOn(sub.toJSON())
      setState('on')
    } catch {
      setState('off')
    } finally {
      setBusy(false)
    }
  }
  const turnOff = async () => {
    setBusy(true)
    try {
      const sub = await (await navigator.serviceWorker.getRegistration())?.pushManager.getSubscription()
      if (sub) { await api.pushOff(sub.endpoint); await sub.unsubscribe() }
      setState('off')
    } finally {
      setBusy(false)
    }
  }
  return { state, busy, turnOn, turnOff }
}

export function NotificationRows() {
  const { state, busy, turnOn, turnOff } = usePush()
  const [tested, setTested] = useState(false)
  const test = async () => { await api.pushTest(); setTested(true) }
  const act = state === 'off' ? turnOn : state === 'on' ? turnOff : undefined
  return (
    <>
      <Row label="This device">
        <span className="ml-auto min-w-0 truncate text-right text-mute">{WORDS[state]}</span>
        {act && <button type="button" disabled={busy} onClick={act} className="flex-none font-semibold text-brand disabled:text-[#8BA195]">{state === 'on' ? 'Turn off' : 'Turn on'}</button>}
      </Row>
      {state === 'home' && <Row><span className="text-[14px] text-mute">In Safari, tap Share, then Add to Home Screen. Open GreenLoop from there.</span></Row>}
      {state === 'on' && (
        <ActionRow onClick={test} value={tested ? 'Sent' : undefined}>Send a test notification</ActionRow>
      )}
    </>
  )
}
