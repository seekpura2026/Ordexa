import { beforeEach, expect, test } from 'vitest'
import { POST } from '@/app/api/requests/route'
import { GET } from '@/app/api/takers/route'
import { pool } from '@/lib/db'

beforeEach(async () => {
  await pool().query('delete from request')
  await pool().query('update item set stock = 5')
})

const takers = async () => {
  const response = await GET()
  expect(response.status).toBe(200)
  return (await response.json()).takers
}

test('B-020 每人领了几支加在一起', async () => {
  await pool().query("insert into request (item_id, quantity, requester) values ('pen', 1, '李雷'), ('pen', 2, '李雷'), ('pen', 1, null)")
  expect(await takers()).toEqual([{ name: '李雷', total: 3 }, { name: null, total: 1 }])
})

test('B-021 韩梅梅申领 2 支以后，领用人里有她', async () => {
  const asked = await POST(new Request('http://test/', { method: 'POST', body: JSON.stringify({ item: 'pen', quantity: 2, requester: '韩梅梅' }) }))
  expect(asked.status).toBe(201)
  expect(await takers()).toEqual([{ name: '韩梅梅', total: 2 }])
})
