import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { amount, api, unitPrice, type Kind } from '../api'
import { LoopMap } from '../ui/Map'
import { Loading } from '../ui/Bits'
import { Panes } from '../ui/Shell'
import { BackBtn, Clear, Face, Group, Label, Problem, Row, Thumb } from '../ui/kit'
import { SHORT } from './Browse'

export const KINDS: Record<Kind, string> = { business: 'Business', charity: 'Organisation', individual: 'Individual' }
// See also: https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/Date/toLocaleDateString#using_options
const month = (iso: string) => new Date(iso).toLocaleDateString('en-IE', { month: 'long', year: 'numeric', timeZone: 'Europe/Dublin' })

export function BusinessScreen() {
  const { id = '' } = useParams()
  const found = useQuery({ queryKey: ['business', id], queryFn: () => api.business(id) })
  const loop = useQuery({ queryKey: ['loop'], queryFn: api.loop })
  const b = found.data
  const map = <LoopMap loop={loop.data} focus={id} />
  if (!b) return <Panes map={map}>{found.isError ? <><BackBtn to="/browse" /><div className="mt-3"><Problem error={found.error} /></div></> : <Loading />}</Panes>
  return (
    <Panes map={map}>
      <BackBtn to="/browse" />
      <div className="mt-4 flex items-center gap-3.5">
        <Face name={b.name} url={b.face_url} size={64} />
        <div className="min-w-0">
          <h1 className="truncate text-[22px] font-bold leading-7 tracking-[-0.01em]">{b.name}</h1>
          <span className="block text-[15px] font-medium leading-5 text-mute">{KINDS[b.kind] ?? KINDS.business}, {b.area}</span>
        </div>
      </div>
      <Group className="mt-4">
        <Row label="Member since" value={month(b.member_since)} />
        <Row label="Handovers with you" value={b.with_you} />
        <Row label="Handovers in total" value={b.handovers} />
        <Row label="Open requests" value={b.requests} />
      </Group>
      <Label count={b.listings.length}>Listings</Label>
      {b.listings.length === 0 && <Clear>None listed</Clear>}
      <ul className="m-0 flex list-none flex-col gap-1 p-0">
        {b.listings.map((l) => (
          <li key={l.id}>
            <Link to={`/browse/${l.id}`} className="-mx-2 grid grid-cols-[84px_minmax(0,1fr)_auto] items-center gap-3 rounded-2xl p-2 text-ink no-underline">
              <Thumb title={l.title} photo={l.photo_url} category={l.category} className="h-[60px] w-[84px] rounded-xl" />
              <span className="min-w-0">
                <span className="block truncate text-[18px] font-medium leading-6 first-letter:uppercase">{amount(l.quantity, l)}</span>
                <span className="block truncate text-[16px] leading-[22px] text-mute">{SHORT[l.category] ?? SHORT.other}</span>
              </span>
              <span className="text-[17px] font-semibold">{unitPrice(l)}</span>
            </Link>
          </li>
        ))}
      </ul>
      <div className="h-6" />
    </Panes>
  )
}
