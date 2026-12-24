import { expect, test } from 'vitest'
test.only('B-104 只跑这条', () => { expect(1).toBe(1) })
test('B-105 被 only 挡住', () => { expect(1).toBe(2) })
