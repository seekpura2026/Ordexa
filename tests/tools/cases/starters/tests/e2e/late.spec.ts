import { expect, test } from '@playwright/test'
test('B-308 测试过了，网站倒了', async ({ page }) => {
  await page.goto('/notes?crash=1').catch(() => {})  // 机器忙的时候，网站可能在这一页打开之前就停了
  await expect(async () => { expect(await page.goto('/').then(() => '开着', () => '停了')).toBe('停了') }).toPass()
})
