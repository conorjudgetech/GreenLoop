import { appendFileSync } from 'node:fs'
import { test as base, expect, type APIRequestContext, type Page } from '@playwright/test'

export { expect }
export const PASSWORD = 'harbour-lantern-demo-42'
const SHOWN = 2000

export interface Modes { ai: string; payments: string }
type Headers = { Authorization: string }

interface App {
  open: (who: string) => Promise<Page>
  step: <T>(name: string, run: () => Promise<T>) => Promise<T>
}

async function seen(who: string, page: Page) {
  const text = await page.locator('body').innerText({ timeout: 5000 }).catch((e: Error) => `No text: ${e.message}`)
  const tidy = text.replace(/\n\s*\n+/g, '\n').trim()
  return [`${who} was on ${page.url()}`, tidy.length > SHOWN ? `${tidy.slice(0, SHOWN)} [cut]` : tidy]
}

export const test = base.extend<{ app: App }>({
  app: async ({ browser }, use, testInfo) => {
    const pages: [string, Page][] = []
    let current = 'before the first step'
    await use({
      open: async (who) => {
        const page = await (await browser.newContext()).newPage()
        pages.push([who, page])
        return page
      },
      step: (name, run) => {
        current = name
        return base.step(name, run)
      },
    })
    if (testInfo.status !== testInfo.expectedStatus) {
      const lines = [`Failed at the step: ${current}`]
      for (const [who, page] of pages) lines.push(...(await seen(who, page)))
      console.log(lines.join('\n'))
    }
    for (const [, page] of pages) await page.context().close()
  },
})

export async function modes(request: APIRequestContext): Promise<Modes> {
  return (await (await request.get('/api/health')).json()).mode
}

export async function signIn(page: Page, email: string, password = PASSWORD) {
  await page.goto('/login')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page).toHaveURL(/\/home$/)
}

export async function login(request: APIRequestContext, email: string, password = PASSWORD): Promise<Headers> {
  const r = await request.post('/api/auth/login', { data: { email, password } })
  expect(r.ok(), `Signing in as ${email}`).toBeTruthy()
  return { Authorization: `Bearer ${(await r.json()).token}` }
}

export async function register(request: APIRequestContext, name: string, area = 'Smithfield') {
  const email = `${name.toLowerCase().replace(/[^a-z]+/g, '-')}-${Date.now()}@checks.example`
  const r = await request.post('/api/auth/register', { data: { email, password: PASSWORD, name, kind: 'business', area } })
  expect(r.status(), `Registering ${name}`).toBe(201)
  const body = await r.json()
  return { email, id: body.business.id as string, headers: { Authorization: `Bearer ${body.token}` } }
}

export function report(line: string) {
  console.log(line)
  const summary = process.env.GITHUB_STEP_SUMMARY
  if (summary) appendFileSync(summary, `- ${line}\n`)
}

export function mode(m: Modes) {
  return `AI ${m.ai}, payments ${m.payments}`
}

export async function journeyBlocked(request: APIRequestContext) {
  const m = await modes(request)
  if (m.ai !== 'simulated' || m.payments !== 'simulated') return `The journey runs only with simulated AI and payments, and this app has ${mode(m)}.`
  for (const handle of ['aine', 'workshop']) {
    const headers = await login(request, `${handle}@greenloop.example`)
    const passkeys = await (await request.get('/api/passkeys', { headers })).json()
    if (passkeys.length) return `${handle}@greenloop.example has a passkey, so a browser cannot approve as it.`
  }
  return ''
}
