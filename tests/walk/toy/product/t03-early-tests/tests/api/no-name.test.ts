import { expect, test } from 'vitest'
import { GET, POST } from '@/app/api/requests/route'
import { pool } from '@/lib/db'

test('B-014 不写姓名也能申领，库存照样少 1', async () => {
  await pool().query('update item set stock = 5')
  const response = await POST(new Request('http://test/', { method: 'POST', body: JSON.stringify({ item: 'pen', quantity: 1 }) }))
  expect(response.status).toBe(201)
  expect((await (await GET()).json()).items).toEqual([expect.objectContaining({ id: 'pen', stock: 4 })])
})
