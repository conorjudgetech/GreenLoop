import { render, screen } from '@testing-library/react'
import { PassCard } from './Pass'

const fields = { item: '8 serving boards', from: 'Seán’s Workshop', to: 'Áine’s Café', when: 'Thursday at 16:00', price: '€72', number: 'GL-2801-7K4Q', url: '/scan/d9?code=4821', code: '4821' }

describe('the pass', () => {
  it('reads like a wallet card: the name, the item, who it is from and for, and its number', async () => {
    render(<PassCard {...fields} note="Payment is taken when this is scanned" />)
    const pass = screen.getByRole('region', { name: 'Collection pass' })
    expect(pass).toHaveTextContent('GreenLoop')
    expect(screen.getByRole('heading', { name: '8 serving boards' })).toBeInTheDocument()
    expect(screen.getByText('Seán’s Workshop')).toBeInTheDocument()
    expect(screen.getByText('For').nextSibling).toHaveTextContent('Áine’s Café')
    expect(screen.getByText('GL 2801 7K4Q')).toBeInTheDocument()
    expect(screen.getByText('Code 4821')).toBeInTheDocument()
    expect(screen.getByText('Payment is taken when this is scanned')).toBeInTheDocument()
    expect(await screen.findByAltText('QR code of the pass')).toHaveAttribute('src', expect.stringMatching(/^data:image\/png/))
  })
})
