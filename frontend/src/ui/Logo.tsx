export function Logo({ size = 26, color = '#1F4D3A' }: { size?: number; color?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 28 28" aria-hidden="true">
      <g transform="rotate(-90 14 14)" fill="none" strokeWidth="4"><circle cx="14" cy="14" r="11" stroke={color} strokeDasharray="11.3 2.523" /></g>
    </svg>
  )
}
