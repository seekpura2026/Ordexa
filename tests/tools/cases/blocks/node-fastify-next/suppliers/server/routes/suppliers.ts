import type { FastifyInstance } from 'fastify'
import { pool } from '../../lib/db.ts'
import { enter } from '../enter.ts'

const body = { type: 'object', required: ['name'], properties: { name: { type: 'string', minLength: 1 } } }

export default async function (app: FastifyInstance) {
  app.get('/api/suppliers', { onRequest: enter('listSuppliers') }, async () => ({ items: (await pool().query('select id::text, name from supplier order by name')).rows }))

  app.post<{ Body: { name: string } }>('/api/suppliers', { onRequest: enter('createSupplier'), schema: { body } }, async (request, reply) => {
    await pool().query('insert into supplier (name) values ($1)', [request.body.name])
    return reply.code(201).send({ name: request.body.name })
  })
}
