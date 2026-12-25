import { checkState, expect, test } from '../support/page'

test('B-003 打开首页能看到系统名称', async ({ page }, testInfo) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('办公用品申领')
  await checkState(page, testInfo, '默认', { role: '员工' })
})
