import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { Loop, Place, Stop } from '../api'
import { DUBLIN } from './dublin'
import type { Camera, Streets } from './streets'

type P = [number, number]
type Side = 'l' | 'r' | 't' | 'b'
type Project = (lon: number, lat: number) => P
interface View { w: number; h: number; k: number; xy: Project; still: Project; camera: Camera }

const KX = Math.cos((53.35 * Math.PI) / 180)
const TILE = 512
const GREEN = '#1F4D3A'
const AMBER = '#C8891B'
const f = (n: number) => n.toFixed(1)

function smooth(p: P[], close = false) {
  const n = p.length
  const at = (k: number) => (close ? p[((k % n) + n) % n] : p[Math.max(0, Math.min(n - 1, k))])
  let d = `M${f(p[0][0])} ${f(p[0][1])}`
  for (let k = 0; k < (close ? n : n - 1); k++) {
    const a = at(k - 1), b = at(k), c = at(k + 1), e = at(k + 2)
    d += `C${f(b[0] + (c[0] - a[0]) / 6)} ${f(b[1] + (c[1] - a[1]) / 6)} ${f(c[0] - (e[0] - b[0]) / 6)} ${f(c[1] - (e[1] - b[1]) / 6)} ${f(c[0])} ${f(c[1])}`
  }
  return d + (close ? 'Z' : '')
}

function fit(points: P[], w: number, h: number, padX: number, padY: number): View {
  const xs = points.map(([lon]) => lon * KX)
  const ys = points.map(([, lat]) => lat)
  const cx = (Math.min(...xs) + Math.max(...xs)) / 2
  const cy = (Math.min(...ys) + Math.max(...ys)) / 2
  const wide = Math.max(Math.max(...xs) - Math.min(...xs), 1e-6)
  const tall = Math.max(Math.max(...ys) - Math.min(...ys), 1e-6)
  const scale = Math.max(7000, Math.min((w - 2 * padX) / wide, (h - 2 * padY) / tall, 12500))
  const xy: Project = (lon, lat) => [w / 2 + (lon * KX - cx) * scale, h / 2 + (cy - lat) * scale]
  return { w, h, k: scale / 12286, xy, still: xy, camera: { center: [cx / KX, cy], zoom: Math.log2((scale * KX * 360) / TILE) } }
}

const mercator = (lat: number) => Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360))

function frozen(project: Project, [lon, lat]: P): Project {
  const step = 0.01
  const a = project(lon, lat), b = project(lon + step, lat + step)
  const kx = (b[0] - a[0]) / step, ky = (b[1] - a[1]) / (mercator(lat + step) - mercator(lat))
  return (x, y) => [a[0] + (x - lon) * kx, a[1] + (mercator(y) - mercator(lat)) * ky]
}

function Base({ v, avoid }: { v: View; avoid: P[] }) {
  const line = (a: readonly (readonly [number, number])[]) => a.map(([lon, lat]) => v.xy(lon, lat))
  const size = Math.max(10.5, Math.min(14, 13 * v.k))
  const roads = DUBLIN.roads.map((p, i) => <path key={i} d={smooth(line(p))} />)
  return (
    <svg width={v.w} height={v.h} className="absolute inset-0" aria-hidden="true">
      <rect width={v.w} height={v.h} fill="#F0ECE4" />
      <g fill="#D8E6D0">{DUBLIN.parks.map((p, i) => <path key={i} d={smooth(line(p), true)} />)}</g>
      <g fill="#C6DBE6">{DUBLIN.water.map((p, i) => <path key={i} d={smooth(line(p), true)} />)}</g>
      <g fill="none" stroke="#C6DBE6" strokeLinecap="round">
        <path d={smooth(line(DUBLIN.liffeyW))} strokeWidth={9 * v.k} />
        <path d={smooth(line(DUBLIN.liffeyE))} strokeWidth={17 * v.k} />
        <path d={smooth(line(DUBLIN.mouth))} strokeWidth={34 * v.k} />
        {DUBLIN.thin.map((p, i) => <path key={i} d={smooth(line(p))} strokeWidth={3.2 * v.k} />)}
      </g>
      <g fill="none" stroke="#E0D9CC" strokeWidth={6.5 * v.k} strokeLinecap="round">{roads}</g>
      <g fill="none" stroke="#FBF9F5" strokeLinecap="round">
        <g strokeWidth={4.2 * v.k}>{roads}</g>
        <g strokeWidth={2.4 * v.k}>{DUBLIN.lanes.map((p, i) => <path key={i} d={smooth(line(p))} />)}</g>
      </g>
      {DUBLIN.labels.map(([text, lon, lat, kind]) => {
        const [x, y] = v.xy(lon, lat)
        if (x < 52 || x > v.w - 52 || y < 18 || y > v.h - 12) return null
        if (avoid.some(([ax, ay]) => Math.abs(ax - x) < 140 && Math.abs(ay - y) < 95)) return null
        return (
          <text key={text} x={x} y={y} textAnchor="middle" fontSize={kind === 'a' ? size : size + 1} fontWeight={kind === 'a' ? 500 : 600}
            fontStyle={kind === 'w' ? 'italic' : undefined} fill={kind === 'p' ? '#6C8B69' : kind === 'w' ? '#6890A6' : '#868D88'}>{text}</text>
        )
      })}
    </svg>
  )
}

