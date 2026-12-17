import { render, screen } from '@testing-library/react'
import { Ring } from './Ring'

describe('Ring', () => {
  it('describes progress for screen readers', () => {
    render(<Ring step={3} />)
    expect(screen.getByRole('img', { name: '3 of 5 steps done' })).toBeInTheDocument()
  })
  it('draws three segments at step 3', () => {
    render(<Ring step={3} />)
    expect(screen.getByTestId('ring-fill')).toHaveAttribute('stroke-dasharray', '11.3 2.523 11.3 2.523 11.3 100')
  })
  it('closes the ring at step 5', () => {
    render(<Ring step={5} />)
    expect(screen.getByTestId('ring-fill')).toHaveAttribute('stroke-dasharray', '69.115 0')
  })
  it('draws no progress at step 0', () => {
    render(<Ring step={0} />)
    expect(screen.queryByTestId('ring-fill')).toBeNull()
  })
})
