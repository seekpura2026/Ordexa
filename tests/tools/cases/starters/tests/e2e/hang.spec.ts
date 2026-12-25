import { test } from '@playwright/test'
import { meet } from '../meet'
for (const ident of ['B-304', 'B-305']) {
  test(`${ident} 卡住`, async ({ page }) => {
    test.setTimeout(0)
    await page.goto(`/notes?add=${ident}`)
    await meet('hang', ident)
    await new Promise(() => {})
  })
}
