import { expect, test } from 'vitest'
import { buildApp } from '@/server/app'
import { pool } from '@/lib/db'

test('B-008 库存 5 支时同时来 20 个各要 1 支的申领，正好 5 个成功', async () => {
  await pool().query('delete from request')
  await pool().query('update item set stock = 5')
  const app = buildApp()
  const one = () => app.inject({ method: 'POST', url: '/api/requests', payload: { item: 'pen', quantity: 1 } })
  const codes = (await Promise.all(Array.from({ length: 20 }, one))).map((response) => response.statusCode)
  expect(codes.filter((code) => code === 201)).toHaveLength(5)
  expect(codes.filter((code) => code === 409)).toHaveLength(15)
  expect((await pool().query('select stock from item')).rows).toEqual([{ stock: 0 }])
})
