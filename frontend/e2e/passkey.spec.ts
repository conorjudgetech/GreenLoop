import { expect, test, type Page } from '@playwright/test'
import { register } from '../checks/app'

const PASSWORD = 'harbour-lantern-demo-42'

async function signIn(page: Page, email: string) {
  await page.goto('/login')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page).toHaveURL(/\/home$/)
}

test('an owner adds a passkey, uses it to approve a deal with a price and then removes it', async ({ page, request }) => {
  const cdp = await page.context().newCDPSession(page)
  await cdp.send('WebAuthn.enable')
  // Source: https://chromium.googlesource.com/devtools/devtools-frontend.git/+/HEAD/node_modules/devtools-protocol/pdl/domains/WebAuthn.pdl
  const { authenticatorId } = await cdp.send('WebAuthn.addVirtualAuthenticator', {
    options: { protocol: 'ctap2', transport: 'internal', hasResidentKey: true, hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true },
  })

  await signIn(page, 'roastery@greenloop.example')
  await page.goto('/settings')
  const row = page.locator('div').filter({ has: page.getByText('Passkey', { exact: true }) }).last()
  await row.getByRole('button', { name: 'Add' }).click()
  await expect(row.getByRole('button', { name: 'Remove' })).toBeVisible()
  expect((await cdp.send('WebAuthn.getCredentials', { authenticatorId })).credentials).toHaveLength(1)

  const login = await request.post('/api/auth/login', { data: { email: 'roastery@greenloop.example', password: PASSWORD } })
  const headers = { Authorization: `Bearer ${(await login.json()).token}` }
  const rules = await (await request.get('/api/rules', { headers })).json()
  await request.put('/api/rules', { headers, data: { ...rules, auto_approve_sales: false } })
  const [draft] = (await (await request.post('/api/listings/draft', { headers, multipart: { text: '10 coffee sacks' } })).json()).drafts
  await request.patch(`/api/listings/${draft.id}`, { headers, data: { title: 'Coffee sacks', quantity: 10, price_cents: 100 } })
  await request.post(`/api/listings/${draft.id}/publish`, { headers })
  const buyer = await register(request, 'Passkey Journey Bakers')
  const deal = await (await request.post(`/api/listings/${draft.id}/reserve`, { headers: buyer.headers, data: {} })).json()

  await page.goto(`/deals/${deal.id}`)
  await page.getByRole('button', { name: 'Approve' }).click()
  await expect(page.getByRole('button', { name: 'Approve' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Cancel' })).toBeVisible()
  const [credential] = (await cdp.send('WebAuthn.getCredentials', { authenticatorId })).credentials
  expect(credential.signCount).toBeGreaterThan(0)

  await page.goto('/settings')
  await row.getByRole('button', { name: 'Remove' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Remove' }).click()
  await expect(row.getByRole('button', { name: 'Add' })).toBeVisible()
  const [after] = (await cdp.send('WebAuthn.getCredentials', { authenticatorId })).credentials
  expect(after.signCount).toBeGreaterThan(credential.signCount)
})
