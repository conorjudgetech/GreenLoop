import type { Page } from '@playwright/test'
import { expect, mode, modes, report, signIn, test } from './app'
import { payOnStripe } from './stripe'

const OWNER = 'roastery@greenloop.example'
const TITLE = 'Roastery bag'

async function onlyTheWebhookPays(page: Page) {
  await page.route('**/api/public/orders/**', (route) => {
    const url = new URL(route.request().url())
    url.searchParams.delete('session_id')
    return route.continue({ url: url.toString() })
  })
}

test('a member of the public orders a bag, gets a pass and the seller hands it over by its code', async ({ app, request }) => {
  const m = await modes(request)
  const stripe = m.payments === 'stripe'
  const owner = await app.open('The owner, Tern Roasters')
  const visitor = await app.open('A member of the public')
  const email = `bag-${Date.now()}@example.com`
  let outcome = 'No code'

  try {
    const bag = await app.step('The owner offers a bag of its own', async () => {
      await signIn(owner, OWNER)
      await owner.getByRole('link', { name: 'New bag' }).click()
      await owner.getByLabel('Contents').fill(TITLE)
      await owner.getByRole('button', { name: 'List' }).click()
      await expect(owner).toHaveURL(/\/bag\/[^/]+$/)
      return new URL(owner.url()).pathname.split('/')[2]
    })

    await app.step('The public list has the new bag', async () => {
      await visitor.goto('/bags')
      await visitor.getByRole('link').filter({ hasText: TITLE }).click()
      await expect(visitor).toHaveURL(new RegExp(`/bags/${bag}$`))
    })

    const started = Date.now()
    const code = await app.step(stripe ? 'The visitor reserves, pays on Stripe and waits for the webhook' : 'The visitor reserves and gets a code', async () => {
      await visitor.getByLabel('Email').fill(email)
      if (stripe) await onlyTheWebhookPays(visitor)
      await visitor.getByRole('button', { name: 'Reserve' }).click()
      if (stripe) await payOnStripe(visitor, email)
      await expect(visitor).toHaveURL(/\/orders\/[^/?]+/)
      const digits = visitor.getByText(/^Code \d{4}$/)
      await expect(digits).toBeVisible({ timeout: stripe ? 60_000 : 10_000 })
      return (await digits.textContent())!.replace('Code ', '').trim()
    })
    outcome = `Code in ${Math.round((Date.now() - started) / 1000)} s`

    await app.step('The owner collects the order by its code', async () => {
      await owner.goto(`/bag/${bag}`)
      await owner.getByRole('link', { name: 'Scan' }).click()
      await owner.getByRole('button', { name: 'Enter the code' }).click()
      await owner.getByLabel('Code').fill(code)
      await owner.getByRole('button', { name: 'Done' }).click()
      await expect(owner.getByRole('heading', { name: 'Handover' })).toBeVisible()
      await owner.goto(`/bag/${bag}`)
      await expect(owner.getByText(email)).toBeVisible()
      await visitor.reload()
      await expect(visitor.getByText('Collected', { exact: true })).toBeVisible()
    })
    outcome += ', collected'
  } finally {
    report(`Bag: ${mode(m)}. ${outcome}.`)
  }
})
