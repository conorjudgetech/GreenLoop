import { expect, test } from '@playwright/test'
import { PASSWORD, signIn } from '../checks/app'

test('the till\'s croissants open as bags, an individual orders one and the café scans the pass', async ({ browser }) => {
  const aine = await (await browser.newContext({ viewport: { width: 1920, height: 1080 } })).newPage()
  const john = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage()

  await signIn(aine, 'aine@greenloop.example')
  await aine.goto('/settings')
  await aine.getByRole('button', { name: 'Check now' }).click()
  await aine.goto('/home')
  const card = aine.locator('div.gl-rise').filter({ hasText: '8 croissants' })
  await expect(card).toContainText('For the public, in 4 bags')
  await expect(card).toContainText('From the till, Square')
  await card.getByRole('button', { name: 'Approve' }).click()
  await expect(card).toHaveCount(0)
  await expect(aine.getByRole('link').filter({ hasText: 'Croissant bag' })).toContainText('0 of 4 ordered')

  await john.goto('/register')
  await john.getByRole('radio', { name: 'Individual' }).click()
  await john.getByLabel('Name').fill('Ciarán Walsh')
  await john.getByLabel('Area').fill('Manor Street, Dublin 7')
  await john.getByLabel('Email').fill(`ciaran-${Date.now()}@example.ie`)
  await john.getByLabel('Password').fill(PASSWORD)
  await john.getByRole('button', { name: 'Create account' }).click()
  await expect(john).toHaveURL(/\/home$/)
  await john.goto('/bags')
  await john.getByRole('link').filter({ hasText: 'Croissant bag' }).click()
  await expect(john.getByText(/^Áine's Café, Stoneybatter, \d/)).toBeVisible()
  await john.getByRole('button', { name: 'Reserve and pay €2' }).click()
  await expect(john).toHaveURL(/\/orders\/[^/?]+/)
  const number = john.getByText(/^GL \w{4} \w{4}$/)
  await expect(number).toBeVisible()

  const token = await john.evaluate(() => localStorage.getItem('gl_token'))
  const today = await (await john.request.get('/api/today', { headers: { Authorization: `Bearer ${token}` } })).json()
  const pass = today.orders[0].pass
  expect(pass.number.replace(/-/g, ' ')).toBe((await number.textContent())!.trim())

  await aine.goto(pass.scan_url)
  await expect(aine.getByText('Done', { exact: true })).toBeVisible()
  await expect(aine.getByText('Croissant bag')).toBeVisible()
  await aine.goto('/home')
  await expect(aine.getByRole('link').filter({ hasText: 'Croissant bag' })).toContainText('1 of 4 collected')
  await john.reload()
  await expect(john.getByText('Collected', { exact: true })).toBeVisible()
  await expect(john.getByAltText('QR code of the pass')).toHaveCount(0)
})
