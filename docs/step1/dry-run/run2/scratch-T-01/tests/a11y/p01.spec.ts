import { expect, test } from '@playwright/test';
import { expectNoAxeViolations } from './axe';

test('B-005 登录“默认”没有无障碍问题', async ({ page }, testInfo) => {
  await page.goto('/login');

  await expect(page.getByRole('heading', { name: '办公用品申领' })).toBeVisible();
  await expect(page.getByLabel('工号')).toBeVisible();
  await expect(page.getByLabel('密码')).toBeVisible();
  await expect(page.getByRole('button', { name: '登录' })).toBeVisible();
  // 样式没加载时，颜色对比查的是浏览器默认样子，不算数。
  await expect(page.getByRole('button', { name: '登录' })).toHaveCSS('background-color', 'rgb(10, 90, 71)');

  await expectNoAxeViolations(page, testInfo);
});
