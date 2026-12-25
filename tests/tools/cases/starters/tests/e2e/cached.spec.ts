import { expect, test } from '@playwright/test'
import { meet } from '../meet'

// 一个网站先读，缓存里有了；另一个再读，不能读到前一个的
for (const ident of ['B-309', 'B-310']) {
  test(`${ident} 缓存里也只有自己库里的`, async ({ page }) => {
    const first = ident === 'B-309'
    await page.goto(`/notes?add=${ident}`)
    if (!first) await meet('cached', ident)
    await page.goto('/cached')
    await expect(page.getByRole('listitem')).toHaveText([ident])
    if (first) await meet('cached', ident)
  })
}
