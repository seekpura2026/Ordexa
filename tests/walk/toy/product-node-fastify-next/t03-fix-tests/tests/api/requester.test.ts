import { expect, test } from 'vitest'
import { buildApp } from '@/server/app'
import { pool } from '@/lib/db'

test('B-013 申领时写了姓名，列表里能读到是谁要的', async () => {
  await pool().query('delete from request')
  await pool().query('update item set stock = 5')
  const app = buildApp()
  const response = await app.inject({ method: 'POST', url: '/api/requests', payload: { item: 'pen', quantity: 1, requester: '李雷' } })
  expect(response.statusCode).toBe(201)
  expect((await app.inject({ url: '/api/requests' })).json().requests).toEqual([expect.objectContaining({ item: 'pen', quantity: 1, requester: '李雷' })])
})

test('B-013 姓名只写了空格就当没写', async () => {
  await pool().query('delete from request')
  await pool().query('update item set stock = 5')
  const app = buildApp()
  await app.inject({ method: 'POST', url: '/api/requests', payload: { item: 'pen', quantity: 1, requester: '  ' } })
  expect((await app.inject({ url: '/api/requests' })).json().requests).toEqual([expect.objectContaining({ requester: null })])
})
