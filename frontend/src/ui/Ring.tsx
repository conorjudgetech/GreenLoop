// See also: https://developer.mozilla.org/en-US/docs/Web/SVG/Reference/Attribute/stroke-dasharray
const SEG = 11.3
const GAP = 2.523

export function Ring({ step, size = 28 }: { step: number; size?: number }) {
  const done = Math.max(0, Math.min(5, step))
  const dash = done === 5 ? '69.115 0' : `${`${SEG} ${GAP} `.repeat(Math.max(0, done - 1))}${SEG} 100`
  return (
    <svg width={size} height={size} viewBox="0 0 28 28" role="img" aria-label={`${done} of 5 steps done`} className="flex-none">
      <g transform="rotate(-90 14 14)" fill="none" strokeWidth="4">
        <circle cx="14" cy="14" r="11" stroke="#D8D3CA" strokeDasharray={`${SEG} ${GAP}`} />
        {done > 0 && <circle data-testid="ring-fill" cx="14" cy="14" r="11" stroke="#1F4D3A" strokeDasharray={dash} />}
      </g>
    </svg>
  )
}

const PIECES = [0, 1, 2, 3, 4]

export function Working({ size = 22, tone = 'paper' }: { size?: number; tone?: 'paper' | 'ink' }) {
  const track = tone === 'ink' ? 'rgba(255,255,255,.3)' : '#D8D3CA'
  const fill = tone === 'ink' ? '#FFFFFF' : '#1F4D3A'
  return (
    <svg width={size} height={size} viewBox="0 0 28 28" role="img" aria-label="Working" className="gl-working flex-none">
      <g transform="rotate(-90 14 14)" fill="none" strokeWidth="4">
        <circle cx="14" cy="14" r="11" stroke={track} strokeDasharray={`${SEG} ${GAP}`} />
        {PIECES.map((i) => (
          <circle key={i} cx="14" cy="14" r="11" stroke={fill} strokeDasharray={`${SEG} 100`} strokeDashoffset={-(SEG + GAP) * i}
            style={{ animationDelay: `${i * 180}ms` }} />
        ))}
      </g>
    </svg>
  )
}
