import { expect, test } from '@playwright/test';

test('B-003 打开网址看到登录页', async ({ page }) => {
  await page.goto('/');

  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole('heading', { name: '办公用品申领' })).toBeVisible();
  await expect(page.getByLabel('工号')).toBeFocused();
  await expect(page.getByLabel('密码')).toBeVisible();
  await expect(page.getByRole('button', { name: '登录' })).toBeVisible();
});
