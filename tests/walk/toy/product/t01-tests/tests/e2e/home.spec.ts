import { expect, test } from '@playwright/test'

test('B-003 打开首页能看到系统名称', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('办公用品申领')
})
