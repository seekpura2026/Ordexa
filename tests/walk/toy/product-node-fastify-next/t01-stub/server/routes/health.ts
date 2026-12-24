import type { FastifyInstance } from 'fastify'

export async function healthRoutes(app: FastifyInstance) {
  app.get('/api/health', async (_request, reply) => reply.code(501).send({ status: 'todo' }))
}
