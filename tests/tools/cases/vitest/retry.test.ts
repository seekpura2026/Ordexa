import { expect, test } from 'vitest'
let n = 0
test('B-102 重试才过', { retry: 2 }, () => { n += 1; expect(n).toBe(2) })
