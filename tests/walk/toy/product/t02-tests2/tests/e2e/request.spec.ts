import { checkState, expect, test } from '../support/page'
import { penStock } from '../support/stock'

test('B-010 员工申领 1 支笔，刷新后库存少 1、记录还在', async ({ page, request }, testInfo) => {
  await page.goto('/requests')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('申领签字笔')
  await checkState(page, testInfo, '默认', { role: '员工' })
  const before = await penStock(request)
  await page.getByLabel('数量').fill('1')
  await page.getByRole('button', { name: '提交申领' }).click()
  await expect(page.getByRole('status')).toHaveText(`申领成功，还剩 ${before - 1} 支`)
  await page.reload()
  await expect(page.getByTestId('stock')).toHaveText(`库存 ${before - 1} 支`)
  await expect(page.getByRole('listitem').last()).toHaveText('签字笔 × 1')
})

test('B-012 库存不够时申领页说清还剩几支', async ({ page }, testInfo) => {
  await page.goto('/requests')
  await expect(page.getByRole('button', { name: '提交申领' })).toBeVisible()
  await checkState(page, testInfo, '默认', { role: '员工' })
  await page.getByLabel('数量').fill('99')
  await page.getByRole('button', { name: '提交申领' }).click()
  await expect(page.getByRole('status')).toHaveText(/^库存不够，只剩 \d 支$/)
  await expect(page.getByLabel('数量')).toHaveValue('99') // 没成，填过的还在
  await checkState(page, testInfo, '库存不足', { role: '员工', fails: ['409 /api/requests'] })
})
