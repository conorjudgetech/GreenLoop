import { expect, login, mode, modes, report, signIn, test } from './app'
import { payOnStripe } from './stripe'

const OWNER = 'bakery@greenloop.example'

test('an owner removes the saved card and adds one again', async ({ app, request }) => {
  const m = await modes(request)
  const stripe = m.payments === 'stripe'
  const owner = await app.open('The owner, Oxlip Bakery')
  const card = owner.locator('div').filter({ has: owner.getByText('Card', { exact: true }) }).last()
  let outcome = 'Not removed'

  try {
    await app.step('The owner removes the saved card', async () => {
      await signIn(owner, OWNER)
      await owner.goto('/settings')
      await expect(card).toContainText('Visa 4242')
      await card.getByRole('button', { name: 'Remove' }).click()
      await owner.getByRole('alertdialog').getByRole('button', { name: 'Remove' }).click()
      await expect(card.getByRole('button', { name: 'Add' })).toBeVisible()
    })
    outcome = 'Removed'

    await app.step(stripe ? 'The owner adds a card on Stripe\'s page' : 'The owner adds a card', async () => {
      await card.getByRole('button', { name: 'Add' }).click()
      if (stripe) await payOnStripe(owner, OWNER)
      await expect(owner).toHaveURL(/\/settings/)
      await expect(card).toContainText('Visa 4242', { timeout: 30_000 })
      const me = await (await request.get('/api/me', { headers: await login(request, OWNER) })).json()
      expect([me.card_brand, me.card_last4]).toEqual(['visa', '4242'])
    })
    outcome += ' and added again'
  } finally {
    report(`Card: ${mode(m)}. ${outcome}.`)
  }
})
