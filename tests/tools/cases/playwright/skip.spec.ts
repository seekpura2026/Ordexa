import { expect, test } from '@playwright/test'
test.skip('B-207 跳过', async () => { expect(1).toBe(1) })
test('B-208 预期失败', async () => { test.fail(); expect(1).toBe(2) })
