import { expect, test } from 'vitest'
test.each([[1, 1], [2, 2], [3, 4]])('B-110 数量 %i 得 %i', (a, b) => { expect(a).toBe(b) })
