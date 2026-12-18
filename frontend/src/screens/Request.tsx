import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate, useParams } from 'react-router-dom'
import { api } from '../api'
import { euro } from '../fmt'
import { LoopMap } from '../ui/Map'
import { Panes } from '../ui/Shell'
import { BackBtn, Btn, Confirm, Group, Problem, Row, Status } from '../ui/kit'
import { SHORT } from './Browse'
import { Loading } from '../ui/Bits'

export function RequestScreen() {
  const { id = '' } = useParams()
  const nav = useNavigate()
  const qc = useQueryClient()
  const wants = useQuery({ queryKey: ['wants'], queryFn: api.wants })
  const loop = useQuery({ queryKey: ['loop'], queryFn: api.loop })
  const [sure, setSure] = useState(false)
  // Source: https://tanstack.com/query/latest/docs/framework/react/guides/invalidations-from-mutations
  const drop = useMutation({ mutationFn: () => api.deleteWant(id), onSuccess: () => { qc.invalidateQueries(); nav('/home') } })
  const want = wants.data?.find((w) => w.id === id)
  const footer = want && <div className="grid"><Btn kind="sec" onClick={() => setSure(true)}>Remove request</Btn></div>
  return (
    <Panes map={<LoopMap loop={loop.data} />} footer={footer}>
      <div className="flex items-center pt-1">
        <BackBtn to="/home" />
        {want && <span className="ml-auto"><Status step={1} word="Open" /></span>}
      </div>
      {wants.isError && <div className="mt-3"><Problem error={wants.error} /></div>}
      {wants.isPending && <Loading />}
      {wants.data && !want && <div className="mt-3"><Problem error={new Error('That request is no longer open.')} /></div>}
      {want && (
        <>
          <h1 className="mt-3 text-[22px] font-bold leading-7 tracking-[-0.01em] first-letter:uppercase">{want.text}</h1>
          <Group className="mt-3">
            <Row label="Quantity" value={want.quantity ?? 'Any'} />
            <Row label="Limit" value={want.max_price_cents ? `Up to ${euro(want.max_price_cents)} each` : 'Free only'} />
            <Row label="Category" value={SHORT[want.category] ?? 'Other'} />
          </Group>
        </>
      )}
      {drop.isError && <div className="mt-3"><Problem error={drop.error} /></div>}
      {sure && <Confirm title="Remove this request?" action="Remove" busy={drop.isPending} onConfirm={() => drop.mutate()} onClose={() => setSure(false)} />}
    </Panes>
  )
}
