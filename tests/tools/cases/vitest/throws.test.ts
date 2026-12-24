import { expect, test } from 'vitest'
test('B-112 代码抛错不是断言', () => { const f = undefined as any; expect(f()).toBe(1) })
