import { describe, expect, test } from 'vitest'
describe('B-109 编号写在 describe 里', () => { test('第一种', () => { expect(1).toBe(1) }); test('第二种', () => { expect(2).toBe(2) }) })
