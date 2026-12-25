import { checkState, expect, test } from '../support/page'

test('B-022 领用人页看得到每人领了几支', async ({ page, request }, testInfo) => {
  expect((await request.post('/api/requests', { data: { item: 'pen', quantity: 1 } })).status()).toBe(201)
  await page.goto('/takers')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('领用人')
  await expect(page.getByRole('listitem').last()).toHaveText(/ \d+ 支$/)
  await checkState(page, testInfo, '默认', { role: '员工' })
})
