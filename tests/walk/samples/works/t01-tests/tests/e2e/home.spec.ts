import { expect, test } from '../support/page'

test('B-001 首页看得到作品的名字', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1, name: '海报作品' })).toBeVisible()
})
