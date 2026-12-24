import type { FastifyInstance } from 'fastify'

export async function requestRoutes(app: FastifyInstance) {
  app.get('/api/requests', async (_request, reply) => reply.code(501).send({ error: 'todo' }))
  app.post('/api/requests', async (_request, reply) => reply.code(501).send({ error: 'todo' }))
}
