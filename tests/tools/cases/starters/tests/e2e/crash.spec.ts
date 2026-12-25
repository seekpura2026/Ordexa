import { expect, test } from '@playwright/test'
import { meet } from '../meet'
test('B-306 把自己的网站弄倒', async ({ page }) => {
  await meet('crash', 'B-306')
  await page.goto('/notes?crash=1')
})
test('B-307 另一个网站也跟着停', async ({ page }) => {
  await meet('crash', 'B-307')
  await expect(async () => { expect(await page.goto('/notes').then(() => '开着', () => '停了')).toBe('停了') }).toPass()
  await page.goto('/notes')
})
