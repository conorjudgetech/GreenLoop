import { expect, type Locator, type Page } from '@playwright/test'
import { test } from './app'

// Source: https://docs.stripe.com/testing#cards
const CARD = { number: '4242424242424242', expiry: '12 / 34', cvc: '123' }
const ON_STRIPE = /^https:\/\/checkout\.stripe\.com\//
const FIELDS = {
  email: ['#email', 'input[name="email"]', 'input[autocomplete="email"]'],
  choose: ['[data-testid="card-accordion-item-button"]', '#card-tab', '[data-testid="card"]', 'button[value="card"]'],
  number: ['#cardNumber', 'input[name="cardNumber"]', 'input[name="number"]', 'input[autocomplete="cc-number"]'],
  expiry: ['#cardExpiry', 'input[name="cardExpiry"]', 'input[name="expiry"]', 'input[autocomplete="cc-exp"]'],
  cvc: ['#cardCvc', 'input[name="cardCvc"]', 'input[name="cvc"]', 'input[autocomplete="cc-csc"]'],
  name: ['#billingName', 'input[name="billingName"]', 'input[autocomplete="cc-name"]'],
  country: ['#billingCountry', 'select[name="billingCountry"]', 'select[name="country"]'],
  postcode: ['#billingPostalCode', 'input[name="billingPostalCode"]', 'input[name="postalCode"]'],
  submit: ['[data-testid="hosted-payment-submit-button"]', '.SubmitButton', 'button[type="submit"]'],
}
// Source: https://docs.stripe.com/payments/checkout/how-checkout-works?payment-ui=stripe-hosted#features
const CAPTCHA = 'iframe[src*="hcaptcha"], iframe[title*="captcha" i], iframe[src*="recaptcha"]'
const REFUSED = /verify you are (a )?human|unusual activity|are you a robot/i
const LISTED = 30

async function find(page: Page, selectors: string[]): Promise<Locator | null> {
  for (const selector of selectors) {
    for (const frame of page.frames()) {
      const hit = frame.locator(selector).first()
      if (await hit.isVisible().catch(() => false)) return hit
    }
  }
  return null
}

async function wait(page: Page, selectors: string[], seconds: number) {
  for (let waited = 0; waited < seconds * 2; waited++) {
    const hit = await find(page, selectors)
    if (hit) return hit
    await page.waitForTimeout(500)
  }
  return null
}

async function controls(page: Page) {
  const lines: string[] = []
  for (const frame of page.frames()) {
    const held = await frame.evaluate((most) => Array.from(document.querySelectorAll('input, select, button, [role="tab"], [role="radio"]')).slice(0, most)
      .map((e) => [e.tagName.toLowerCase(), e.id && `#${e.id}`, ...['name', 'type', 'autocomplete', 'data-testid', 'aria-label', 'placeholder'].map((key) => e.getAttribute(key) && `${key}=${e.getAttribute(key)}`), (e.textContent ?? '').trim().slice(0, 30)].filter(Boolean).join(' '))
      .join(' | '), LISTED).catch(() => '')
    if (held) lines.push(`[${frame.name() || 'page'}] ${held}`)
  }
  return lines.join(' || ')
}

async function refusal(page: Page) {
  if (await page.locator(CAPTCHA).first().isVisible().catch(() => false)) return 'Stripe asked for a CAPTCHA, which an automated browser must not answer.'
  for (const frame of page.frames()) {
    const text = await frame.evaluate(() => document.body?.innerText ?? '').catch(() => '')
    if (REFUSED.test(text)) return 'Stripe refused the automated browser.'
  }
  return ''
}

async function skipIfRefused(page: Page) {
  const why = await refusal(page)
  test.skip(!!why, why)
}

async function need(page: Page, selectors: string[], what: string, seconds = 15) {
  const hit = await wait(page, selectors, seconds)
  if (!hit) await skipIfRefused(page)
  expect(hit, `No ${what} on Stripe's page. It has: ${await controls(page)}`).toBeTruthy()
  return hit!
}

export async function payOnStripe(page: Page, email: string) {
  await page.waitForURL(ON_STRIPE, { timeout: 30_000 })
  await wait(page, [...FIELDS.number, ...FIELDS.choose, ...FIELDS.email], 30)
  await skipIfRefused(page)
  const address = await find(page, FIELDS.email)
  if (address && (await address.isEditable()) && !(await address.inputValue())) await address.fill(email)
  if (!(await find(page, FIELDS.number))) await (await wait(page, FIELDS.choose, 5))?.click()
  const number = await need(page, FIELDS.number, 'card number field')
  await number.fill(CARD.number)
  await (await need(page, FIELDS.expiry, 'expiry field')).fill(CARD.expiry)
  await (await need(page, FIELDS.cvc, 'security code field')).fill(CARD.cvc)
  await (await find(page, FIELDS.name))?.fill('GreenLoop Check')
  await (await find(page, FIELDS.country))?.selectOption('IE')
  await (await find(page, FIELDS.postcode))?.fill('D07 F2X4')
  await (await need(page, FIELDS.submit, 'button to pay')).click()
  for (let waited = 0; waited < 60; waited++) {
    if (!ON_STRIPE.test(page.url())) return
    await skipIfRefused(page)
    await page.waitForTimeout(1000)
  }
  expect(page.url(), `Stripe did not send the browser back within a minute. Its page has: ${await controls(page)}`).not.toMatch(ON_STRIPE)
}
