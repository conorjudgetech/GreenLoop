import { expect, login, mode, modes, PASSWORD, register, report, test } from './app'

test('a new business adds a passkey, approving without it is refused and approving with it works', async ({ app, request }) => {
  const m = await modes(request)
  const owner = await app.open('The new seller')
  const email = `passkey-${Date.now()}@checks.example`
  let outcome = 'No passkey'

  try {
    const cdp = await owner.context().newCDPSession(owner)
    await cdp.send('WebAuthn.enable')
    // Source: https://chromium.googlesource.com/devtools/devtools-frontend.git/+/HEAD/node_modules/devtools-protocol/pdl/domains/WebAuthn.pdl
    const { authenticatorId } = await cdp.send('WebAuthn.addVirtualAuthenticator', {
      options: { protocol: 'ctap2', transport: 'internal', hasResidentKey: true, hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true },
    })

    await app.step('A new business registers and adds a passkey', async () => {
      await owner.goto('/register')
      await owner.getByLabel('Business name').fill('Passkey Check Stationers')
      await owner.getByLabel('Address').fill('Smithfield Square, Dublin 7')
      await owner.getByLabel('Email').fill(email)
      await owner.getByLabel('Password').fill(PASSWORD)
      await owner.getByRole('button', { name: 'Create account' }).click()
      await expect(owner).toHaveURL(/\/home$/)
      await owner.goto('/settings')
      const row = owner.locator('div').filter({ has: owner.getByText('Passkey', { exact: true }) }).last()
      await row.getByRole('button', { name: 'Add' }).click()
      await expect(row.getByRole('button', { name: 'Remove' })).toBeVisible()
      expect((await cdp.send('WebAuthn.getCredentials', { authenticatorId })).credentials).toHaveLength(1)
    })
    outcome = 'Passkey added'

    const seller = await login(request, email)
    const id = await app.step('Another new business reserves the envelopes for a price', async () => {
      const drafted = await request.post('/api/listings/draft', { headers: seller, multipart: { text: '20 envelopes' } })
      expect(drafted.status(), 'Drafting the listing').toBe(201)
      const [draft] = (await drafted.json()).drafts
      const changed = await request.patch(`/api/listings/${draft.id}`, { headers: seller, data: { title: 'Envelopes', quantity: 20, price_cents: 100 } })
      expect(changed.ok(), 'Pricing the listing').toBeTruthy()
      expect((await request.post(`/api/listings/${draft.id}/publish`, { headers: seller })).ok(), 'Publishing the listing').toBeTruthy()
      const buyer = await register(request, 'Passkey Check Printers')
      const reserved = await request.post(`/api/listings/${draft.id}/reserve`, { headers: buyer.headers, data: {} })
      expect(reserved.status(), 'Reserving the listing').toBe(201)
      const deal = await reserved.json()
      expect(deal.price_cents).toBe(2000)
      return deal.id as string
    })

    await app.step('Approving without the passkey is refused', async () => {
      const refused = await request.post(`/api/deals/${id}/approve`, { headers: seller, data: {} })
      expect(refused.status()).toBe(403)
      expect((await refused.json()).error.code).toBe('passkey_needed')
    })
    outcome += ', refused without it'

    await app.step('The owner approves with the passkey', async () => {
      await owner.goto(`/deals/${id}`)
      await owner.getByRole('button', { name: 'Approve' }).click()
      await expect(owner.getByRole('button', { name: 'Approve' })).toHaveCount(0)
      await expect(owner.getByRole('button', { name: 'Cancel' })).toBeVisible()
      const deal = await (await request.get(`/api/deals/${id}`, { headers: seller })).json()
      expect(deal.seller_approved_at).toBeTruthy()
      const [credential] = (await cdp.send('WebAuthn.getCredentials', { authenticatorId })).credentials
      expect(credential.signCount).toBeGreaterThan(0)
    })
    outcome += ', approved with it'
  } finally {
    report(`Passkey: ${mode(m)}. ${outcome}.`)
  }
})
