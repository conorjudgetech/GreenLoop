import { euro } from './fmt'

export type Kind = 'business' | 'charity' | 'individual'
export interface Business { id: string; email: string; name: string; kind: Kind; area: string; address?: string | null; collect_days?: string; collect_at?: string; closes_at?: string | null; phone: string | null; payouts_ready: boolean; card_brand: string | null; card_last4: string | null; face_url?: string | null; person_name?: string; sells_food?: boolean; operator?: boolean }
export interface Daily { day: string; count: number }
export interface ModelRow { call: string; model: string; calls: number; failed: number; input_tokens: number; output_tokens: number; ms: number; usd: number }
export interface AdminPage {
  days: number
  accounts: { businesses: number; organisations: number; individuals: number; active_this_week: number; signups: Daily[] }
  market: { listings_live: number; requests_open: number; deals: Record<string, number>; kg_kept: number }
  agents: { deals: number; moves_per_deal: number; blocked: number }
  models: ModelRow[]
  model_usd: number
  pages: { path: string; views: number }[]
  views: Daily[]
  outbox: { id: string; email: string; subject: string; text: string; status: string; reason: string; at: string }[]
}
export interface Rules {
  floor_percent: number; monthly_budget_cents: number; max_distance_km: number; auto_approve_donations: boolean
  auto_approve_free: boolean; auto_approve_sales?: boolean; auto_list_signals: boolean; bin_full_kg: number
}
export type OriginKind = 'bin' | 'assistant' | 'photo' | 'words' | 'till' | 'form'
export interface Origin { kind: OriginKind; name: string }
export type StepKey = 'listed' | 'matched' | 'agreed' | 'approved' | 'done'
export interface Step { key: StepKey; state: 'done' | 'current' | 'waiting'; at: string | null; text: string; detail: string[] }
export interface Move { who: string; action: string; amount: string; result: string }
export type Handover = 'collect' | 'delivery'
export interface Pass { code: string; scan_url: string; number: string; item: string; from: string; to: string }
export interface RequestDraft { text: string; item: string; category: string; quantity: number | null; limit_cents: number; suggested: boolean }
export interface Seller { id: string; name: string; area: string; face_url?: string | null; handovers?: number; partner?: boolean; lat?: number; lon?: number }
export interface Other { id: string; name: string; area: string; address?: string | null; distance_km: number; handovers: number; partner: boolean; face_url?: string | null }
export interface Listing {
  id: string; seller_id: string; title: string; description: string; category: string; quantity: number
  unit: string; condition: string; weight_kg: number; price_cents: number; suggested_low_cents: number; suggested_high_cents: number
  photo_url: string | null; source: string; status: 'draft' | 'live' | 'agreed' | 'closed' | 'withdrawn'
  created_at: string; published_at: string | null; seller?: Seller; distance_km?: number; origin?: Origin
  brand?: string; condition_reason?: string; price_reason?: string; ai_model?: string
}
export interface PublicListing {
  id: string; title: string; description: string; quantity: number; unit: string; price_cents: number
  photo_url: string | null; category: string; seller: { name: string; area: string }; status: string
}
export interface Wanted { text: string; category: string; quantity: number | null; max_price_cents: number }
export interface Want extends Wanted { id: string; business_id: string }
export type Said = { kind: 'request'; draft: RequestDraft } | { kind: 'listing'; drafts: Listing[] } | { kind: 'reply'; text: string }
export type DealStatus = 'agreed' | 'approved' | 'paid' | 'completed' | 'cancelled' | 'expired'
export type Next = 'approve' | 'pay' | 'show_pass' | 'scan' | 'wait' | 'none'
export interface Deal {
  id: string; listing_id: string; seller_id: string; buyer_id: string; quantity: number; price_cents: number
  pickup_at: string | null; mode: 'agent' | 'manual'; status: DealStatus; seller_approved_at: string | null; weight_kg?: number
  buyer_approved_at: string | null; created_at: string; completed_at: string | null
}
export interface DealCard extends Deal {
  role: 'seller' | 'buyer'
  listing: { id: string; title: string; unit: string; photo_url: string | null; description: string; condition: string; category: string; quantity: number; price_cents: number; origin?: Origin }
  other: Other; needs_you: boolean; next: Next
  steps?: Step[]; offers?: { count: number; blocked: number; moves?: Move[] }; handover?: Handover; limit_cents?: number | null; floor_cents?: number | null; checks?: { name: string; passed: boolean }[]
}
export interface CourierQuote { price_cents: number; currency: string; pickup_eta: string | null; delivery_eta: string | null }
export interface CourierBooking extends CourierQuote { status: 'booked' | 'collected' | 'delivered' | 'cancelled'; tracker_url: string | null; test: boolean }
export interface DealEvent { id: string; deal_id: string; at: string; actor: string; kind: string; text: string; data: Record<string, unknown> }
export type DealDetail = DealCard & { events: DealEvent[] }
export interface BagOffer { title: string; quantity: number; price_cents: number; worth_cents: number; collect_from: string; collect_to: string; photo_url: string | null }
export interface Signal { id: string; source: 'square' | 'sensor'; item: string; quantity: number; unit: string; reason: string; status: string; origin_name?: string; bag?: BagOffer | null }
export interface Stop { deal_id: string; title: string; name: string; other_id?: string; area: string; lat: number; lon: number; weight_kg: number; price_cents: number; pickup_at: string; new: boolean }
export interface CollectionDay { day: string; collect: Stop[]; km: number; kg: number; hand_over: Stop[] }
export interface Progress { deal_id: string; title: string; other: string; other_id?: string; selling: boolean; step: number; waiting: string; price_cents: number; photo_url: string | null }
export interface MyListing { listing_id: string; title: string; quantity: number; unit: string; price_cents: number; photo_url: string | null; category: string; step: number; status: string; at: string }
export interface MyRequest { want_id: string; text: string; category: string; quantity: number | null; max_price_cents: number; matched?: boolean; at: string }
export interface Start { show: boolean; listed: boolean; asked: boolean }
export interface Today {
  needs_you: DealCard[]; collections: CollectionDay[]; suggestions: Signal[]; orders?: BagOrder[]
  in_progress?: Progress[]; listings?: MyListing[]; requests?: MyRequest[]; start?: Start
}
export interface Place { lat: number; lon: number }
export interface LoopLink extends Place {
  id: string; name: string; area: string; distance_km: number; handovers: number; gives: string[]; gets: string[]
  open: { deal_id: string; title: string; status: DealStatus; needs_you: boolean; way?: 'gives' | 'gets'; step?: number }[]; done?: ('gives' | 'gets')[]
}
export interface Loop { me: Place & { id: string; name: string; area: string }; links: LoopLink[]; nearby: Place[] }
export interface Impact {
  completed: number; kg_diverted: number; kg_co2e_avoided: number; euro_reclaimed_cents: number
  donated_count: number; by_month: { month: string; kg: number; euro_cents: number }[]; factor_source: string
  by_item?: { item: string; kg: number; photo_url?: string | null }[]
  partners?: { id?: string | null; name: string; kind: string; face_url: string | null; count: number; area?: string; kg?: number; items?: string[] }[]
  history?: Past[]
}
export type Period = 'month' | 'year' | 'all'
export interface Past { id: string; at: string; item: string; quantity: number; unit: string; partner: string; partner_id?: string | null; role: 'sold' | 'bought' | 'given' | 'received'; price_cents: number; kg: number; photo_url?: string | null }
export interface BusinessPage {
  id: string; name: string; kind: Kind; area: string; face_url: string | null; member_since: string; handovers: number; with_you: number; requests: number
  listings: Pick<Listing, 'id' | 'title' | 'quantity' | 'unit' | 'price_cents' | 'photo_url' | 'category'>[]
}
export interface Connection { id: string; provider: string; status: string; name?: string }
export interface PublicBag {
  id: string; title: string; price_cents: number; worth_cents: number; quantity: number; collect_from: string; collect_to: string
  photo_url: string | null; status: 'open' | 'closed'; left: number; open: boolean; mine?: boolean; distance_km?: number | null; business: { name: string; area: string; address?: string | null; face_url?: string | null }
}
export type OrderStatus = 'reserved' | 'paid' | 'collected' | 'cancelled'
export interface BagOrder { token: string; email: string; status: OrderStatus; code: string | null; paid_at: string | null; collected_at: string | null; bag: PublicBag; pass?: Pass | null }
export interface OrderRow { id: string; bag_id: string; email: string; status: OrderStatus; created_at: string; paid_at: string | null; collected_at: string | null }
export interface Bag {
  id: string; business_id: string; title: string; price_cents: number; worth_cents: number; quantity: number; collect_from: string; collect_to: string
  photo_url: string | null; status: 'open' | 'closed'; reserved: number; left: number; collected: number
}
export interface Passkey { id: string; label: string; created_at: string }
export type NewBag = Pick<Bag, 'title' | 'price_cents' | 'worth_cents' | 'quantity' | 'collect_from' | 'collect_to'>

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) { super(message) }
}

