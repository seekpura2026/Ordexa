import Fastify, { type FastifyInstance } from 'fastify'
import { healthRoutes } from './routes/health.ts'
import { requestRoutes } from './routes/requests.ts'

/** 只有接口，不带页面：测试用 app.inject() 直接调它，不用开端口。 */
export function buildApp(): FastifyInstance {
  const app = Fastify({ logger: process.env.NODE_ENV === 'production' })
  app.register(healthRoutes)
  app.register(requestRoutes)
  return app
}
