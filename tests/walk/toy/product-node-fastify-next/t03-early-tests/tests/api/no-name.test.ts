import { expect, test } from 'vitest'
import { buildApp } from '@/server/app'
import { pool } from '@/lib/db'

test('B-014 不写姓名也能申领，库存照样少 1', async () => {
  await pool().query('update item set stock = 5')
  const app = buildApp()
  const response = await app.inject({ method: 'POST', url: '/api/requests', payload: { item: 'pen', quantity: 1 } })
  expect(response.statusCode).toBe(201)
  expect((await app.inject({ url: '/api/requests' })).json().items).toEqual([expect.objectContaining({ id: 'pen', stock: 4 })])
})
