import { AxeBuilder } from '@axe-core/playwright'
import { expect, test, type APIRequestContext } from '@playwright/test'
import { PASSWORD, register, signIn } from '../checks/app'

const RULES = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']
const OPERATOR = 'operator@checks.example'
const SIZES = [{ width: 1440, height: 900 }, { width: 390, height: 844 }]

async function scene(request: APIRequestContext, width: number) {
  const seller = await register(request, `Scan Seller ${width === 390 ? 'phone' : 'laptop'}`)
  const buyer = await register(request, `Scan Buyer ${width === 390 ? 'phone' : 'laptop'}`)
  const call = async (who: { headers: Record<string, string> }, path: string, data?: object) => {
    const r = await request.post(path, { headers: who.headers, data })
    expect(r.ok(), `${path} answered ${r.status()}`).toBeTruthy()
    return r.json()
  }
  await request.patch('/api/me', { headers: seller.headers, data: { sells_food: true } })
  const drafted = await request.post('/api/listings/draft', { headers: seller.headers, multipart: { text: '12 lampshades, €3 each' } })
  const listing = (await drafted.json()).drafts[0].id
  await call(seller, `/api/listings/${listing}/publish`)
  const deal = (await call(buyer, `/api/listings/${listing}/reserve`, { quantity: 5 })).id
  const waiting = (await call(buyer, `/api/listings/${listing}/reserve`, { quantity: 2 })).id
  await call(seller, `/api/deals/${deal}/approve`)
  await call(buyer, `/api/deals/${deal}/approve`)
  const want = (await call(buyer, '/api/wants', { text: 'an upright piano', category: 'other', max_price_cents: 5000 })).id
  const from = Date.now() + 3_600_000
  const window = { collect_from: new Date(from).toISOString(), collect_to: new Date(from + 1_800_000).toISOString() }
  const bag = (await call(seller, '/api/bags', { title: 'Scones', price_cents: 200, worth_cents: 600, quantity: 3, ...window })).id
  const order = (await call({ headers: {} }, `/api/public/bags/${bag}/orders`, { email: 'visitor@checks.example' })).order.token
  const day = (await (await request.get('/api/today', { headers: buyer.headers })).json()).collections[0].day
  await request.post('/api/auth/register', { data: { email: OPERATOR, password: PASSWORD, name: 'Operator', kind: 'business', area: 'Smithfield' } })
  return [
    ['', ['/', '/privacy', '/login', '/register', `/p/${listing}`, '/bags', `/bags/${bag}`, `/orders/${order}`]],
    [seller.email, ['/home', '/new', '/browse', '/impact', '/settings', `/listings/${listing}`, `/deals/${waiting}`, `/deals/${deal}/history`, `/scan/${deal}`, `/bag/${bag}`, `/scan/bags/${bag}`]],
    [buyer.email, ['/home', `/browse/${listing}`, `/businesses/${seller.id}`, `/requests/${want}`, `/deals/${deal}`, `/deals/${deal}/pass`, `/round/${day}`]],
    [OPERATOR, ['/admin']],
  ] as [string, string[]][]
}

for (const viewport of SIZES) {
  test(`no screen breaks a WCAG 2.1 A or AA rule that axe checks, ${viewport.width} pixels wide`, async ({ browser, request }) => {
    test.setTimeout(180_000)
    const broken: string[] = []
    for (const [email, paths] of await scene(request, viewport.width)) {
      const page = await (await browser.newContext({ viewport, reducedMotion: 'reduce' })).newPage()
      if (email) await signIn(page, email)
      for (const path of paths) {
        if (path === '/new') {
          await page.goto('/home')
          await page.getByRole('link', { name: 'New bag' }).click()
          await expect(page).toHaveURL(/\/new$/)
        } else await page.goto(path)
        await expect(page.getByRole('status', { name: 'Loading' })).toHaveCount(0)
        await expect(page.locator('body')).toContainText(/\w{3}/)
        // Source: https://playwright.dev/docs/accessibility-testing#scanning-for-wcag-violations
        const { violations } = await new AxeBuilder({ page }).withTags(RULES).analyze()
        broken.push(...violations.map((v) => `${path}: ${v.id}, ${v.nodes.map((n) => n.target.join(' ')).join(' and ')}`))
      }
      await page.context().close()
    }
    expect(broken).toEqual([])
  })
}