const KEY = 'gl_token'
const stored = (run: () => void) => { try { run(); return true } catch { return false } }
export const token = {
  get: () => { try { return localStorage.getItem(KEY) } catch { return null } },
  set: (t: string) => stored(() => localStorage.setItem(KEY, t)),
  clear: () => stored(() => localStorage.removeItem(KEY)),
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {}
  const t = token.get()
  if (t) headers.Authorization = `Bearer ${t}`
  let payload: BodyInit | undefined
  if (body instanceof FormData) payload = body
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body) }
  let res: Response
  // Source: https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API/Using_Fetch#setting_headers
  try { res = await fetch(`/api${path}`, { method, headers, body: payload }) }
  catch { throw new ApiError(0, 'offline', 'Cannot reach GreenLoop. Check your connection and try again.') }
  if (res.status === 204) return undefined as T
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    const e = data?.error
    if (res.status === 401 && t && !path.startsWith('/auth')) { token.clear(); window.dispatchEvent(new Event('gl-signed-out')) }
    throw new ApiError(res.status, e?.code ?? 'error', e?.message ?? 'Something went wrong. Please try again.')
  }
  return data as T
}
const get = <T>(p: string) => call<T>('GET', p)
async function download(path: string) {
  const t = token.get()
  let res: Response
  try { res = await fetch(`/api${path}`, { headers: t ? { Authorization: `Bearer ${t}` } : {} }) }
  catch { throw new ApiError(0, 'offline', 'Cannot reach GreenLoop. Check your connection and try again.') }
  if (!res.ok) throw new ApiError(res.status, 'error', 'The export did not download. Please try again.')
  // See also: https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Disposition
  const name = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') ?? '')?.[1] ?? 'greenloop-activity.csv'
  return { name, blob: await res.blob() }
}
const send = <T>(m: string, p: string, b?: unknown) => call<T>(m, p, b)
const qs = (o: Record<string, string | boolean | undefined>) => {
  const s = new URLSearchParams()
  for (const [k, v] of Object.entries(o)) if (v) s.set(k, String(v))
  return s.size ? `?${s}` : ''
}

