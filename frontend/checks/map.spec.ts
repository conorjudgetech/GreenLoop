import type { Locator, Page } from '@playwright/test'
import { expect, report, signIn, test } from './app'

const VISITOR = 'bakery@greenloop.example'
const DRAG = { x: 60, y: 40 }

async function openGround(page: Page, map: Locator) {
  const box = (await map.boundingBox())!
  const spots = [0.5, 0.3, 0.7, 0.15, 0.85].map((part) => ({ x: box.x + 24, y: box.y + box.height * part }))
  for (const spot of spots) {
    const kind = await page.evaluate(({ x, y }) => document.elementFromPoint(x, y)?.tagName, spot)
    if (kind === 'CANVAS') return spot
  }
  throw new Error('No open ground on the map to drag')
}

async function farthest(pins: Locator, map: Locator) {
  const box = (await map.boundingBox())!
  const from = async (pin: Locator) => {
    const at = (await pin.boundingBox())!
    return Math.hypot(at.x + at.width / 2 - box.x - box.width / 2, at.y + at.height / 2 - box.y - box.height / 2)
  }
  const all = await pins.all()
  const reach = await Promise.all(all.map(from))
  return all[reach.indexOf(Math.max(...reach))]
}

test('the map on Browse moves, zooms and a pin opens its listing', async ({ app }) => {
  const visitor = await app.open('A visitor on Browse')
  let outcome = 'No street map'

  try {
    const map = visitor.getByTestId('streets')
    const pins = map.locator('xpath=../..').locator('> button')
    const place = async (pin: Locator) => {
      const at = (await pin.boundingBox())!
      return { x: Math.round(at.x), y: Math.round(at.y) }
    }
    const still = async (pin: Locator) => {
      const first = await place(pin)
      await visitor.waitForTimeout(200)
      const second = await place(pin)
      return first.x === second.x && first.y === second.y
    }

    const pin = await app.step('The visitor opens the map on Browse and the streets load with pins', async () => {
      await signIn(visitor, VISITOR)
      await visitor.goto('/browse')
      await visitor.getByRole('button', { name: 'Map' }).click()
      await expect(map).toBeVisible({ timeout: 30_000 })
      await expect(pins.first()).toBeVisible()
      return farthest(pins, map)
    })
    outcome = 'Streets loaded, not dragged'

    const rested = await app.step('The pin moves with the map when it is dragged', async () => {
      const before = await place(pin)
      const from = await openGround(visitor, map)
      await visitor.mouse.move(from.x, from.y)
      await visitor.mouse.down()
      await visitor.mouse.move(from.x + DRAG.x, from.y + DRAG.y, { steps: 12 })
      await expect.poll(async () => {
        const at = await place(pin)
        return Math.abs(at.x - before.x - DRAG.x) + Math.abs(at.y - before.y - DRAG.y)
      }).toBeLessThanOrEqual(2)
      await visitor.waitForTimeout(500)
      await visitor.mouse.up()
      await expect.poll(() => still(pin)).toBe(true)
      return place(pin)
    })
    outcome = `Dragged ${DRAG.x} by ${DRAG.y} px and the pin followed`

    await app.step('The map zooms in and out from its buttons', async () => {
      const moved = async () => {
        const at = await place(pin)
        return Math.hypot(at.x - rested.x, at.y - rested.y)
      }
      await visitor.getByRole('button', { name: 'Zoom in' }).click()
      await expect.poll(moved).toBeGreaterThan(20)
      await expect.poll(() => still(pin)).toBe(true)
      await visitor.getByRole('button', { name: 'Zoom out' }).click()
      await expect.poll(moved).toBeLessThan(3)
    })
    outcome += ', zoomed in and out'

    await app.step('The pin opens its listing', async () => {
      await pin.click()
      await expect(visitor).toHaveURL(/\/browse\/[\w-]+$/)
    })
    outcome += ', a pin opened its listing'
  } finally {
    report(`Map: ${outcome}.`)
  }
})
