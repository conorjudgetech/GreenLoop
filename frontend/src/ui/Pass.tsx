import { useEffect, useState } from 'react'
import QRCode from 'qrcode'
import { Logo } from './Logo'

export interface PassFields { item: string; from: string; to: string; when: string; price: string; number: string; url: string; code?: string | null; note?: string; used?: boolean }

const spaced = (number: string) => number.replace(/-/g, ' ')

export function PassCard({ item, from, to, when, price, number, url, code, note, used }: PassFields) {
  const [qr, setQr] = useState('')
  useEffect(() => {
    if (!url) return
    const options = { margin: 0, width: 400, color: { dark: '#1F2421', light: '#FFFFFF' } }
    // Source: https://github.com/soldair/node-qrcode#todataurltext-options-cberror-url
    QRCode.toDataURL(new URL(url, window.location.origin).toString(), options).then(setQr)
  }, [url])
  const fact = (label: string, value: string, wide = false) => (
    <div className={`min-w-0 ${wide ? 'col-span-2' : ''}`}>
      <small className="block text-[12px] font-semibold leading-4 text-mute">{label}</small>
      <b className="block text-[15px] font-semibold leading-5">{value}</b>
    </div>
  )
  return (
    <section aria-label="Collection pass" className="mx-auto w-full max-w-[336px] overflow-hidden rounded-[22px] bg-white shadow-[0_1px_2px_rgba(31,36,33,.06),0_18px_40px_-22px_rgba(31,36,33,.45)]">
      <div className="flex h-[60px] items-center justify-between bg-brand px-5">
        <span className="flex items-center gap-2.5 text-white">
          <Logo size={24} color="#FFFFFF" />
          <span className="font-display text-[21px] font-bold leading-7 tracking-[-0.01em]">GreenLoop</span>
        </span>
        <span className="text-[13px] font-semibold leading-[18px] text-[#CFE0D6]">Collection pass</span>
      </div>
      <div className="px-5 pb-3.5 pt-4">
        <small className="block text-[12px] font-semibold leading-4 text-mute">Item</small>
        <h2 className="mt-px font-display text-[24px] font-bold leading-[30px] tracking-[-0.02em] first-letter:uppercase">{item}</h2>
        <div className="mt-3.5 grid grid-cols-2 gap-x-4 gap-y-3">
          {fact('From', from)}
          {fact('For', to)}
          {fact('Collection', when, true)}
          {fact('Price', price, true)}
        </div>
      </div>
      <div className="mx-5 border-t-2 border-dashed border-line" />
      <div className="flex flex-col items-center px-5 py-[18px]">
        {used
          ? <b className="text-[17px] font-semibold leading-[22px] text-brand">Collected</b>
          : qr ? <img src={qr} alt="QR code of the pass" className="block h-[168px] w-[168px]" /> : <div className="h-[168px] w-[168px]" />}
        <b className="mt-3 font-mono text-[17px] font-bold leading-[22px] tracking-[0.12em]">{spaced(number)}</b>
        {!used && code && <small className="mt-1 text-[12px] font-semibold leading-4 text-soft">Code {code}</small>}
        {!used && note && <small className="mt-1 text-[12px] font-medium leading-4 text-mute">{note}</small>}
      </div>
    </section>
  )
}
