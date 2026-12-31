import { amount, api, ApiError, originLine, token } from './api'

const reply = (status: number, body?: unknown) =>
  vi.fn().mockResolvedValue({ status, ok: status < 400, json: async () => body })

afterEach(() => { vi.unstubAllGlobals(); localStorage.clear() })

describe('api client', () => {
  it('sends the bearer token and parses JSON', async () => {
    token.set('abc')
    const f = reply(200, { id: '1', name: 'Áine' })
    vi.stubGlobal('fetch', f)
    expect((await api.me()).name).toBe('Áine')
    expect(f).toHaveBeenCalledWith('/api/me', expect.objectContaining({ headers: { Authorization: 'Bearer abc' } }))
  })
  it('turns the error envelope into an ApiError', async () => {
    vi.stubGlobal('fetch', reply(422, { error: { code: 'wrong_code', message: 'That code is not right.' } }))
    await expect(api.scan('d1', '0000')).rejects.toMatchObject({ code: 'wrong_code', status: 422, message: 'That code is not right.' })
  })
  it('clears the token and signals sign out on 401', async () => {
    token.set('old')
    const seen = vi.fn()
    window.addEventListener('gl-signed-out', seen)
    vi.stubGlobal('fetch', reply(401, { error: { code: 'unauthorised', message: 'Sign in again.' } }))
    await expect(api.today()).rejects.toBeInstanceOf(ApiError)
    expect(token.get()).toBeNull()
    expect(seen).toHaveBeenCalled()
  })
  it('downloads the export with the token and names it from the response', async () => {
    token.set('abc')
    const blob = new Blob(['Date,Item\n'], { type: 'text/csv' })
    const headers = new Headers({ 'Content-Disposition': 'attachment; filename="greenloop-activity-2026.csv"' })
    const f = vi.fn().mockResolvedValue({ ok: true, status: 200, headers, blob: async () => blob })
    vi.stubGlobal('fetch', f)
    expect(await api.exportImpact('year')).toEqual({ name: 'greenloop-activity-2026.csv', blob })
    expect(f).toHaveBeenCalledWith('/api/impact/export?period=year', { headers: { Authorization: 'Bearer abc' } })
  })
  it('handles 204 with no body', async () => {
    vi.stubGlobal('fetch', reply(204))
    await expect(api.deleteWant('w1')).resolves.toBeUndefined()
  })
})

describe('where a listing came from', () => {
  it('is said exactly for each kind', () => {
    expect(originLine({ kind: 'bin', name: 'Bin 1' })).toBe('From Bin 1, Raspberry Pi')
    expect(originLine({ kind: 'assistant', name: 'Pocket Helper' })).toBe('From Pocket Helper, over MCP')
    expect(originLine({ kind: 'assistant', name: 'Assistant' })).toBe('From an assistant, over MCP')
    expect(originLine({ kind: 'photo', name: '' })).toBe('From your photo')
    expect(originLine({ kind: 'words', name: '' })).toBe('From your words')
    expect(originLine({ kind: 'till', name: '' })).toBe('From the till, Square')
    expect(originLine({ kind: 'form', name: '' })).toBe('')
  })
})

describe('an amount', () => {
  it('names a bag once when it is counted in bags', () => {
    expect(amount(1, { unit: 'bags', title: 'Croissant bag' })).toBe('1 croissant bag')
    expect(amount(4, { unit: 'bags', title: 'Croissant bag' })).toBe('4 croissant bags')
    expect(amount(3, { unit: 'bags', title: 'Sawdust' })).toBe('3 bags of sawdust')
    expect(amount(1, { unit: 'bags', title: 'Sawdust' })).toBe('1 bag of sawdust')
  })
  it('leaves the number off one of a thing named in the plural', () => {
    expect(amount(1, { unit: 'pieces', title: 'Broken pallets', quantity: 1 })).toBe('broken pallets')
    expect(amount(1, { unit: 'pieces', title: 'Serving boards', quantity: 8 })).toBe('1 serving boards')
    expect(amount(1, { unit: 'pieces', title: 'Oak table', quantity: 1 })).toBe('1 oak table')
    expect(amount(1, { unit: 'pieces', title: 'Stained glass', quantity: 1 })).toBe('1 stained glass')
    expect(amount(3, { unit: 'pieces', title: 'A4 paper pads' })).toBe('3 A4 paper pads')
  })
  it('says the unit for a weight and leaves it out for pieces', () => {
    expect(amount(2, { unit: 'kg', title: 'Spent coffee grounds' })).toBe('2 kg spent coffee grounds')
    expect(amount(8, { unit: 'pieces', title: 'Serving boards' })).toBe('8 serving boards')
  })
})
