import { checkState, expect, test } from '../support/page'
import type { Page } from '@playwright/test'

declare const wx: any, getCurrentPages: () => { options: object }[]
const PARTS = '/pages/parts/index'

test('B-030 轮播、富文本、跳转、滚到底', async ({ page }, info) => {
  await page.goto(PARTS)
  await expect(page.getByText('第 1 张')).toBeVisible()
  const box = (await page.locator('wx-swiper').boundingBox())!
  await page.mouse.move(box.x + 200, box.y + 50)
  await page.mouse.down()
  await page.mouse.move(box.x + 80, box.y + 50)
  await page.mouse.up()
  await expect(page.getByText('第 2 张')).toBeVisible()
  await expect(page.locator('b', { hasText: '用完再领' })).toBeVisible()
  await expect(page.locator('wx-rich-text script, wx-rich-text a[href]')).toHaveCount(0)
  await page.locator('wx-scroll-view').evaluate((el) => { el.scrollTop = el.scrollHeight })
  await expect(page.getByText('第 10 样')).toBeAttached()
  await checkState(page, info, '目录')
  await expect(page.getByText('第 2 张')).toBeVisible()
  await page.getByRole('link', { name: '去登录' }).tap()
  await expect(page).toHaveURL(/pages\/login\/index/)
  expect(await page.evaluate(() => getCurrentPages().at(-1)!.options)).toEqual({ from: '%E7%9B%AE%E5%BD%95' })
  await page.getByRole('button', { name: '返回' }).tap()
  await expect(page.getByText('第 2 张')).toBeVisible()
})

test('B-031 表单收得齐，清得掉；四种选择器都选得成', async ({ page }, info) => {
  await page.goto(PARTS)
  await page.getByRole('textbox', { name: '物品' }).fill('订书机')
  await page.getByRole('textbox', { name: '事由' }).fill('装订')
  await page.getByText('要加急').tap()
  await expect(page.getByRole('status')).toHaveText('加急')
  await page.getByText('类别：纸张').tap()
  await expect(page.getByRole('option')).toHaveText(['纸张', '笔'])
  await checkState(page, info, '选类别')
  await page.getByRole('option', { name: '笔' }).tap()
  await page.getByRole('button', { name: '确定' }).tap()
  await expect(page.getByText('类别：笔')).toBeVisible()
  await page.getByText('送到：一楼 前台').tap()
  await page.getByRole('combobox', { name: '第一列' }).selectOption('二楼')
  await page.getByRole('combobox', { name: '第二列' }).selectOption('行政部')
  await page.getByRole('button', { name: '确定' }).tap()
  await expect(page.getByText('送到：二楼 行政部')).toBeVisible()
  await page.getByText('哪天要：没选').tap()
  await page.getByRole('dialog', { name: '哪天要' }).locator('xpath=..').tap({ position: { x: 5, y: 5 } })
  await expect(page.getByRole('status')).toHaveText('没选日期')
  await page.getByText('哪天要：没选').tap()
  const day = page.getByRole('dialog', { name: '哪天要' }).locator('input')
  await day.fill('2027-01-01')
  await page.getByRole('button', { name: '确定' }).tap()
  await expect(day).toBeVisible()
  await day.fill('2026-12-25')
  await page.getByRole('button', { name: '确定' }).tap()
  await expect(page.getByText('哪天要：2026-12-25')).toBeVisible()
  await page.getByRole('button', { name: '交', exact: true }).tap()
  await expect(page.getByRole('status')).toHaveText('{"item":"订书机","why":"装订","kind":1,"urgent":true}')
  await page.getByRole('button', { name: '清空' }).tap()
  await expect(page.getByRole('status')).toHaveText('清空了')
  await expect(page.getByRole('textbox', { name: '物品' })).toHaveValue('')
  await expect(page.getByRole('switch', { name: '要加急' })).not.toBeChecked()
})

const seen = (page: Page, work: string) => page.evaluate(`(async () => { try { return JSON.stringify(await (${work})) } catch (e) { return String(e.message ?? e.errMsg) } })()`)

test('B-032 没登记的域名失败，页面栈到十层就拦，cookie 要自己带', async ({ page }) => {
  await page.goto(PARTS)
  await expect(page.getByText('第 1 张')).toBeVisible()
  expect(await seen(page, "wx.request({ url: 'https://other.example.com/x' }), new Promise((r) => wx.request({ url: 'https://other.example.com/x', fail: r }))")).toContain('not in domain list')
  const start = "'http://127.0.0.1:4310/api/"
  const ask = (path: string, more: string) => seen(page, `new Promise((r) => wx.request({ url: ${start}${path}', ${more}, success: (a) => r([a.statusCode, a.cookies.length]) }))`)
  expect(await ask('login', "method: 'POST', data: { login: '员工' }")).toBe('[200,1]')
  expect(await ask('requests', 'header: {}')).toBe('[401,0]')
  const deep = await page.evaluate(async () => {
    for (let n = 0; n < 12; n++) { const said = await wx.navigateTo({ url: '/pages/login/index' }).then(() => '', (e: { errMsg: string }) => e.errMsg); if (said) return [getCurrentPages().length, said] }
  })
  expect(deep).toEqual([10, 'navigateTo:fail webview count limit exceed'])
})

test('B-033 微信弹的提示、确认、菜单', async ({ page }, info) => {
  await page.goto(PARTS)
  await expect(page.getByText('第 1 张')).toBeVisible()
  const modal = seen(page, "wx.showModal({ title: '撤回这张申请？', content: '撤回后要重新填。', confirmText: '撤回' })")
  await expect(page.getByRole('dialog', { name: '撤回这张申请？' })).toBeVisible()
  await checkState(page, info, '确认框')
  await page.getByRole('button', { name: '撤回' }).tap()
  expect(await modal).toBe('{"confirm":true,"cancel":false,"errMsg":"showModal:ok"}')
  const sheet = seen(page, "wx.showActionSheet({ itemList: ['改数量', '撤回'] })")
  await page.getByRole('button', { name: '取消' }).tap()
  expect(await sheet).toBe('showActionSheet:fail cancel')
})
