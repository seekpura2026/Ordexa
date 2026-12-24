import { expect, test } from '@playwright/test'
test.beforeEach(() => { throw new Error('连不上数据库') })
test('B-211 钩子里出错', async () => { expect(1).toBe(1) })
