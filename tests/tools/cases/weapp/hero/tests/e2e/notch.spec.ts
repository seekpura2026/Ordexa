import { checkState, expect, test } from '../support/page'

declare const wx: any

test('B-051 有刘海的手机上，标题照样让开', async ({ page }, info) => {
  await page.setViewportSize({ width: 430, height: 932 })
  await page.goto('/')
  await expect(page.getByRole('heading', { name: '这个月领了' })).toBeVisible()
  expect(await page.evaluate(() => [wx.getWindowInfo().statusBarHeight, wx.getMenuButtonBoundingClientRect().top])).toEqual([59, 65])
  await checkState(page, info, '有一样没批')
})
