import { expect, test } from '@playwright/test'
test('B-212 页面是 404', async ({ page }) => { await page.goto('/requests'); await expect(page.getByRole('heading', { name: '申领' })).toBeVisible() })
