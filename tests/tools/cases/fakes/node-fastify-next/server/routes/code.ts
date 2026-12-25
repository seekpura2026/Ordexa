import type { FastifyInstance } from 'fastify'
import { sendCode } from '../../lib/sms.ts'

export default async (app: FastifyInstance) => {
  app.post<{ Body: { phone: string } }>('/api/code', async (request, reply) => reply.code(await sendCode(request.body.phone)).send({}))
}
