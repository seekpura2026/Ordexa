// 唯一的入口：/api 归 Fastify，其余交给 Next.js。一个进程，一个端口。
import next from 'next'
import { runJobs } from '../lib/run-jobs.ts'
import { buildApp } from './app.ts'
import { jobs } from './jobs.ts'

const host = process.env.HOSTNAME ?? '127.0.0.1'
const port = Number(process.env.PORT ?? 3000)

const web = next({ dev: process.env.NODE_ENV !== 'production', hostname: host, port })
await web.prepare()
const handle = web.getRequestHandler()

const app = buildApp()
app.register(async (pages) => {
  // 页面请求的正文留给 Next.js 自己读
  pages.removeAllContentTypeParsers()
  pages.addContentTypeParser('*', (_request, _payload, done) => done(null))
  pages.all('/*', async (request, reply) => {
    reply.hijack()
    await handle(request.raw, reply.raw)
  })
})
app.all('/api/*', async (_request, reply) => reply.code(404).send({ error: 'not_found' }))

for (const signal of ['SIGINT', 'SIGTERM'] as const) {
  process.once(signal, () => { void app.close().then(() => process.exit(0)) })
}
await app.listen({ host, port })
runJobs(jobs)
