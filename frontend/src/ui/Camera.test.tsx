import { createRef } from 'react'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { AgentBar, type BarHandle } from './kit'

const track = { stop: vi.fn() }
const stream = { getTracks: () => [track] }
const getUserMedia = vi.fn()
const picker = vi.spyOn(HTMLInputElement.prototype, 'click').mockImplementation(() => undefined)

function device({ fine = true, touches = 0, camera = true } = {}) {
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: fine && query === '(pointer: fine)', media: query }))
  Object.defineProperty(navigator, 'maxTouchPoints', { value: touches, configurable: true })
  Object.defineProperty(navigator, 'mediaDevices', { value: camera ? { getUserMedia } : undefined, configurable: true })
}

const bar = (onPhoto = vi.fn()) => render(<AgentBar busy={false} onSay={vi.fn()} onPhoto={onPhoto} />)

async function playing() {
  const video = screen.getByLabelText('Camera preview') as HTMLVideoElement
  Object.defineProperty(video, 'videoWidth', { value: 640, configurable: true })
  Object.defineProperty(video, 'videoHeight', { value: 480, configurable: true })
  await waitFor(() => expect(getUserMedia).toHaveBeenCalled())
  fireEvent.playing(video)
}

beforeEach(() => {
  vi.clearAllMocks()
  getUserMedia.mockResolvedValue(stream)
  HTMLCanvasElement.prototype.getContext = vi.fn(() => ({ drawImage: vi.fn() })) as unknown as typeof HTMLCanvasElement.prototype.getContext
  HTMLCanvasElement.prototype.toBlob = vi.fn(function (done: BlobCallback, type?: string) { done(new Blob(['jpeg'], { type })) })
})
afterEach(() => vi.unstubAllGlobals())

describe('the photo button', () => {
  it('opens the device\'s own picker at once on a phone or tablet', async () => {
    device({ fine: false, touches: 5 })
    bar()
    await userEvent.click(screen.getByRole('button', { name: 'Photo' }))
    expect(picker).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
  })
  it('opens the picker at once on a touch screen with a trackpad too', async () => {
    device({ fine: true, touches: 5 })
    bar()
    await userEvent.click(screen.getByRole('button', { name: 'Photo' }))
    expect(picker).toHaveBeenCalledTimes(1)
  })
  it('offers Take photo and Choose file on a computer with a mouse and no touch', async () => {
    device()
    bar()
    const button = screen.getByRole('button', { name: 'Photo' })
    expect(button).toHaveAttribute('aria-haspopup', 'menu')
    await userEvent.click(button)
    const items = screen.getAllByRole('menuitem')
    expect(items.map((item) => item.textContent)).toEqual(['Take photo', 'Choose file'])
    expect(items[0]).toHaveFocus()
    await userEvent.keyboard('{ArrowDown}')
    expect(items[1]).toHaveFocus()
    await userEvent.click(items[1])
    expect(picker).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
  })
  it('closes the menu with Escape and goes back to the button', async () => {
    device()
    bar()
    await userEvent.click(screen.getByRole('button', { name: 'Photo' }))
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Photo' })).toHaveFocus()
  })
  it('keeps the photo handle working by opening the same menu', () => {
    device()
    const handle = createRef<BarHandle>()
    render(<AgentBar ref={handle} busy={false} onSay={vi.fn()} onPhoto={vi.fn()} />)
    act(() => handle.current?.photo())
    expect(screen.getByRole('menu', { name: 'Photo' })).toBeInTheDocument()
  })
})

describe('the camera', () => {
  const open = async () => {
    await userEvent.click(screen.getByRole('button', { name: 'Photo' }))
    await userEvent.click(screen.getByRole('menuitem', { name: 'Take photo' }))
  }
  it('shows the webcam, takes a photo and hands it over as a JPEG like a chosen file', async () => {
    device()
    const onPhoto = vi.fn()
    bar(onPhoto)
    await open()
    expect(screen.getByRole('dialog', { name: 'Camera' })).toBeInTheDocument()
    expect(getUserMedia).toHaveBeenCalledWith({ video: true, audio: false })
    const shutter = screen.getByRole('button', { name: 'Take photo' })
    expect(shutter).toBeDisabled()
    await playing()
    expect(shutter).toBeEnabled()
    expect(shutter).toHaveFocus()
    await userEvent.click(shutter)
    await userEvent.click(screen.getByRole('button', { name: 'Use photo' }))
    const file = onPhoto.mock.calls[0][0] as File
    expect(file).toBeInstanceOf(File)
    expect([file.name, file.type]).toEqual(['photo.jpg', 'image/jpeg'])
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(track.stop).toHaveBeenCalled()
  })
  it('goes back to the live picture to retake', async () => {
    device()
    bar()
    await open()
    await playing()
    await userEvent.click(screen.getByRole('button', { name: 'Take photo' }))
    expect(screen.queryByRole('button', { name: 'Take photo' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Retake' }))
    expect(screen.getByRole('button', { name: 'Take photo' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Use photo' })).not.toBeInTheDocument()
  })
  it('stops the camera when the sheet is closed', async () => {
    device()
    bar()
    await open()
    await playing()
    expect(track.stop).not.toHaveBeenCalled()
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(track.stop).toHaveBeenCalledTimes(1)
    expect(screen.getByRole('button', { name: 'Photo' })).toHaveFocus()
  })
  it('says in one line when the camera is refused and offers Choose file', async () => {
    device()
    getUserMedia.mockRejectedValue(Object.assign(new Error('denied'), { name: 'NotAllowedError' }))
    bar()
    await open()
    expect(await screen.findByRole('alert')).toHaveTextContent('Camera not allowed for this site')
    await userEvent.click(screen.getByRole('button', { name: 'Choose file' }))
    expect(picker).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
  it('says there is no camera when the browser has none', async () => {
    device({ camera: false })
    bar()
    await open()
    expect(screen.getByRole('alert')).toHaveTextContent('No camera found')
    expect(screen.getByRole('button', { name: 'Choose file' })).toBeInTheDocument()
  })
})
