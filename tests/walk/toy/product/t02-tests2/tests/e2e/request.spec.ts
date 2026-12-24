import { expect, test } from '@playwright/test'
import { penStock } from '../support/stock'

test('B-010 员工申领 1 支笔，刷新后库存少 1、记录还在', async ({ page, request }) => {
  await page.goto('/requests')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('申领签字笔')
  const before = await penStock(request)
  await page.getByLabel('数量').fill('1')
  await page.getByRole('button', { name: '提交申领' }).click()
  await expect(page.getByRole('status')).toHaveText(`申领成功，还剩 ${before - 1} 支`)
  await page.reload()
  await expect(page.getByTestId('stock')).toHaveText(`库存 ${before - 1} 支`)
  await expect(page.getByRole('listitem').last()).toHaveText('签字笔 × 1')
})
