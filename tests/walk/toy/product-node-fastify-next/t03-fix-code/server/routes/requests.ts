import type { FastifyInstance } from 'fastify'
import { pool } from '../../lib/db.ts'
import { parseQuantity } from '../../lib/quantity.ts'

// 扣库存和写记录在一条语句里：同时来多少人，都不会扣成负数。
const TAKE = `
  with taken as (
    update item set stock = stock - $2 where id = $1 and stock >= $2 returning id, stock
  ), created as (
    insert into request (item_id, quantity, requester) select id, $2, $3 from taken returning id
  )
  select created.id::text, taken.stock from created, taken`

export async function requestRoutes(app: FastifyInstance) {
  app.get('/api/requests', async () => {
    const items = await pool().query('select id, name, stock from item order by id')
    const requests = await pool().query('select id::text, item_id as item, quantity, requester from request order by id')
    return { items: items.rows, requests: requests.rows }
  })

  app.post<{ Body: { item?: unknown; quantity?: unknown; requester?: unknown } | null }>('/api/requests', async (request, reply) => {
    const { item, quantity: raw, requester } = request.body ?? {}
    const quantity = parseQuantity(raw)
    if (quantity === null || typeof item !== 'string') return reply.code(400).send({ error: 'bad_request' })

    const done = await pool().query(TAKE, [item, quantity, typeof requester === 'string' ? requester.trim() || null : null])
    if (done.rowCount === 0) {
      const left = (await pool().query('select stock from item where id = $1', [item])).rows[0]?.stock ?? 0
      return reply.code(409).send({ error: 'out_of_stock', left })
    }
    return reply.code(201).send({ id: done.rows[0].id, item, quantity, left: done.rows[0].stock })
  })
}
