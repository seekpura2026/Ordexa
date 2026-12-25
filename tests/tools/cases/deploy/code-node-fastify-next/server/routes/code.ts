import type { FastifyInstance } from 'fastify'
import { sendCode } from '../../lib/code.ts'
import { pool } from '../../lib/db.ts'

export default async (app: FastifyInstance) => {
  app.post<{ Body: { phone: string } }>('/api/code', async (request, reply) => reply.code(await sendCode(pool(), request.body.phone)).send({}))
}
