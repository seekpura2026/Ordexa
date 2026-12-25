import { test } from '@playwright/test'
import { expectNoA11yViolations } from './axe'
test('B-213 助手拒绝扫 404 的页', async ({ page }, testInfo) => { await page.goto('/private-gone'); await expectNoA11yViolations(page, testInfo, '默认') })
