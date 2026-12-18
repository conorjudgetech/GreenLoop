import { expect, test } from '@playwright/test'
import { login, signIn } from '../checks/app'

test.use({ viewport: { width: 1920, height: 1080 } })

test('Delivery quotes a Gophr courier, offers no booking before the card is held and lists the other couriers, each a link to its own site', async ({ page, request }) => {
  const headers = await login(request, 'deli@greenloop.example')
  const listings: { id: string; title: string }[] = await (await request.get('/api/listings?q=offcuts', { headers })).json()
  const offcuts = listings.find((l) => l.title === 'Timber offcuts')!
  const deal = await (await request.post(`/api/listings/${offcuts.id}/reserve`, { headers, data: {} })).json()

  await signIn(page, 'deli@greenloop.example')
  await page.goto(`/deals/${deal.id}`)
  const handover = page.getByRole('radiogroup', { name: 'Handover' })
  await expect(handover.getByRole('radio', { name: 'Collect' })).toHaveAttribute('aria-checked', 'true')
  const saved = page.waitForResponse((r) => r.url().endsWith(`/deals/${deal.id}/handover`))
  await handover.getByRole('radio', { name: 'Delivery' }).click()
  expect((await saved).ok()).toBeTruthy()
  const gophr = page.getByRole('listitem').filter({ hasText: 'Gophr' })
  await expect(gophr).toContainText('€')
  await expect(gophr.getByRole('button', { name: 'Book' })).toHaveCount(0)
  for (const courier of ['Wheels We Deliver', 'An Post', 'DPD']) {
    await expect(page.getByRole('link', { name: `Book ${courier}` })).toHaveAttribute('href', /^https:\/\//)
  }
  const after = await (await request.get(`/api/deals/${deal.id}`, { headers })).json()
  expect(after.handover).toBe('delivery')
})