function MapView({ points, children }: { points: P[]; children: (v: View) => ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  const [{ w, h }, setSize] = useState({ w: 0, h: 0 })
  useEffect(() => {
    const el = ref.current
    if (!el || typeof ResizeObserver === 'undefined') return
    const measure = () => setSize({ w: el.clientWidth, h: el.clientHeight })
    measure()
    const watcher = new ResizeObserver(measure)
    watcher.observe(el)
    return () => watcher.disconnect()
  }, [])
  const key = points.map((p) => p.join(',')).join(';')
  const view = useMemo(() => {
    if (!w || !h || !key) return null
    const fitted = key.split(';').map((pair) => pair.split(',').map(Number) as P)
    return { v: fit(fitted, w, h, Math.min(150, w * 0.26), Math.min(90, h * 0.2)), dots: fitted }
  }, [w, h, key])
  const box = useRef<HTMLDivElement>(null)
  const camera = useRef<Camera | undefined>(undefined)
  useEffect(() => { camera.current = view?.v.camera })
  const sized = !!view
  const [streets, setStreets] = useState<Streets | null>(null)
  useEffect(() => {
    const el = box.current
    if (!sized || !el || !camera.current) return
    let gone = false
    let opened: Streets | null = null
    import('./streets')
      .then(({ openStreets }) => openStreets(el, camera.current!))
      .then((s) => {
        if (gone) return s.stop()
        opened = s
        setStreets(s)
      }, () => undefined)
    return () => {
      gone = true
      opened?.stop()
      setStreets(null)
    }
  }, [sized])
  const [fitted, setFitted] = useState<{ on: Streets; v: View } | null>(null)
  useLayoutEffect(() => {
    if (!view || !streets) return
    let still = view.v.still
    const show = () => setFitted({ on: streets, v: { ...view.v, xy: streets.project, still } })
    const settle = () => {
      still = frozen(streets.project, view.v.camera.center)
      show()
    }
    const stop = streets.watch(show, settle)
    streets.fit(view.v.camera, settle)
    return stop
  }, [view, streets])
  const street = view && fitted?.on === streets ? fitted.v : null
  const v = street ?? view?.v
  return (
    <div ref={ref} className="absolute inset-0 overflow-hidden bg-[#F0ECE4]">
      <div className="absolute inset-0" style={{ visibility: street ? 'visible' : 'hidden' }}>
        <div ref={box} data-testid="streets" className="h-full w-full" />
      </div>
      {view && !street && <Base v={view.v} avoid={view.dots.map(([lon, lat]) => view.v.xy(lon, lat))} />}
      {v && children(v)}
    </div>
  )
}

function Dot({ at, d, bg, border = 'transparent', bw = 0, shadow = true }: { at: P; d: number; bg: string; border?: string; bw?: number; shadow?: boolean }) {
  return (
    <i className="pointer-events-none absolute rounded-full" style={{
      left: at[0] - d / 2 - bw, top: at[1] - d / 2 - bw, width: d + 2 * bw, height: d + 2 * bw, background: bg, border: `${bw}px solid ${border}`,
      boxShadow: shadow ? '0 4px 10px -4px rgba(0,0,0,.45)' : undefined,
    }} />
  )
}

function sideFor(at: P, v: View, name: string, prefer: Side[]): Side {
  const width = name.length * 7.6 + 30
  const across = at[0] - width / 2 > 8 && at[0] + width / 2 < v.w - 8
  const fits: Record<Side, boolean> = {
    r: at[0] + 17 + width < v.w - 8, l: at[0] - 17 - width > 8,
    t: across && at[1] - 70 > 8, b: across && at[1] + 70 < v.h - 8,
  }
  return prefer.find((side) => fits[side]) ?? prefer[0]
}

function Pill({ at, side, name, sub, me, to }: { at: P; side: Side; name: string; sub?: string; me?: boolean; to?: string }) {
  const style = side === 'l' ? { right: `calc(100% - ${at[0] - 17}px)`, top: at[1], transform: 'translateY(-50%)' }
    : side === 'r' ? { left: at[0] + 17, top: at[1], transform: 'translateY(-50%)' }
      : side === 't' ? { left: at[0], top: at[1] - 17, transform: 'translate(-50%,-100%)' }
        : { left: at[0], top: at[1] + 17, transform: 'translateX(-50%)' }
  const look = `absolute whitespace-nowrap rounded-[13px] border px-3 py-1.5 leading-tight shadow-[0_10px_20px_-14px_rgba(0,0,0,.45)] ${me ? 'border-brand bg-brand text-white' : 'border-line bg-white text-ink'}`
  const words = (
    <>
      <b className="block text-[14px]">{name}</b>
      {sub && <span className={`block text-[12.5px] ${me ? 'text-[#CFE0D6]' : 'text-soft'}`}>{sub}</span>}
    </>
  )
  return to
    ? <Link to={to} style={style} className={`${look} no-underline`}>{words}</Link>
    : <div style={style} className={`${look} pointer-events-none`}>{words}</div>
}

function arc(from: P, to: P, r0: number, r1: number) {
  const dx = to[0] - from[0], dy = to[1] - from[1]
  const len = Math.hypot(dx, dy) || 1
  const n: P = [-dy / len, dx / len]
  const c: P = [(from[0] + to[0]) / 2 + n[0] * len * 0.18, (from[1] + to[1]) / 2 + n[1] * len * 0.18]
  const toward = (a: P, r: number): P => {
    const l = Math.hypot(c[0] - a[0], c[1] - a[1]) || 1
    return [a[0] + ((c[0] - a[0]) / l) * r, a[1] + ((c[1] - a[1]) / l) * r]
  }
  const a = toward(from, r0), b = toward(to, r1)
  return {
    d: `M${f(a[0])} ${f(a[1])}Q${f(c[0])} ${f(c[1])} ${f(b[0])} ${f(b[1])}`, end: b,
    deg: (Math.atan2(b[1] - c[1], b[0] - c[0]) * 180) / Math.PI,
    label: [(a[0] + 2 * c[0] + b[0]) / 4 + n[0] * 13, (a[1] + 2 * c[1] + b[1]) / 4 + n[1] * 13 + 4] as P,
    anchor: n[0] < -0.3 ? 'end' as const : n[0] > 0.3 ? 'start' as const : 'middle' as const,
  }
}

const Me = ({ at }: { at: P }) => (
  <>
    <Dot at={at} d={30} bg="rgba(31,77,58,.16)" shadow={false} />
    <Dot at={at} d={18} bg={GREEN} border="#fff" bw={4} />
  </>
)
const Others = ({ v, places }: { v: View; places: Place[] }) => (
  <>{places.map((p, i) => <Dot key={i} at={v.xy(p.lon, p.lat)} d={7} bg="#B9C6BD" border="#F0ECE4" bw={2} shadow={false} />)}</>
)
const BLANK = <div className="absolute inset-0 bg-[#F0ECE4]" />

const PIECE = 16.8
const BREAK = 4

export function Pieces({ d, step, amber, width }: { d: string; step: number; amber: boolean; width: number }) {
  const filled = Math.max(0, Math.min(5, step))
  const upTo = `${`${PIECE} ${BREAK} `.repeat(Math.max(0, filled - 1))}${PIECE} 200`
  return (
    <>
      <path d={d} pathLength={100} fill="none" stroke="#C9C3B8" strokeWidth={width} strokeDasharray={`${PIECE} ${BREAK}`} />
      {filled > 0 && <path data-testid="filled" d={d} pathLength={100} fill="none" stroke={GREEN} strokeWidth={width} strokeDasharray={upTo} />}
      {amber && filled < 5 && (
        <path data-testid="waiting" d={d} pathLength={100} fill="none" stroke={AMBER} strokeWidth={width} strokeDasharray={`${PIECE} 200`} strokeDashoffset={-(PIECE + BREAK) * filled} />
      )}
    </>
  )
}

export function LoopMap({ loop, focus }: { loop?: Loop; focus?: string }) {
  if (!loop) return BLANK
  const places: P[] = [[loop.me.lon, loop.me.lat], ...loop.links.map((l) => [l.lon, l.lat] as P)]
  if (places.length === 1) places.push(...loop.nearby.slice(0, 6).map((p) => [p.lon, p.lat] as P))
  return (
    <MapView points={places}>
      {(v) => {
        const me = v.xy(loop.me.lon, loop.me.lat)
        const links = loop.links.map((l) => {
          const at = v.xy(l.lon, l.lat)
          const colour = l.open.some((o) => o.needs_you) ? AMBER : GREEN
          const dx = at[0] - me[0], dy = at[1] - me[1]
          const prefer: Side[] = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? ['r', 't', 'b', 'l'] : ['l', 't', 'b', 'r']) : dy < 0 ? ['t', 'r', 'l', 'b'] : ['b', 'r', 'l', 't']
          const next = l.open.find((o) => o.needs_you) ?? l.open[0]
          const to = focus === l.id ? undefined : next ? `/deals/${next.deal_id}` : '/impact'
          return { ...l, at, colour, to, side: sideFor(v.still(l.lon, l.lat), v, l.name, prefer), dim: !!focus && focus !== l.id }
        })
        const lean = links.reduce((sum, l) => sum + l.at[0] - me[0], 0)
        const mine = sideFor(v.still(loop.me.lon, loop.me.lat), v, loop.me.name, lean > 0 ? ['l', 'b', 't', 'r'] : ['r', 'b', 't', 'l'])
        return (
          <>
            <svg width={v.w} height={v.h} className="pointer-events-none absolute inset-0" aria-hidden="true">
              {links.map((l) => [['gives', me, l.at, 17, 25] as const, ['gets', l.at, me, 16, 27] as const].map(([way, from, to, r0, r1]) => {
                const open = l.open.filter((o) => o.way === way)
                const lead = open.find((o) => o.needs_you) ?? [...open].sort((x, y) => (y.step ?? 3) - (x.step ?? 3))[0]
                const finished = !lead && !!l.done?.includes(way)
                if (!lead && !finished) return null
                const a = arc(from, to, r0, r1)
                const width = lead?.needs_you || focus === l.id ? 6 : 4
                const head = finished ? GREEN : lead.needs_you ? AMBER : GREEN
                return (
                  <g key={l.id + way} data-testid={`line-${way}`} opacity={l.dim ? 0.3 : finished ? 0.45 : 1}>
                    {finished
                      ? <path d={a.d} fill="none" stroke={GREEN} strokeWidth={width} />
                      : <Pieces d={a.d} step={lead.step ?? 3} amber={lead.needs_you} width={width} />}
                    <path d="M4 0L-10 -7L-10 7Z" fill={head} transform={`translate(${f(a.end[0])} ${f(a.end[1])}) rotate(${f(a.deg)})`} />
                    {(links.length <= 3 || focus === l.id) && l[way][0] && <text x={a.label[0]} y={a.label[1]} textAnchor={a.anchor} fill={GREEN} className="gl-flow">{l[way][0].toLowerCase()}</text>}
                  </g>
                )
              }))}
            </svg>
            <Others v={v} places={loop.nearby} />
            <Me at={me} />
            {links.map((l) => <Dot key={l.id} at={l.at} d={16} bg="#fff" border={l.colour} bw={4} />)}
            <Pill at={me} side={mine} name={loop.me.name} sub="you" me />
            {links.map((l) => !l.dim && <Pill key={l.id} at={l.at} side={l.side} name={l.name} sub={links.length > 4 ? undefined : `${l.distance_km} km`} to={l.to} />)}
            <div className="gl-glass absolute bottom-3 right-3 flex items-center gap-3 rounded-full px-3 py-1.5 text-[12.5px] text-soft">
              <span className="flex items-center gap-1.5"><i className="h-[9px] w-[9px] rounded-full border-[2.5px] border-brand bg-white" />Partner</span>
              <span className="flex items-center gap-1.5"><i className="h-[7px] w-[7px] rounded-full bg-[#B9C6BD]" />Others on GreenLoop</span>
            </div>
          </>
        )
      }}
    </MapView>
  )
}

