import { expect, test } from '@playwright/test'
import { expectNoA11yViolations } from '../support/axe'

test('B-004 首页默认状态没有无障碍违规', async ({ page }, testInfo) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('办公用品申领')
  await expectNoA11yViolations(page, testInfo)
})
