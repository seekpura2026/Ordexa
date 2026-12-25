import type { Page } from '@playwright/test'
import { checkState, expect, test } from '../support/page'
import { calendar, day, option } from './ui'

test.use({ locale: 'en-US' }) // 英文系统的浏览器

async function choose(page: Page, field: string, name: string) {
  await page.getByRole('combobox', { name: field }).click()
  await option(page, name).click()
  await expect(option(page, name)).toBeHidden()
}

test('脚本只认随机数，样式只放开 style 属性', async ({ page }) => {
  const reply = await page.goto('/')
  const csp = new Map(reply!.headers()['content-security-policy']!.split('; ').map((one) => [one.split(' ')[0], one.replace(/nonce-[^']+/, 'nonce')]))
  expect(csp.get('script-src')).toBe("script-src 'self' 'nonce' 'strict-dynamic'")
  expect(csp.get('style-src-elem')).toBe("style-src-elem 'self' 'nonce'")
  expect(csp.get('style-src-attr')).toBe("style-src-attr 'unsafe-inline'")
})

test('筛选、翻页、弹窗、报错、日期、提示', async ({ page }, testInfo) => {
  await page.goto('/')
  await expect(page.getByRole('row')).toHaveCount(11)
  await checkState(page, testInfo, '列表')
  await page.getByRole('combobox', { name: '状态' }).click()
  await expect(option(page, '已批准')).toBeVisible()
  await checkState(page, testInfo, '下拉打开')
  await option(page, '已批准').click()
  await expect(page.getByRole('cell', { name: '待审批' })).toHaveCount(0)
  await choose(page, '状态', '待审批')
  await page.getByRole('navigation', { name: '翻页' }).or(page.getByRole('list')).getByText(/^(2|下一页)$/).click()
  await expect(page.getByRole('cell', { name: 'SL-021' })).toBeVisible()
  await checkState(page, testInfo, '第二页')
  await choose(page, '状态', '已领取')
  await expect(page.getByText('没有这种状态的申领')).toBeVisible()
  await checkState(page, testInfo, '没有结果')

  // 刷新会带来新的随机数，弹窗的样式是这以后才写进去的
  const again = page.waitForResponse((reply) => reply.url().includes('_rsc'))
  await page.getByRole('button', { name: '刷新' }).click()
  await (await again).finished()
  await page.getByRole('button', { name: '申领用品' }).click()
  const box = page.getByRole('dialog', { name: '申领用品' })
  await expect(box.getByRole('button', { name: '关闭' })).toBeVisible()
  await box.getByRole('button', { name: '提交' }).click()
  await expect(box.getByText('选一个日期')).toBeVisible()
  await checkState(page, testInfo, '表单报错')

  await box.getByLabel('物品').fill('A4 纸')
  await choose(page, '部门', '仓库')
  await box.getByLabel('领用日期').click()
  await expect(calendar(page)).toContainText(/2026年\s*(12|十二)月/)
  await expect(calendar(page)).toContainText('一二三四五六')
  await expect(calendar(page)).not.toContainText(/Dec|Mon|Tue/)
  await checkState(page, testInfo, '日期打开')
  await day(page, 25).click()
  await expect(calendar(page)).toBeHidden()
  await expect(box.getByText('2026年12月25日').or(box.locator('input[value="2026年12月25日"]'))).toBeVisible()
  await box.getByRole('button', { name: '提交' }).click()
  await expect(page.getByText('已提交', { exact: true }).first()).toBeVisible()
  await expect(box).toBeHidden()
  await checkState(page, testInfo, '已提交')
})

const looks = (page: Page) => page.evaluate(() => [...document.querySelectorAll('main, main *')].filter((el) => el.getClientRects().length).map((el) => {
  const { x, y, width, height } = el.getBoundingClientRect(), style = getComputedStyle(el)
  return [el.tagName, ...[x, y, width, height].map(Math.round), style.color, style.backgroundColor, style.borderTopColor, style.fontSize].join(' ')
}))

test('没有脚本时就是最后的样子，所以不会闪', async ({ page, browser, baseURL }) => {
  await page.goto('/')
  await page.waitForLoadState('networkidle')
  const plain = await browser.newPage({ baseURL, javaScriptEnabled: false, locale: 'en-US' })
  await plain.goto('/')
  expect(await looks(plain)).toEqual(await looks(page))
  await plain.close()
})
