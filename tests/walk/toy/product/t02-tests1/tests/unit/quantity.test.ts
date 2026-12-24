import { expect, test } from 'vitest'
import { parseQuantity } from '@/lib/quantity'

test.each([[1, 1], [99, 99], [0, null], [-1, null], [1.5, null], ['3', null], [100, null]])(
  'B-005 申领数量 %s 读成 %s',
  (input, expected) => { expect(parseQuantity(input)).toBe(expected) },
)
