import type { Page } from '@playwright/test'
import { expect, mode, modes, report, signIn, test } from './app'

const OWNER = 'bakery@greenloop.example'
const NAME = 'spent-mushroom-compost.jpg'
const LIMIT = 1024 * 1024

async function cameraPhoto(page: Page) {
  const base64 = await page.evaluate(async () => {
    const canvas = document.createElement('canvas')
    canvas.width = 4000
    canvas.height = 3000
    const pen = canvas.getContext('2d')!
    const pixels = pen.createImageData(canvas.width, canvas.height)
    for (let i = 0; i < pixels.data.length; i += 4) {
      const shade = 60 + Math.floor(Math.random() * 40)
      pixels.data.set([shade + 30, shade, Math.floor(shade / 2), 255], i)
    }
    pen.putImageData(pixels, 0, 0)
    const blob = await new Promise<Blob>((done) => canvas.toBlob((b) => done(b!), 'image/jpeg', 0.92))
    const bytes = new Uint8Array(await blob.arrayBuffer())
    let text = ''
    for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000))
    return btoa(text)
  })
  return Buffer.from(base64, 'base64')
}

test('an owner lists spent compost from one large phone photo, which is shrunk before upload', async ({ app, request }) => {
  const m = await modes(request)
  const simulated = m.ai === 'simulated'
  const owner = await app.open('The owner, Oxlip Bakery')
  let outcome = 'No draft'

  try {
    const picture = await app.step('The owner signs in and takes a 4000 by 3000 photo', async () => {
      await signIn(owner, OWNER)
      return cameraPhoto(owner)
    })
    outcome = `Photo ${(picture.length / LIMIT).toFixed(1)} MB, not sent`

    const started = Date.now()
    const sent = await app.step('The owner picks the photo in the agent bar and the upload is under 1 MB', async () => {
      const upload = owner.waitForRequest((r) => r.url().endsWith('/api/listings/draft') && r.method() === 'POST')
      await owner.getByLabel('Choose a photo').setInputFiles({ name: NAME, mimeType: 'image/jpeg', buffer: picture })
      const size = Number((await (await upload).allHeaders())['content-length'] ?? 0)
      expect(size).toBeGreaterThan(0)
      expect(size).toBeLessThan(LIMIT)
      return size
    })
    outcome = `Photo ${(picture.length / LIMIT).toFixed(1)} MB, sent ${Math.round(sent / 1024)} KB`

    await app.step(simulated ? 'A draft of the compost appears with the photo' : 'A draft with a title appears with the photo', async () => {
      const draft = owner.locator('div.gl-rise').filter({ hasText: 'From your photo' }).first()
      await expect(draft).toBeVisible({ timeout: 60_000 })
      const item = draft.getByLabel('Item')
      if (simulated) await expect(item).toHaveValue('Spent mushroom compost')
      else await expect(item).not.toHaveValue('')
      const shown = draft.locator('img[src^="/api/photos/"]')
      await expect(shown).toBeVisible()
      await expect.poll(() => shown.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBe(1600)
    })
    outcome += `, draft in ${Math.round((Date.now() - started) / 1000)} s`

    await app.step('The owner puts the draft aside', async () => {
      const drafts = owner.locator('div.gl-rise').filter({ hasText: 'From your photo' })
      for (let left = await drafts.count(); left > 0; left--) {
        await drafts.first().getByRole('button', { name: 'Not now' }).click()
        await expect(drafts).toHaveCount(left - 1)
      }
    })
  } finally {
    report(`Photo: ${mode(m)}. ${outcome}.`)
  }
})
