import { expect, test } from '@playwright/test'
import { loginAs } from '../support/login'

test('B-403 员工的菜单里有“我的申请”，没有“供应商”', async ({ page, context }) => {
  const [name, value] = (await loginAs('员工')).cookie.split('=')
  await context.addCookies([{ name, value, url: `http://127.0.0.1:${process.env.E2E_PORT}` }])
  await page.goto('/')
  await expect(page.getByRole('navigation', { name: '菜单' }).getByRole('link')).toHaveText(['我的申请'])
  await page.getByRole('link', { name: '我的申请' }).click()
  await expect(page.getByText('还没有申请')).toBeVisible()
  await page.getByRole('button', { name: '有什么' }).click()
  await expect(page.getByRole('status')).toHaveText('一共 2 页')
})
