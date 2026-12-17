import { shrink } from './photo'

const drawn: { width: number; height: number }[] = []

function picture(width: number, height: number) {
  vi.stubGlobal('createImageBitmap', vi.fn(async () => ({ width, height, close: vi.fn() })))
}

function photo(name: string, bytes: number) {
  return new File([new Uint8Array(bytes)], name, { type: 'image/jpeg' })
}

beforeEach(() => {
  drawn.length = 0
  const pen = { fillRect: vi.fn(), drawImage: vi.fn((_: unknown, _x: number, _y: number, width: number, height: number) => drawn.push({ width, height })) }
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(pen as unknown as CanvasRenderingContext2D)
  vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation((done, type) => done(new Blob([new Uint8Array(300_000)], { type })))
})
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks() })

describe('shrink', () => {
  it('scales a large picture to 1600 on its longer side and returns a JPEG with a .jpg name', async () => {
    picture(4032, 3024)
    const out = await shrink(photo('spent-mushroom-compost.png', 5_000_000))
    expect(drawn).toEqual([{ width: 1600, height: 1200 }])
    expect(out.type).toBe('image/jpeg')
    expect(out.name).toBe('spent-mushroom-compost.jpg')
    expect(out.size).toBe(300_000)
  })
  it('returns a small picture untouched', async () => {
    picture(1200, 900)
    const small = photo('crates.jpg', 400_000)
    expect(await shrink(small)).toBe(small)
    expect(drawn).toEqual([])
  })
  it('keeps the shape of a portrait picture', async () => {
    picture(3024, 4032)
    await shrink(photo('pallets.jpg', 4_000_000))
    expect(drawn).toEqual([{ width: 1200, height: 1600 }])
  })
  it('re-encodes a picture over 1 MB at its own size when it is already small enough', async () => {
    picture(1500, 1000)
    const out = await shrink(photo('jars.png', 2_000_000))
    expect(drawn).toEqual([{ width: 1500, height: 1000 }])
    expect(out.name).toBe('jars.jpg')
  })
  it('decodes without the orientation option when the browser refuses it', async () => {
    vi.stubGlobal('createImageBitmap', vi.fn(async (_: Blob, options?: object) => {
      if (options) throw new TypeError('unknown imageOrientation')
      return { width: 4000, height: 3000, close: vi.fn() }
    }))
    await shrink(photo('compost.jpg', 6_000_000))
    expect(drawn).toEqual([{ width: 1600, height: 1200 }])
  })
  it('returns the original file when the picture cannot be decoded', async () => {
    vi.stubGlobal('createImageBitmap', vi.fn(async () => { throw new DOMException('cannot decode', 'InvalidStateError') }))
    const broken = photo('compost.jpg', 9_000_000)
    expect(await shrink(broken)).toBe(broken)
  })
  it('returns the original file when the picture cannot be drawn', async () => {
    picture(4000, 3000)
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation((done) => done(null))
    const original = photo('compost.jpg', 6_000_000)
    expect(await shrink(original)).toBe(original)
  })
})
