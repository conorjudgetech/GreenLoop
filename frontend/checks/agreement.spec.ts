import type { Page } from '@playwright/test'
import { expect, login, mode, modes, report, signIn, test } from './app'

const SELLER = 'corner@greenloop.example'
const BUYER = 'deli@greenloop.example'
const QUANTITY = 6
const LIST_EACH = 2000
const FLOOR_PERCENT = 90
const LIMIT_EACH = 1900
const BUDGET = 500_00
const MOVES = ['offer', 'counter', 'accepted']

interface Event { kind: string }

async function saveRule(page: Page, change: () => Promise<void>) {
  const saved = page.waitForResponse((r) => r.url().endsWith('/api/rules') && r.request().method() === 'PUT')
  await change()
  expect((await saved).ok(), 'Saving the rule').toBeTruthy()
}

async function openRules(page: Page) {
  await page.goto('/settings#rules')
  await expect(page.getByLabel('Lowest price')).toBeAttached()
}

test('two agents agree a price inside both owners\' rules and the deal is handed over', async ({ app, request }) => {
  const m = await modes(request)
  const live = m.ai === 'live'
  test.setTimeout(live ? 300_000 : 90_000)
  const seller = await app.open('The seller, Sorrel Coffee')
  const buyer = await app.open('The buyer, Finch and Marrow Deli')

  await app.step('The seller sets a lowest price of 90%', async () => {
    await signIn(seller, SELLER)
    await openRules(seller)
    const lowest = seller.getByLabel('Lowest price')
    if ((await lowest.inputValue()) !== String(FLOOR_PERCENT)) await saveRule(seller, async () => { await lowest.selectOption(String(FLOOR_PERCENT)) })
    const rules = await (await request.get('/api/rules', { headers: await login(request, SELLER) })).json()
    expect(rules.floor_percent).toBe(FLOOR_PERCENT)
  })

  await app.step('The buyer sets a monthly budget', async () => {
    await signIn(buyer, BUYER)
    await openRules(buyer)
    const budget = buyer.getByLabel('Monthly budget')
    const wanted = `€${BUDGET / 100}`
    if ((await budget.inputValue()) !== wanted) {
      await budget.fill(wanted)
      await saveRule(buyer, () => budget.press('Enter'))
    }
    const rules = await (await request.get('/api/rules', { headers: await login(request, BUYER) })).json()
    expect(rules.monthly_budget_cents).toBe(BUDGET)
  })

  await app.step('The seller lists six café chairs at €20 each', async () => {
    await seller.goto('/home')
    const agent = seller.getByLabel('Tell your agent')
    await agent.fill(`${QUANTITY} café chairs`)
    await agent.press('Enter')
    const draft = seller.locator('div.gl-rise').filter({ hasText: 'From your words' })
    await expect(draft.getByLabel('Item')).toHaveCount(1, { timeout: live ? 60_000 : 10_000 })
    await draft.getByLabel('Item').fill('Café chairs')
    await draft.getByLabel('Quantity').fill(String(QUANTITY))
    await draft.getByLabel('Price', { exact: true }).fill(`€${LIST_EACH / 100}`)
    await draft.getByRole('button', { name: 'Approve' }).click()
    await expect(draft).toHaveCount(0, { timeout: live ? 60_000 : 10_000 })
  })

  const started = Date.now()
  let outcome = 'No agreement'
  try {
    const id = await app.step('The buyer asks for chairs in a sentence and the agents agree', async () => {
      await buyer.goto('/home')
      const agent = buyer.getByLabel('Tell your agent')
      await agent.fill(`We need ${QUANTITY} café chairs for the terrace, up to €${LIMIT_EACH / 100} each.`)
      await agent.press('Enter')
      await expect(buyer.getByText('Request', { exact: true })).toBeVisible({ timeout: live ? 60_000 : 10_000 })
      const request = buyer.locator('div.gl-rise').filter({ hasText: 'From your words' })
      await request.getByLabel('Quantity').fill(String(QUANTITY))
      await request.getByLabel(/^Limit/).fill(`€${LIMIT_EACH / 100}`)
      const saved = buyer.waitForResponse((r) => r.url().endsWith('/api/wants') && r.request().method() === 'POST', { timeout: live ? 180_000 : 30_000 })
      await buyer.getByRole('button', { name: 'Save' }).click()
      const want = await (await saved).json()
      expect(want.deal_id, `No agreement. The request was saved as "${want.text}" in ${want.category}`).toBeTruthy()
      return want.deal_id as string
    })
    const seconds = Math.round((Date.now() - started) / 1000)
    const deal = await (await request.get(`/api/deals/${id}`, { headers: await login(request, BUYER) })).json()
    const moves = deal.events.filter((e: Event) => MOVES.includes(e.kind)).length
    const blocked = deal.events.some((e: Event) => e.kind === 'blocked')
    const price = deal.price_cents as number
    const quantity = deal.quantity as number
    outcome = `Agreed €${(price / 100).toFixed(2)} for ${quantity} in ${seconds} s and ${moves} moves. Blocked by the rule check: ${blocked ? 'yes' : 'no'}`

    await app.step('The seller approves', async () => {
      await seller.goto(`/deals/${id}`)
      await seller.getByRole('button', { name: 'Approve' }).click()
      await expect(seller.getByRole('button', { name: 'Approve' })).toHaveCount(0)
    })

    await app.step('The buyer approves and the money is held on its saved card', async () => {
      await buyer.goto(`/deals/${id}`)
      await buyer.getByRole('button', { name: 'Approve' }).click()
      await expect(buyer.getByText('Held', { exact: true })).toBeVisible({ timeout: 30_000 })
    })

    await app.step('The price is inside both owners\' rules', async () => {
      expect(price).toBeGreaterThanOrEqual(Math.ceil((deal.listing.price_cents * quantity * FLOOR_PERCENT) / 100))
      expect(price).toBeLessThanOrEqual(Math.min(LIMIT_EACH * quantity, BUDGET))
      if (!live) expect([quantity, price, moves, blocked]).toEqual([QUANTITY, 10_800, 3, true])
    })

    await app.step('The buyer\'s pass shows four digits and the seller enters them', async () => {
      await buyer.getByRole('link', { name: 'Pass' }).click()
      const digits = buyer.getByText(/^Code \d{4}$/)
      await expect(digits).toBeVisible()
      const code = (await digits.textContent())!.replace('Code ', '').trim()
      await seller.goto(`/scan/${id}`)
      await seller.getByRole('button', { name: 'Enter the code' }).click()
      await seller.getByLabel('Code').fill(code)
      await seller.getByRole('button', { name: 'Done' }).click()
      await expect(seller.getByText('Handover', { exact: true })).toBeVisible()
      await buyer.goto(`/deals/${id}`)
      await expect(buyer.getByText('Paid', { exact: true })).toBeVisible()
    })
  } finally {
    report(`Agreement: ${mode(m)}. ${outcome}.`)
  }
})
