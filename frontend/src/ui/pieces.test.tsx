import { render } from '@testing-library/react'
import { Pieces } from './Map'

const line = (step: number, amber = false) => render(<svg><Pieces d="M0 0L100 0" step={step} amber={amber} width={4} /></svg>).container

describe('a deal line', () => {
  it('is five equal pieces whatever its length, with the steps passed filled in', () => {
    const drawn = line(3)
    const [track] = drawn.querySelectorAll('path')
    expect(track).toHaveAttribute('pathLength', '100')
    expect(track).toHaveAttribute('stroke-dasharray', '16.8 4')
    expect(drawn.querySelector('[data-testid="filled"]')).toHaveAttribute('stroke-dasharray', '16.8 4 16.8 4 16.8 200')
    expect(drawn.querySelector('[data-testid="waiting"]')).toBeNull()
  })

  it('shows the step waiting on you in amber, right after the last one passed', () => {
    const waiting = line(3, true).querySelector('[data-testid="waiting"]')
    expect(waiting).toHaveAttribute('stroke', '#C8891B')
    expect(waiting).toHaveAttribute('stroke-dashoffset', String(-(16.8 + 4) * 3))
  })
})
