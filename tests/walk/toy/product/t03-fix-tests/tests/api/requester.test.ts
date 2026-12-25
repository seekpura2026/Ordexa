import { expect, test } from 'vitest'
import { GET, POST } from '@/app/api/requests/route'
import { pool } from '@/lib/db'

test('B-013 申领时写了姓名，列表里能读到是谁要的', async () => {
  await pool().query('delete from request')
  await pool().query('update item set stock = 5')
  const response = await POST(new Request('http://test/', {
    method: 'POST', body: JSON.stringify({ item: 'pen', quantity: 1, requester: '李雷' }) }))
  expect(response.status).toBe(201)
  expect((await (await GET()).json()).requests).toEqual([expect.objectContaining({ item: 'pen', quantity: 1, requester: '李雷' })])
})

test('B-013 姓名只写了空格就当没写', async () => {
  await pool().query('delete from request')
  await pool().query('update item set stock = 5')
  await POST(new Request('http://test/', { method: 'POST', body: JSON.stringify({ item: 'pen', quantity: 1, requester: '  ' }) }))
  expect((await (await GET()).json()).requests).toEqual([expect.objectContaining({ requester: null })])
})
