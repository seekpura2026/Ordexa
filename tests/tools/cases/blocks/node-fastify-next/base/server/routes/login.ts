import type { FastifyInstance } from 'fastify'
import { logIn } from '../../lib/who.ts'

export default async function (app: FastifyInstance) {
  app.post<{ Body: { login?: string } | null }>('/api/login', async (request, reply) => {
    const cookie = await logIn(request.body?.login)
    return cookie ? reply.header('set-cookie', cookie).send({}) : reply.code(400).send({ error: 'bad_login' })
  })
}
