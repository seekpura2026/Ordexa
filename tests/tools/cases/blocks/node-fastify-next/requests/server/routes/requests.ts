import type { FastifyInstance } from 'fastify'
import { pool } from '../../lib/db.ts'
import { listRequests } from '../../lib/request-list.ts'
import { enter, whoOf } from '../enter.ts'

const body = { type: 'object', required: ['item', 'quantity'], properties: { item: { type: 'string' }, quantity: { type: 'integer', minimum: 1 } } }

export default async function (app: FastifyInstance) {
  app.get('/api/requests', { onRequest: enter('listRequests') }, async (request) => ({ items: await listRequests(whoOf(request)) }))

  app.get<{ Params: { id: string } }>('/api/requests/:id', { onRequest: enter('getRequest') }, async (request, reply) => {
    const { rows } = await pool().query('select id::text, item, quantity from request where id::text = $1', [request.params.id])
    return rows[0] ?? reply.code(404).send({ error: 'not_found' })
  })

  app.post<{ Body: { item: string; quantity: number } }>('/api/requests', { onRequest: enter('createRequest'), schema: { body } }, async (request, reply) => {
    const { item, quantity } = request.body
    const { rows } = await pool().query('insert into request (staff_id, item, quantity) values ($1, $2, $3) returning id::text', [whoOf(request).id, item, quantity])
    return reply.code(201).send({ id: rows[0].id, item, quantity })
  })
}