export function RoundMap({ me, name, stops }: { me?: Place; name: string; stops: Stop[] }) {
  if (!me) return BLANK
  return (
    <MapView points={[[me.lon, me.lat], ...stops.map((s) => [s.lon, s.lat] as P)]}>
      {(v) => {
        const start = v.xy(me.lon, me.lat)
        const at = stops.map((s) => v.xy(s.lon, s.lat))
        return (
          <>
            <svg width={v.w} height={v.h} className="pointer-events-none absolute inset-0" aria-hidden="true">
              {at.length > 0 && <path d={smooth([start, ...at], true)} fill="none" stroke={GREEN} strokeWidth="4" strokeDasharray="2 9" strokeLinecap="round" />}
            </svg>
            <Me at={start} />
            <Pill at={start} side={sideFor(v.still(me.lon, me.lat), v, name, ['t', 'r', 'l', 'b'])} name={name} sub="you" me />
            {stops.map((s, i) => (
              <Link key={s.deal_id} to={`/deals/${s.deal_id}`} aria-label={`Stop ${i + 1}, ${s.name}`} style={{ left: at[i][0] - (s.new ? 15 : 13), top: at[i][1] - (s.new ? 15 : 13) }}
                className={`absolute grid place-items-center rounded-full text-[13px] font-bold no-underline shadow-[0_3px_8px_-3px_rgba(0,0,0,.4)] after:absolute after:-inset-2 ${s.new ? 'h-[30px] w-[30px] border-[2.5px] border-white bg-brand text-white' : 'h-[26px] w-[26px] border-[2.5px] border-brand bg-white text-brand'}`}>{i + 1}</Link>
            ))}
            {stops.map((s, i) => s.new && <Pill key={s.deal_id} at={at[i]} side={sideFor(v.still(s.lon, s.lat), v, s.name, ['l', 'r', 'b', 't'])} name={s.name} sub={`${s.weight_kg} kg, new`} to={`/deals/${s.deal_id}`} />)}
          </>
        )
      }}
    </MapView>
  )
}

