import { act, fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { Step } from '../api'
import { AgentBar, Chips, Disclosure, Label, Segment, Steps } from './kit'

const steps: Step[] = [
  { key: 'listed', state: 'done', at: '2026-12-07T10:00:00Z', text: 'Seán’s Workshop, 8 boards at €10', detail: ['Listed by Seán from a photo', 'Oak and ash offcuts, imperfect, €10 each'] },
  { key: 'matched', state: 'done', at: '2026-12-07T11:20:00Z', text: 'Your request, up to €10 each', detail: ['You asked for 8 serving boards'] },
  { key: 'agreed', state: 'done', at: '2026-12-07T11:21:00Z', text: '€9 each', detail: [] },
  { key: 'approved', state: 'current', at: null, text: 'Seán approved', detail: [] },
  { key: 'done', state: 'waiting', at: null, text: '', detail: [] },
]

describe('the five steps', () => {
  it('name each step beside the ring at its stage', () => {
    render(<Steps steps={steps} />)
    expect(screen.getAllByRole('listitem').map((li) => li.querySelector('b')?.textContent)).toEqual(['Listed', 'Matched', 'Agreed', 'Approved', 'Done'])
    expect(screen.getAllByRole('img').map((ring) => ring.getAttribute('aria-label'))).toEqual([1, 2, 3, 4, 5].map((n) => `${n} of 5 steps done`))
  })
  it('say Needs you in amber on the step waiting for the owner', () => {
    render(<Steps steps={steps} needsYou />)
    const needs = screen.getByText('Needs you')
    expect(needs).toHaveClass('text-amber-deep')
    expect(needs.closest('li')).toHaveTextContent('Seán approved Needs you')
  })
  it('open a step to its lines when they are allowed to open', async () => {
    render(<Steps steps={steps} opens agreed={{ label: '4 offers, 1 blocked', body: <p>the offers</p> }} />)
    expect(screen.queryByText('Listed by Seán from a photo')).toBeNull()
    await userEvent.click(screen.getAllByRole('button', { expanded: false })[0])
    expect(screen.getByText('Listed by Seán from a photo')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: '4 offers, 1 blocked' }))
    expect(screen.getByText('the offers')).toBeInTheDocument()
  })
  it('do not open on a card that only shows them', () => {
    render(<Steps steps={steps} />)
    expect(screen.queryByRole('button')).toBeNull()
  })
})

describe('the parts', () => {
  it('count Needs you in amber and other counts in green', () => {
    render(<><Label count={1} amber>Needs you</Label><Label count={2}>Orders</Label></>)
    expect(screen.getByText('1')).toHaveClass('bg-amber-deep')
    expect(screen.getByText('2')).toHaveClass('bg-brand')
  })
  it('switch two ways and say which is chosen', async () => {
    const pick = vi.fn()
    render(<Segment label="Handover" options={[['collect', 'Collect'], ['delivery', 'Delivery']]} value="collect" onChange={pick} />)
    expect(screen.getByRole('radio', { name: 'Collect' })).toHaveAttribute('aria-checked', 'true')
    await userEvent.click(screen.getByRole('radio', { name: 'Delivery' }))
    expect(pick).toHaveBeenCalledWith('delivery')
  })
  it('mark the chosen chip', async () => {
    const pick = vi.fn()
    render(<Chips label="Category" options={['All', 'Wood']} value="All" onChange={pick} />)
    expect(screen.getByRole('button', { name: 'All' })).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(screen.getByRole('button', { name: 'Wood' }))
    expect(pick).toHaveBeenCalledWith('Wood')
  })
  it('open a row to what it holds', async () => {
    render(<Disclosure title="Rules" summary="3 of yours passed"><p>Your budget</p></Disclosure>)
    expect(screen.queryByText('Your budget')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: /Rules/ }))
    expect(screen.getByText('Your budget')).toBeInTheDocument()
  })
})

describe('the agent bar', () => {
  it('sends the words it is told', async () => {
    const say = vi.fn()
    render(<AgentBar busy={false} onSay={say} onPhoto={vi.fn()} />)
    await userEvent.type(screen.getByRole('textbox', { name: 'Tell your agent' }), 'Need new serving boards{Enter}')
    expect(say).toHaveBeenCalledWith('Need new serving boards')
  })
  it('listens in the phone\'s own language, keeps the stop button while words come in and says why it heard nothing', async () => {
    const made: { lang?: string; onresult?: (e: unknown) => void; onerror?: (e: { error: string }) => void; onend?: () => void }[] = []
    class Listen {
      lang = ''
      interimResults = false
      onresult = null
      onerror = null
      onend = null
      constructor() { made.push(this as never) }
      start() {}
      stop() { (this as unknown as { onend: () => void }).onend() }
    }
    vi.stubGlobal('webkitSpeechRecognition', Listen)
    vi.stubGlobal('navigator', { ...navigator, language: 'en-GB' })
    render(<AgentBar busy={false} onSay={vi.fn()} onPhoto={vi.fn()} />)
    await userEvent.click(screen.getByRole('button', { name: 'Speak' }))
    expect(made[0].lang).toBe('en-GB')
    act(() => made[0].onresult!({ results: [[{ transcript: 'Six café chairs' }]] }))
    expect(screen.getByRole('textbox', { name: 'Tell your agent' })).toHaveValue('Six café chairs')
    await userEvent.click(screen.getByRole('button', { name: 'Stop listening' }))
    expect(screen.getByRole('button', { name: 'Send' })).toBeInTheDocument()
    await userEvent.clear(screen.getByRole('textbox', { name: 'Tell your agent' }))
    await userEvent.click(screen.getByRole('button', { name: 'Speak' }))
    act(() => { made[1].onerror!({ error: 'not-allowed' }); made[1].onend!() })
    expect(screen.getByRole('textbox', { name: 'Tell your agent' })).toHaveAttribute('placeholder', 'Allow the microphone in your browser settings or type')
    vi.unstubAllGlobals()
  })
  it('has a camera and a microphone, says what it is for and leaves the photo to the device\'s own picker', () => {
    const photo = vi.fn()
    render(<AgentBar busy={false} onSay={vi.fn()} onPhoto={photo} />)
    expect(screen.getByRole('button', { name: 'Speak' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Bag' })).not.toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: 'Tell your agent' })).toHaveAttribute('placeholder', 'What do you have or need?')
    const picker = screen.getByLabelText('Choose a photo')
    expect(picker).toHaveAttribute('type', 'file')
    const file = new File(['x'], 'pallets.jpg', { type: 'image/jpeg' })
    fireEvent.change(picker, { target: { files: [file] } })
    expect(photo).toHaveBeenCalledWith(file)
  })
})
