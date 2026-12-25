import { expect, test } from '@playwright/test'
test('B-303 只有一路也能跑', async ({ page }) => {
  await page.goto('/notes?add=one')
  await expect(page.getByRole('listitem')).toHaveText(['one'])
})
