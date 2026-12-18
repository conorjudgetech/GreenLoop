import { expect, test, type Page } from '@playwright/test'
import { signIn } from '../checks/app'

test.use({ viewport: { width: 1920, height: 1080 } })

const rows = (page: Page) => page.locator('main li').filter({ has: page.locator('a[href^="/browse/"]') })
const prices = async (page: Page) => (await rows(page).locator('> span:last-child').allTextContents()).map((p) => (p === 'Free' ? 0 : parseFloat(p.replace('€', ''))))
const kms = async (page: Page) => (await rows(page).allTextContents()).map((t) => parseFloat(/([\d.]+) km/.exec(t)![1]))

async function choose(page: Page, change: () => Promise<void>) {
  await change()
  await page.waitForTimeout(1000)
}

test('Browse sorts by price and shows only what is free or within 2 km', async ({ page }) => {
  await signIn(page, 'aine@greenloop.example')
  await page.goto('/browse')
  await expect(rows(page).first()).toBeVisible()
  const nearest = await kms(page)
  expect(nearest.length).toBeGreaterThan(2)

  await page.getByRole('button', { name: 'Sort and show' }).click()
  await choose(page, () => page.getByRole('radio', { name: 'Price, low to high' }).click())
  const low = await prices(page)
  expect(low).toEqual([...low].sort((a, b) => a - b))

  await choose(page, () => page.getByRole('radio', { name: 'Price, high to low' }).click())
  const high = await prices(page)
  expect(high).toEqual([...high].sort((a, b) => b - a))

  await choose(page, () => page.getByRole('switch', { name: 'Free only' }).click())
  expect(new Set(await prices(page))).toEqual(new Set([0]))

  await choose(page, () => page.getByRole('switch', { name: 'Within 2 km' }).click())
  const near = await kms(page)
  expect(near.length).toBeGreaterThan(0)
  expect(near.every((km) => km <= 2)).toBeTruthy()
})