export type Sort = 'nearest' | 'price' | 'newest'
export interface Browse { q?: string; sort?: Sort; free?: boolean; within_km?: number; collect_today?: boolean }
export type Registration = { email: string; password: string; name: string; kind: Kind; address: string; person_name?: string; sells_food?: boolean; identity?: string }
export interface Identity { provider: string; email: string; name: string }
export interface Found { label: string; area: string; lat: number; lon: number }

export const api = {
  register: (b: Registration) => send<{ token: string; business: Business }>('POST', '/auth/register', b),
  login: (b: { email: string; password: string }) => send<{ token: string; business: Business }>('POST', '/auth/login', b),
  providers: () => get<string[]>('/auth/providers'),
  identity: (signed: string) => get<Identity>(`/auth/identity${qs({ with: signed })}`),
  me: () => get<Business>('/me'),
  updateMe: (b: Partial<Pick<Business, 'name' | 'address' | 'collect_days' | 'collect_at' | 'closes_at' | 'phone' | 'person_name' | 'sells_food'>>) => send<Business>('PATCH', '/me', b),
  places: (q: string) => get<Found[]>(`/places${qs({ q })}`),
  pushKey: () => get<{ key: string }>('/push/key'),
  pushOn: (subscription: PushSubscriptionJSON) => send<{ status: string }>('POST', '/push/subscriptions', subscription),
  pushOff: (endpoint: string) => send<{ status: string }>('POST', '/push/subscriptions/removal', { endpoint }),
  pushTest: () => send<{ status: string }>('POST', '/push/test'),
  changeFace: (photo: Blob) => {
    const f = new FormData()
    f.append('photo', photo, (photo as File).name || 'face.jpg')
    return send<Business>('POST', '/me/face', f)
  },
  removeFace: () => send<Business>('DELETE', '/me/face'),
  exportMe: () => get<unknown>('/me/export'),
  deleteMe: () => send<void>('DELETE', '/me'),
  startPayouts: () => send<{ url: string }>('POST', '/payouts/start'),
  startCard: () => send<{ url: string }>('POST', '/card/start'),
  finishCard: (sessionId: string) => send<Pick<Business, 'card_brand' | 'card_last4'>>('POST', '/card/finish', { session_id: sessionId }),
  removeCard: () => send<Pick<Business, 'card_brand' | 'card_last4'>>('DELETE', '/card'),
  passkeys: () => get<Passkey[]>('/passkeys'),
  startPasskey: () => send<PublicKeyCredentialCreationOptionsJSON>('POST', '/passkeys/start'),
  finishPasskey: (credential: PublicKeyCredentialJSON, label: string) => send<Passkey>('POST', '/passkeys/finish', { credential, label }),
  passkeyRemoval: (id: string) => send<PublicKeyCredentialRequestOptionsJSON>('POST', `/passkeys/${id}/removal`),
  removePasskey: (id: string, passkey: PublicKeyCredentialJSON) => send<void>('DELETE', `/passkeys/${id}`, { passkey }),

  draft: (photo?: Blob, text?: string) => {
    const f = new FormData()
    if (photo) f.append('photo', photo, (photo as File).name || 'photo.png')
    if (text) f.append('text', text)
    return send<{ drafts: Listing[] }>('POST', '/listings/draft', f)
  },
  browse: (b: Browse = {}) => get<Listing[]>(`/listings${qs({ q: b.q, sort: b.sort, free: b.free, within_km: b.within_km ? String(b.within_km) : undefined, collect_today: b.collect_today })}`),
  listing: (id: string) => get<Listing>(`/listings/${id}`),
  editListing: (id: string, b: Partial<Pick<Listing, 'title' | 'description' | 'category' | 'quantity' | 'unit' | 'condition' | 'price_cents' | 'brand'>>) => send<Listing>('PATCH', `/listings/${id}`, b),
  publish: (id: string) => send<{ listing: Listing; deals: DealCard[] }>('POST', `/listings/${id}/publish`),
  withdraw: (id: string) => send<Listing>('POST', `/listings/${id}/withdraw`),
  publicListing: (id: string) => get<PublicListing>(`/public/listings/${id}`),

  wants: () => get<Want[]>('/wants'),
  addWant: (b: Wanted) => send<Want & { deal_id?: string }>('POST', '/wants', b),
  say: (text: string) => send<Said>('POST', '/say', { text }),
  loop: () => get<Loop>('/loop'),
  business: (id: string) => get<BusinessPage>(`/businesses/${id}`),
  deleteWant: (id: string) => send<void>('DELETE', `/wants/${id}`),
  rules: () => get<Rules>('/rules'),
  saveRules: (r: Rules) => send<Rules>('PUT', '/rules', r),

  reserve: (id: string, b: { quantity?: number; price_cents?: number; listed?: number } = {}) => send<Deal>('POST', `/listings/${id}/reserve`, b),
  deal: (id: string) => get<DealDetail>(`/deals/${id}`),
  approve: (id: string, passkey?: PublicKeyCredentialJSON) => send<{ deal: DealCard; checkout_url?: string }>('POST', `/deals/${id}/approve`, passkey && { passkey }),
  dealPasskey: (id: string) => send<{ needed: boolean; options?: PublicKeyCredentialRequestOptionsJSON }>('POST', `/deals/${id}/passkey`),
  cancel: (id: string) => send<Deal>('POST', `/deals/${id}/cancel`),
  pass: (id: string) => get<Pass>(`/deals/${id}/pass`),
  handover: (id: string, handover: Handover) => send<DealCard>('POST', `/deals/${id}/handover`, { handover }),
  scan: (id: string, code: string) => send<Deal>('POST', `/deals/${id}/scan`, { code }),
  courierQuote: (id: string) => get<CourierQuote>(`/deals/${id}/courier/quote`),
  courier: (id: string) => get<CourierBooking | null>(`/deals/${id}/courier`),
  bookCourier: (id: string) => send<CourierBooking>('POST', `/deals/${id}/courier`),
  moveCourier: (id: string) => send<CourierBooking>('POST', `/deals/${id}/courier/progress`),
  cancelCourier: (id: string) => send<CourierBooking>('POST', `/deals/${id}/courier/cancel`),

  today: () => get<Today>('/today'),
  connections: () => get<Connection[]>('/connections'),
  startSquare: () => send<{ url: string }>('POST', '/connections/square/start'),
  syncSquare: () => send<Signal[]>('POST', '/connections/square/sync'),
  makeAssistantLink: () => send<{ url: string }>('POST', '/connections/assistant'),
  turnOffAssistant: () => send<void>('DELETE', '/connections/assistant'),
  addDevice: (kind: 'bin' | 'system', name: string) => send<Connection & { key: string }>('POST', '/connections/devices', { kind, name }),
  removeDevice: (id: string) => send<void>('DELETE', `/connections/devices/${id}`),
  listSignal: (id: string) => send<{ drafts: Listing[] }>('POST', `/signals/${id}/list`),
  bagSignal: (id: string) => send<Bag>('POST', `/signals/${id}/bag`),
  impact: (period?: Period) => get<Impact>(`/impact${qs({ period })}`),
  exportImpact: (period: Period) => download(`/impact/export${qs({ period })}`),
  admin: () => get<AdminPage>('/admin'),
  seen: (path: string) => send<void>('POST', '/seen', { path }),

  openBags: () => get<PublicBag[]>('/public/bags'),
  publicBag: (id: string) => get<PublicBag>(`/public/bags/${id}`),
  orderBag: (id: string, email: string) => send<{ order: BagOrder; checkout_url?: string }>('POST', `/public/bags/${id}/orders`, { email }),
  order: (token: string, sessionId?: string) => get<BagOrder>(`/public/orders/${token}${qs({ session_id: sessionId })}`),
  bags: () => get<Bag[]>('/bags'),
  bag: (id: string) => get<Bag & { orders: OrderRow[] }>(`/bags/${id}`),
  newBag: (b: NewBag) => send<Bag>('POST', '/bags', b),
  bagPhoto: (id: string, photo: Blob) => {
    const f = new FormData()
    f.append('photo', photo, (photo as File).name || 'bag.jpg')
    return send<Bag>('POST', `/bags/${id}/photo`, f)
  },
  closeBag: (id: string) => send<Bag>('POST', `/bags/${id}/close`),
  collectBag: (id: string, code: string) => send<OrderRow>('POST', `/bags/${id}/collect`, { code }),
}

