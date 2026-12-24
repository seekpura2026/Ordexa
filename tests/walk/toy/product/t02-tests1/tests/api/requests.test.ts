import { beforeEach, expect, test } from 'vitest'
import { GET, POST } from '@/app/api/requests/route'
import { pool } from '@/lib/db'

beforeEach(async () => {
  await pool().query('delete from request')
  await pool().query('update item set stock = 5')
})

const ask = (body: unknown) => POST(new Request('http://test/api/requests', { method: 'POST', body: JSON.stringify(body) }))
const stock = async () => (await pool().query("select stock from item where id = 'pen'")).rows[0].stock as number

test('B-006 申领 2 支笔成功，库存从 5 变 3，列表里读得到', async () => {
  const response = await ask({ item: 'pen', quantity: 2 })
  expect(response.status).toBe(201)
  expect(await response.json()).toMatchObject({ item: 'pen', quantity: 2, left: 3 })
  expect(await stock()).toBe(3)
  const list = await (await GET()).json()
  expect(list.requests).toHaveLength(1)
  expect(list.items).toEqual([{ id: 'pen', name: '签字笔', stock: 3 }])
})

test('B-007 库存 5 支时申领 6 支被拒，库存还是 5', async () => {
  const response = await ask({ item: 'pen', quantity: 6 })
  expect(response.status).toBe(409)
  expect(await response.json()).toEqual({ error: 'out_of_stock', left: 5 })
  expect(await stock()).toBe(5)
})
