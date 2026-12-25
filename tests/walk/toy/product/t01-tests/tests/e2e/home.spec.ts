import { expect, test } from '@playwright/test'
import { expectNoA11yViolations } from '../support/axe'

test('B-003 打开首页能看到系统名称', async ({ page }, testInfo) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('办公用品申领')
  await expectNoA11yViolations(page, testInfo, '默认')
})
