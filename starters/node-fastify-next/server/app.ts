import Fastify, { type FastifyInstance } from 'fastify'
import { routes } from './routes.ts'

/** 只有接口，不带页面：测试用 app.inject() 直接调它，不用开端口。接口由 routes.ts 自动收齐，加一块不改这里。 */
export function buildApp(): FastifyInstance {
  const app = Fastify({ logger: process.env.NODE_ENV === 'production' })
  app.register(routes)
  return app
}
