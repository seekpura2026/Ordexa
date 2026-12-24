import type { FastifyInstance } from 'fastify'
import { pool } from '../../lib/db.ts'
import { parseQuantity } from '../../lib/quantity.ts'

export async function requestRoutes(app: FastifyInstance) {
  app.get('/api/requests', async () => {
    const items = await pool().query('select id, name, stock from item order by id')
    const requests = await pool().query('select id::text, item_id as item, quantity from request order by id')
    return { items: items.rows, requests: requests.rows }
  })

  app.post<{ Body: { item?: unknown; quantity?: unknown } | null }>('/api/requests', async (request, reply) => {
    const { item, quantity: raw } = request.body ?? {}
    const quantity = parseQuantity(raw)
    if (quantity === null || typeof item !== 'string') return reply.code(400).send({ error: 'bad_request' })

    const stock = (await pool().query('select stock from item where id = $1', [item])).rows[0]?.stock ?? 0
    if (stock < quantity) return reply.code(409).send({ error: 'out_of_stock', left: stock })
    await pool().query('update item set stock = stock - $2 where id = $1', [item, quantity])
    const created = await pool().query('insert into request (item_id, quantity) values ($1, $2) returning id::text', [item, quantity])
    return reply.code(201).send({ id: created.rows[0].id, item, quantity, left: stock - quantity })
  })
}
