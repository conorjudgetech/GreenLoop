import { useQuery } from '@tanstack/react-query'
import { Navigation } from 'lucide-react'
import { useParams } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import { directions } from '../directions'
import { hm, weekday } from '../fmt'
import { RoundMap } from '../ui/Map'
import { Panes } from '../ui/Shell'
import { BackBtn, Btn, Chip, Clear, Group, Label, Problem, Row } from '../ui/kit'

export function RoundScreen() {
  const { day = '' } = useParams()
  const { me } = useAuth()
  // Source: https://tanstack.com/query/latest/docs/framework/react/guides/polling
  const today = useQuery({ queryKey: ['today'], queryFn: api.today, refetchInterval: 4000 })
  const loop = useQuery({ queryKey: ['loop'], queryFn: api.loop })
  const round = today.data?.collections.find((c) => c.day === day)
  const stops = round?.collect ?? []
  const fresh = stops.some((stop) => stop.new)
  const home = loop.data?.me
  const footer = home && stops.length > 0 && <div className="grid"><Btn href={directions([...stops, home], home)}><Navigation size={18} aria-hidden="true" />Directions</Btn></div>
  return (
    <Panes map={<RoundMap me={home} name={me?.name ?? ''} stops={stops} />} footer={footer}>
      <div className="flex items-center gap-2.5">
        <BackBtn to="/home" />
        <h1 className="text-[22px] font-bold leading-7 tracking-[-0.01em]">{stops[0] ? `${weekday(stops[0].pickup_at, true)} round` : 'Round'}</h1>
      </div>
      {today.isError && <div className="mt-3"><Problem error={today.error} /></div>}
      {today.data && !stops.length && <div className="mt-3"><Clear>None to collect</Clear></div>}
      {round && stops.length > 0 && (
        <>
          <div className="mt-3 flex flex-wrap gap-1.5">
            <Chip green={fresh}>{stops.length} stops</Chip>
            <Chip green={fresh}>{round.kg} kg</Chip>
            <Chip green={fresh}>{round.km} km</Chip>
            <Chip>Starts {hm(stops[0].pickup_at)}</Chip>
          </div>
          <Label>Stops</Label>
          <Group>
            {stops.map((stop, i) => (
              <Row key={stop.deal_id} to={`/deals/${stop.deal_id}`}>
                <span className="grid h-6 w-6 flex-none place-items-center rounded-full bg-tint text-[12px] font-bold text-brand">{i + 1}</span>
                <span className="min-w-0 flex-1 truncate font-semibold">{stop.name}</span>
                {stop.new && <Chip green>New</Chip>}
                <span className="flex-none font-semibold">{stop.weight_kg} kg</span>
              </Row>
            ))}
          </Group>
        </>
      )}
    </Panes>
  )
}
