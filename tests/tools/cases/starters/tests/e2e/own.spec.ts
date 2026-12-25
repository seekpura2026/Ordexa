import { expect, test } from '@playwright/test'
import { meet } from '../meet'

for (const ident of ['B-301', 'B-302']) {
  test(`${ident} 自己写的自己看得到，另一个进程写的看不到`, async ({ page }) => {
    await meet('come', ident)
    await page.goto(`/notes?add=${ident}`)
    await meet('wrote', ident)
    await page.goto('/notes')
    await expect(page.getByRole('listitem')).toHaveText([ident])
    await expect(page.getByRole('heading')).toHaveText(process.env.ORDEXA_RUN!)
    expect(new URL(page.url()).port).toBe(process.env.E2E_PORT)
  })
}
