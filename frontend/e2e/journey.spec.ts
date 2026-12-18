import { expect, test } from '@playwright/test'
import { journeyBlocked, report, signIn } from '../checks/app'

test.use({ viewport: { width: 1920, height: 1080 } })

test.beforeEach(async ({ request }) => {
  const reason = process.env.E2E_URL ? await journeyBlocked(request) : ''
  if (reason) report(`Journey: skipped. ${reason}`)
  test.skip(!!reason, reason)
})

test('the boards journey, from a sentence to a scanned handover', async ({ page: aine, browser }) => {
  await signIn(aine, 'aine@greenloop.example')
  const agent = aine.getByLabel('Tell your agent')
  await agent.fill('Need new serving boards')
  await agent.press('Enter')
  const request = aine.locator('div.gl-rise').filter({ hasText: 'From your words' })
  await expect(request.getByText('Request', { exact: true })).toBeVisible()
  await expect(request.getByLabel('Item')).toHaveValue('Serving boards')
  await expect(request.getByLabel('Limit, suggested')).toHaveValue('Up to €10')
  await request.getByRole('button', { name: 'Save' }).click()
  const card = aine.locator('div.gl-rise').filter({ hasText: '8 serving boards' })
  await expect(card).toContainText("Seán's Workshop, The Liberties")
  await expect(card).toContainText('€72')

  await card.getByRole('link', { name: 'Details' }).click()
  await expect(aine).toHaveURL(/\/deals\/[^/]+$/)
  const id = new URL(aine.url()).pathname.split('/')[2]
  await expect(aine.getByText('4 offers, 1 blocked')).toBeVisible()
  await aine.getByText('4 offers, 1 blocked').click()
  await expect(aine.getByText("Blocked by the rules of Seán's Workshop")).toBeVisible()
  await expect(aine.getByRole('listitem').filter({ hasText: 'Accept €9 each' }).last()).toContainText('Agreed')

  const workshop = await (await browser.newContext({ viewport: { width: 1920, height: 1080 } })).newPage()
  await signIn(workshop, 'workshop@greenloop.example')
  const ask = workshop.locator('div.gl-rise').filter({ hasText: '8 serving boards' })
  await ask.getByRole('button', { name: 'Approve' }).click()
  await expect(ask).toHaveCount(0)

  await aine.reload()
  await expect(aine.getByText("Seán's Workshop approved")).toBeVisible()
  await aine.getByRole('button', { name: 'Approve' }).click()
  await expect(aine.getByText('Held', { exact: true })).toBeVisible()
  await aine.getByRole('link', { name: 'Pass' }).click()
  const digits = aine.getByText(/^Code \d{4}$/)
  await expect(digits).toBeVisible()
  const code = (await digits.textContent())!.replace('Code ', '').trim()

  await workshop.goto(`/scan/${id}`)
  await workshop.getByRole('button', { name: 'Enter the code' }).click()
  await workshop.getByLabel('Code').fill(code)
  await workshop.getByRole('button', { name: 'Done' }).click()
  await expect(workshop.getByText('Handover', { exact: true })).toBeVisible()
  await expect(workshop.getByText('Done', { exact: true })).toBeVisible()

  await aine.goto(`/deals/${id}`)
  await expect(aine.getByText('Paid', { exact: true })).toBeVisible()
})