const MEASURES = ['kg', 'litres']
const ONE: Record<string, string> = { kg: 'kg', litres: 'litre', boxes: 'box', bags: 'bag', trays: 'tray', crates: 'crate' }
export const perUnit = (unit: string) => (ONE[unit] ? `a ${ONE[unit]}` : 'each')
export const amount = (quantity: number, { unit, title, quantity: whole }: { unit: string; title: string; quantity?: number }) => {
  const name = /^.[a-z]/.test(title) ? title.charAt(0).toLowerCase() + title.slice(1) : title
  if (unit === 'lot') return `${name} (one lot)`
  if (unit === 'bags' && /\bbag$/i.test(name)) return `${quantity} ${name}${quantity === 1 ? '' : 's'}`
  if (unit === 'pieces') return quantity === 1 && whole === 1 && /[^s]s$/.test(name) ? name : `${quantity} ${name}`
  return MEASURES.includes(unit) ? `${quantity} ${unit} ${name}` : `${quantity} ${unit} of ${name}`
}
export function originLine(origin?: Origin) {
  if (!origin) return ''
  if (origin.kind === 'bin') return `From ${origin.name || 'the bin'}, Raspberry Pi`
  if (origin.kind === 'assistant') return `From ${origin.name && origin.name !== 'Assistant' ? origin.name : 'an assistant'}, over MCP`
  if (origin.kind === 'photo') return 'From your photo'
  if (origin.kind === 'words') return 'From your words'
  if (origin.kind === 'till') return 'From the till, Square'
  return ''
}
export const shortName = (name: string) => name.split(/['’]s /)[0].replace(/['’]s$/, '')
export const count = (l: { quantity: number; unit: string }) =>
  l.unit === 'lot' ? 'One lot' : l.unit === 'pieces' ? String(l.quantity) : `${l.quantity} ${l.unit}`
export const unitPrice = (l: { price_cents: number; quantity: number; unit: string }) =>
  l.price_cents === 0 ? 'Free' : `${euro(l.price_cents)} ${l.unit === 'lot' ? 'the lot' : l.quantity > 1 ? perUnit(l.unit) : ''}`.trim()
