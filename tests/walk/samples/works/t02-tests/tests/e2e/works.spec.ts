import { checkState, expect, test } from '../support/page'

test('B-002 滚到哪张哪张浮现', async ({ page }, testInfo) => {
  await page.goto('/')
  const second = page.locator('.work').nth(1)
  await expect(second).toHaveCSS('opacity', '0')
  await second.scrollIntoViewIfNeeded()
  await expect(second).toHaveCSS('opacity', '1')
  await page.reload()
  await checkState(page, testInfo, '默认', { role: '访客' })
})

test('B-003 网址写错了说没有这一页', async ({ page }, testInfo) => {
  const answer = await page.goto('/没有的网址')
  expect(answer!.status()).toBe(404)
  await expect(page.getByRole('heading', { name: '没有这一页' })).toBeVisible()
  await checkState(page, testInfo, '没有这一页', { role: '访客', fails: [`404 ${new URL(page.url()).pathname}`] })
  await page.getByRole('link', { name: '回首页' }).click()
  await expect(page.getByRole('heading', { name: '海报作品' })).toBeVisible()
})

test('B-004 从首页看到一张海报再回来', async ({ page }, testInfo) => {
  await page.goto('/')
  await page.getByRole('link', { name: '看“纸杯”' }).click()
  await expect(page.getByText('茶水间那只纸杯')).toBeVisible()
  await checkState(page, testInfo, '默认', { role: '访客' })
  await page.getByRole('link', { name: '回首页' }).click()
  await expect(page.getByRole('heading', { name: '海报作品' })).toBeVisible()
})