export interface Pin extends Place { id: string; label: string }
export interface Box { left: number; top: number; w: number; h: number }
export interface Spot extends Box { moved: boolean }

const PIN_H = 28
const GAP = 4
const SMALL_MAP = 480
const SMALL_REACH = 36
const pinWidth = (label: string) => label.length * 8 + 22
const clash = (a: Box, b: Box) =>
  a.left < b.left + b.w + GAP && b.left < a.left + a.w + GAP && a.top < b.top + b.h + GAP && b.top < a.top + a.h + GAP
const OFFSETS = Array.from({ length: 41 * 41 }, (_, i): P => [(i % 41) * 8 - 160, Math.floor(i / 41) * 8 - 160])
  .sort((a, b) => Math.hypot(a[0], a[1]) - Math.hypot(b[0], b[1]))

export function placePins(points: { at: P; label: string }[], blocked: Box[], w: number, h: number, reach = 160): (Spot | null)[] {
  const taken = [...blocked, ...points.map(({ at }) => ({ left: at[0] - 4, top: at[1] - 4, w: 8, h: 8 }))]
  const inside = (b: Box) => b.left >= 4 && b.top >= 4 && b.left + b.w <= w - 4 && b.top + b.h <= h - 4
  return points.map(({ at, label }, i) => {
    if (at[0] < 0 || at[1] < 0 || at[0] > w || at[1] > h) return null
    const pw = pinWidth(label)
    const free = (b: Box) => inside(b) && taken.every((t, k) => k === blocked.length + i || !clash(b, t))
    const own: Box = { left: at[0] - pw / 2, top: at[1] - 5 - PIN_H, w: pw, h: PIN_H }
    let spot: Spot | null = free(own) ? { ...own, moved: false } : null
    for (const [dx, dy] of spot ? [] : OFFSETS.filter(([x, y]) => Math.hypot(x, y) <= reach)) {
      const b: Box = { left: at[0] + dx - pw / 2, top: at[1] + dy - PIN_H / 2, w: pw, h: PIN_H }
      const clear = at[0] < b.left - 8 || at[0] > b.left + pw + 8 || at[1] < b.top - 8 || at[1] > b.top + PIN_H + 8
      if (clear && free(b)) { spot = { ...b, moved: true }; break }
    }
    if (spot) taken.push(spot)
    return spot
  })
}

