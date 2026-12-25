import type { FastifyInstance } from 'fastify'
import { known } from '../../lib/code.ts'
import { pool } from '../../lib/db.ts'

export default async (app: FastifyInstance) => {
  app.addHook('onRequest', async (request, reply) => {
    if (request.url === '/api/notes' && !await known(pool(), request.headers.authorization)) return reply.code(401).send({})
  })
  /** 连不上、没建表，都是 503。 */
  app.get('/api/health', async (_, reply) => {
    try {
      await pool().query('select text from note limit 1')
      return { status: 'ok' }
    } catch {
      return reply.code(503).send({ status: 'not_ready' })
    }
  })
  app.get('/api/notes', async () => (await pool().query('select text from note')).rows)
  app.post('/api/notes', async (_, reply) => {
    await pool().query("insert into note (text) values ('留着')")
    return reply.code(201).send({})
  })
}
