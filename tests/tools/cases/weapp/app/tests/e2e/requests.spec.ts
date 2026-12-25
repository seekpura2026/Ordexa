import { checkState, expect, test } from '../support/page'
import type { Page } from '@playwright/test'

const logIn = async (page: Page, login = '员工') => {
  await page.goto('/')
  await page.getByPlaceholder('公司账号').fill(login)
  await page.getByRole('button', { name: '登录' }).tap()
}

test('B-010 主旅程：登录，填一张，交了回到列表看得到，重开还在', async ({ page }, info) => {
  const item = `回形针 ${info.testId.slice(0, 4)}${Date.now() % 1000}`
  await logIn(page)
  await page.getByRole('button', { name: '新建申请' }).tap()
  await expect(page).toHaveURL(/pages\/new\/index/)
  await page.getByRole('button', { name: '提交申请' }).tap()
  await expect(page.getByText('请写要领什么')).toBeVisible()
  await page.getByPlaceholder('例如 A4 纸').fill(item)
  await page.getByRole('textbox').nth(1).fill('60')
  await page.getByRole('button', { name: '提交申请' }).tap()
  await expect(page.getByText('一次领 60 件？')).toBeVisible()
  await checkState(page, info, '大宗要再问', { role: '员工', fails: ['401 /api/requests'] })
  await page.getByRole('button', { name: '照这个数提交' }).tap()
  await expect(page).toHaveURL(/pages\/requests\/index/)
  await expect(page.getByText(item)).toBeVisible()
  await checkState(page, info, '默认', { role: '员工' })
  await page.reload()
  await expect(page.getByText(item)).toBeVisible()
  await expect(page.getByText('60 件').first()).toBeVisible()
})

test('B-012 账号打错了，说清楚，填的还在', async ({ page }, info) => {
  await logIn(page, '没这个人')
  await expect(page.getByText('没有这个账号，看看有没有打错。')).toBeVisible()
  await expect(page.getByPlaceholder('公司账号')).toHaveValue('没这个人')
  await checkState(page, info, '账号不对', { fails: ['401 /api/requests', '400 /api/login'] })
})

test('B-013 断网时说清楚，再试一次能好', async ({ page }, info) => {
  await logIn(page)
  await expect(page.getByRole('button', { name: '新建申请' })).toBeVisible()
  await page.route('**/api/requests', (r) => r.abort())
  await page.evaluate(() => (globalThis as unknown as { preview: { pullDown(): void } }).preview.pullDown())
  await expect(page.getByText('没能打开你的申请。检查网络后再试。')).toBeVisible()
  await checkState(page, info, '加载失败', { role: '员工', fails: ['401 /api/requests', '断了 /api/requests'] })
  await page.unroute('**/api/requests')
  await page.getByRole('button', { name: '再试一次' }).tap()
  await expect(page.getByText('没能打开你的申请。检查网络后再试。')).toHaveCount(0)
})