const near = (at: P, b: Box): P => [Math.max(b.left, Math.min(at[0], b.left + b.w)), Math.max(b.top, Math.min(at[1], b.top + b.h))]

function pillBox(at: P, side: Side, name: string): Box {
  const w = name.length * 7.6 + 30
  const h = 46
  return side === 'l' ? { left: at[0] - 17 - w, top: at[1] - h / 2, w, h }
    : side === 'r' ? { left: at[0] + 17, top: at[1] - h / 2, w, h }
      : side === 't' ? { left: at[0] - w / 2, top: at[1] - 17 - h, w, h }
        : { left: at[0] - w / 2, top: at[1] + 17, w, h }
}

export function PinMap({ me, name, pins, selected, onSelect }: { me?: Place; name: string; pins: Pin[]; selected?: string; onSelect: (id: string) => void }) {
  if (!me) return BLANK
  return (
    <MapView points={[[me.lon, me.lat], ...pins.map((p) => [p.lon, p.lat] as P)]}>
      {(v) => {
        const start = v.xy(me.lon, me.lat)
        const rest = v.still(me.lon, me.lat)
        const side = sideFor(rest, v, name, ['l', 'r', 'b', 't'])
        const ats = pins.map((p) => v.xy(p.lon, p.lat))
        const rests = pins.map((p) => v.still(p.lon, p.lat))
        const spots = placePins(pins.map((p, i) => ({ at: rests[i], label: p.label })), [pillBox(rest, side, name), { left: rest[0] - 15, top: rest[1] - 15, w: 30, h: 30 }], v.w, v.h, v.w < SMALL_MAP ? SMALL_REACH : undefined)
          .map((spot, i) => spot && { ...spot, left: spot.left + ats[i][0] - rests[i][0], top: spot.top + ats[i][1] - rests[i][1] })
        return (
          <>
            <Me at={start} />
            <Pill at={start} side={side} name={name} sub="you" me />
            <svg width={v.w} height={v.h} className="pointer-events-none absolute inset-0" aria-hidden="true">
              {spots.map((spot, i) => {
                if (!spot?.moved) return null
                const end = near(ats[i], spot)
                return (
                  <g key={pins[i].id}>
                    <line x1={ats[i][0]} y1={ats[i][1]} x2={end[0]} y2={end[1]} stroke="#1F2421" strokeOpacity={0.45} strokeWidth={1.5} />
                    <circle cx={ats[i][0]} cy={ats[i][1]} r={3.5} fill="#1F2421" stroke="#fff" strokeWidth={1.5} />
                  </g>
                )
              })}
            </svg>
            {pins.map((p, i) => {
              const on = p.id === selected
              const spot = spots[i] ?? (on ? { left: ats[i][0] - pinWidth(p.label) / 2, top: ats[i][1] - 5 - PIN_H, w: pinWidth(p.label), h: PIN_H, moved: false } : null)
              if (!spot) {
                return <button key={p.id} type="button" aria-label={p.label} onClick={() => onSelect(p.id)} style={{ left: ats[i][0] - 6, top: ats[i][1] - 6 }}
                  className={`absolute h-3 w-3 rounded-full border-2 border-white shadow-[0_2px_6px_-2px_rgba(0,0,0,.45)] ${on ? 'z-10 bg-ink' : 'bg-[#9AA39D]'}`} />
              }
              return (
                <button key={p.id} type="button" onClick={() => onSelect(p.id)} style={{ left: spot.left, top: spot.top, width: spot.w, height: spot.h }}
                  className={`absolute whitespace-nowrap rounded-xl text-center text-[13px] font-bold leading-[28px] shadow-[0_4px_12px_-4px_rgba(0,0,0,.45)] ${on ? 'z-10 bg-ink text-white' : 'bg-white text-ink'}`}>
                  {p.label}
                  {!spot.moved && <span className={`absolute -bottom-1 left-1/2 h-2 w-2 -translate-x-1/2 rotate-45 rounded-[2px] ${on ? 'bg-ink' : 'bg-white'}`} />}
                </button>
              )
            })}
          </>
        )
      }}
    </MapView>
  )
}
