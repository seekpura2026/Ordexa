import { expect, test } from '@playwright/test'
test.describe('重试', () => {
  test.describe.configure({ retries: 2 })
  test('B-206 重试才过', async ({}, info) => { expect(info.retry).toBe(1) })
})
