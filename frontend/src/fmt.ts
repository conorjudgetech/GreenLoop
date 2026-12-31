const DUBLIN = 'Europe/Dublin'

export const euro = (cents: number) => (cents === 0 ? 'Free' : `€${cents % 100 === 0 ? cents / 100 : (cents / 100).toFixed(2)}`)
export const sum = (cents: number) => (cents === 0 ? '€0' : euro(cents))
export const hm = (iso: string) => new Date(iso).toLocaleTimeString('en-IE', { hour: '2-digit', minute: '2-digit', hour12: false, timeZone: DUBLIN })
export const weekday = (iso: string, long = false) => new Date(iso).toLocaleDateString('en-IE', { weekday: long ? 'long' : 'short', timeZone: DUBLIN })
const dublinDay = (d: Date) => d.toLocaleDateString('en-IE', { timeZone: DUBLIN })
export const day = (iso: string) => (dublinDay(new Date(iso)) === dublinDay(new Date()) ? 'Today' : weekday(iso))
export const dayTime = (iso: string) => `${day(iso)} ${hm(iso)}`
export const span = (from: string, to: string) => `${day(from)} ${hm(from)} to ${hm(to)}`
export function ago(iso: string) {
  const then = new Date(iso)
  const now = new Date()
  if (then.toDateString() === now.toDateString()) return hm(iso)
  if (Math.abs(now.getTime() - then.getTime()) < 6 * 864e5) return weekday(iso)
  return then.toLocaleDateString('en-IE', { day: 'numeric', month: 'short', timeZone: DUBLIN })
}
export const cap = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)
export const initial = (name: string) => name.trim().charAt(0).toUpperCase()

export const ONE: Record<string, string> = { kg: 'kg', litres: 'litre', boxes: 'box', bags: 'bag', trays: 'tray', crates: 'crate' }
export const units = (quantity: number, unit: string) => (quantity === 1 && ONE[unit]) || unit
export const count = (quantity: number, unit: string) => (unit === 'pieces' ? String(quantity) : `${quantity} ${units(quantity, unit)}`)
export const until = (from: string, to: string) =>
  `${day(from) === 'Today' ? 'Today' : new Date(from).toLocaleDateString('en-IE', { weekday: 'long', timeZone: DUBLIN })} until ${hm(to)}`
export function when(iso: string) {
  return `${day(iso) === 'Today' ? 'Today' : weekday(iso, true)} at ${hm(iso)}`
}
