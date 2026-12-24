import { expect, test } from '@playwright/test'
import { expectNoA11yViolations } from '../support/axe'

test('B-011 申领页默认状态没有无障碍违规', async ({ page }, testInfo) => {
  await page.goto('/requests')
  await expect(page.getByRole('button', { name: '提交申领' })).toBeVisible()
  await expectNoA11yViolations(page, testInfo)
})

test('B-012 申领页库存不足时没有无障碍违规', async ({ page }, testInfo) => {
  await page.goto('/requests')
  await page.getByLabel('数量').fill('99')
  await page.getByRole('button', { name: '提交申领' }).click()
  await expect(page.getByRole('status')).toContainText('库存不够')
  await expectNoA11yViolations(page, testInfo)
})
