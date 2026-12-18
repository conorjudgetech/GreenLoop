import { expect, test } from '@playwright/test'
import { signIn } from '../checks/app'

test.use({ viewport: { width: 1920, height: 1080 } })

test('the bin\'s reading becomes a card with its five steps and the owner approves it', async ({ page, request }) => {
  await signIn(page, 'aine@greenloop.example')
  const reading = { business_email: 'aine@greenloop.example', weight_kg: 2.1, item: 'Spent coffee grounds', bin: 'Bin 1' }
  const sent = await request.post('/api/devices/readings', { headers: { 'X-Device-Key': 'e2e-bin' }, data: reading })
  expect(sent.status()).toBe(202)

  const card = page.locator('div.gl-rise').filter({ hasText: '2 kg spent coffee grounds' })
  await expect(card).toContainText("Frank's Mushrooms, Drumcondra", { timeout: 10_000 })
  await expect(card).toContainText('From Bin 1, Raspberry Pi')
  await card.getByRole('button', { name: 'Steps' }).click()
  for (const step of ['Listed', 'Matched', 'Agreed', 'Approved', 'Done']) await expect(card.getByText(step, { exact: true })).toBeVisible()

  await card.getByRole('button', { name: 'Approve' }).click()
  await expect(card).toHaveCount(0)
  await expect(page.getByRole('link', { name: '2 kg spent coffee grounds' })).toBeVisible()
  await expect(page.getByRole('link', { name: "Frank's Mushrooms", exact: true }).first()).toHaveAttribute('href', /^\/businesses\//)
})
