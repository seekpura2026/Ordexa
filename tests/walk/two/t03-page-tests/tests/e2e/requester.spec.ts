import { checkState, expect, test } from '../support/page'

test('B-023 申领记录里看得到是谁领的', async ({ page, request }, testInfo) => {
  expect((await request.post('/api/requests', { data: { item: 'pen', quantity: 1, requester: '韩梅梅' } })).status()).toBe(201)
  await page.goto('/requests')
  await expect(page.getByRole('listitem').filter({ hasText: '韩梅梅' }).last()).toHaveText('签字笔 × 1，韩梅梅')
  await checkState(page, testInfo, '默认', { role: '员工' })
})
