import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './api'
import { Confirm, Row } from './ui/kit'

// Source: https://developer.mozilla.org/en-US/docs/Web/API/PublicKeyCredential/parseRequestOptionsFromJSON_static
export const passkeysWork = () => 'PublicKeyCredential' in window && typeof PublicKeyCredential.parseRequestOptionsFromJSON === 'function'

export function deviceName(agent = navigator.userAgent, touches = navigator.maxTouchPoints) {
  if (/iPhone/.test(agent)) return 'iPhone'
  if (/iPad/.test(agent) || (/Macintosh/.test(agent) && touches > 1)) return 'iPad'
  if (/Macintosh/.test(agent)) return 'Mac'
  if (/Android/.test(agent)) return 'Android'
  if (/Windows/.test(agent)) return 'Windows'
  return 'Computer'
}

async function fromDevice(request: () => Promise<Credential | null>): Promise<PublicKeyCredentialJSON | null> {
  try {
    const credential = (await request()) as PublicKeyCredential | null
    return credential ? credential.toJSON() : null
  } catch (e) {
    // Source: https://developer.mozilla.org/en-US/docs/Web/API/CredentialsContainer/get#exceptions
    if (e instanceof DOMException && e.name === 'NotAllowedError') return null
    throw e
  }
}

export async function approveDeal(id: string) {
  if (!passkeysWork()) return api.approve(id)
  const ask = await api.dealPasskey(id)
  if (!ask.needed || !ask.options) return api.approve(id)
  const publicKey = PublicKeyCredential.parseRequestOptionsFromJSON(ask.options)
  const answer = await fromDevice(() => navigator.credentials.get({ publicKey }))
  return answer && api.approve(id, answer)
}

async function addPasskey() {
  const publicKey = PublicKeyCredential.parseCreationOptionsFromJSON(await api.startPasskey())
  const credential = await fromDevice(() => navigator.credentials.create({ publicKey }))
  return credential && api.finishPasskey(credential, deviceName())
}

async function removePasskey(id: string) {
  const publicKey = PublicKeyCredential.parseRequestOptionsFromJSON(await api.passkeyRemoval(id))
  const answer = await fromDevice(() => navigator.credentials.get({ publicKey }))
  return answer && api.removePasskey(id, answer)
}

export function PasskeyRow() {
  const qc = useQueryClient()
  const [removing, setRemoving] = useState(false)
  const list = useQuery({ queryKey: ['passkeys'], queryFn: api.passkeys })
  const done = () => { setRemoving(false); qc.invalidateQueries({ queryKey: ['passkeys'] }) }
  const add = useMutation({ mutationFn: addPasskey, onSuccess: done })
  const remove = useMutation({ mutationFn: removePasskey, onSuccess: done })
  const passkey = list.data?.at(-1)
  const error = add.error ?? remove.error
  return (
    <>
      <Row label="Passkey">
        {list.isPending ? null : passkey
          ? <><span className="ml-auto text-mute">{passkey.label}</span>{passkeysWork() && <button type="button" className="font-semibold text-[#B42318]" onClick={() => setRemoving(true)}>Remove</button>}</>
          : passkeysWork()
            ? <button type="button" className="ml-auto font-semibold text-brand" disabled={add.isPending} onClick={() => add.mutate()}>Add</button>
            : <span className="ml-auto text-mute">Unavailable</span>}
      </Row>
      {error && <Row><span role="alert" className="text-[#7A2E17]">{error.message}</span></Row>}
      {removing && passkey && <Confirm title="Remove this passkey?" action="Remove" busy={remove.isPending} onConfirm={() => remove.mutate(passkey.id)} onClose={() => setRemoving(false)} />}
    </>
  )
}
