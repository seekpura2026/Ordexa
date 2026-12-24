import type { FastifyInstance } from 'fastify'
import pg from 'pg'

/** 每次新开一条连接：要查的就是“现在连不连得上”。连不上就抛错。 */
async function pingDatabase(): Promise<void> {
  const client = new pg.Client({ connectionString: process.env.DATABASE_URL, connectionTimeoutMillis: 2000 })
  try {
    await client.connect()
    await client.query('select 1')
  } finally {
    await client.end().catch(() => {})
  }
}

export async function healthRoutes(app: FastifyInstance) {
  app.get('/api/health', async (request, reply) => {
    try {
      await pingDatabase()
      return { status: 'ok' }
    } catch (error) {
      request.log.error(error, '健康检查连不上数据库')
      return reply.code(503).send({ status: 'database_down' })
    }
  })
}
