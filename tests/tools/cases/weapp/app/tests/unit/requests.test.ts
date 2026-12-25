import { expect, test } from 'vitest'
import { row } from '../../miniprogram/utils/requests'

test.each([{ quantity: 49, bulk: false }, { quantity: 50, bulk: true }])('B-011 50 件起算大宗：$quantity', ({ quantity, bulk }) => {
  expect(row({ id: '1', item: 'A4 纸', quantity, name: '李雷' })).toMatchObject({ amount: `${quantity} 件`, bulk })
})
