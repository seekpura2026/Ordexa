import { expect, test } from '@playwright/test'
test('B-201 标题不对', async ({ page }) => { await page.goto('/'); await expect(page.getByRole('heading')).toHaveText('申领', { timeout: 500 }) })
test('B-202 等不到按钮（点）', async ({ page }) => { await page.goto('/'); await page.getByRole('button', { name: '提交' }).click({ timeout: 500 }) })
test('B-203 等不到按钮（整条超时）', async ({ page }) => { test.setTimeout(1500); await page.goto('/'); await page.getByRole('button', { name: '提交' }).click() })
test('B-204 等不到元素（waitFor）', async ({ page }) => { await page.goto('/'); await page.locator('#x').waitFor({ timeout: 500 }) })
test('B-205 普通值断言', async ({ page }) => { await page.goto('/'); expect(await page.title(), '标题要对').toBe('申领') })
