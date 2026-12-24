import { expect, test } from 'vitest'
import { POST } from '@/app/api/requests/route'
import { pool } from '@/lib/db'

test('B-008 库存 5 支时同时来 20 个各要 1 支的申领，正好 5 个成功', async () => {
  await pool().query('delete from request')
  await pool().query('update item set stock = 5')
  const one = () => POST(new Request('http://test/', { method: 'POST', body: JSON.stringify({ item: 'pen', quantity: 1 }) }))
  const codes = (await Promise.all(Array.from({ length: 20 }, one))).map((response) => response.status)
  expect(codes.filter((code) => code === 201)).toHaveLength(5)
  expect(codes.filter((code) => code === 409)).toHaveLength(15)
  expect((await pool().query('select stock from item')).rows).toEqual([{ stock: 0 }])
})
