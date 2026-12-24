import { expect, test } from '@playwright/test'
test('B-209 网站没开', async ({ page }) => { await page.goto('/'); await expect(page.getByRole('heading')).toHaveText('首页') })
