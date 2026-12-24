import Fastify, { type FastifyInstance } from 'fastify'

/** 只有接口，不带页面：测试用 app.inject() 直接调它，不用开端口。 */
export function buildApp(): FastifyInstance {
  const app = Fastify({ logger: process.env.NODE_ENV === 'production' })
  // 在这里登记接口，例如 app.register(healthRoutes)
  return app
}
