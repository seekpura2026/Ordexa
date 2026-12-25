import type { FastifyInstance, FastifyPluginAsync } from 'fastify'
import { filesIn } from './files.ts'

// 接口：一块业务一个文件 server/routes/<块>.ts，export default async (app) => { app.get(…) }，这里自动收齐。
const files = await filesIn<{ default?: FastifyPluginAsync }>('routes')

/** 每一块各在自己的 register 里，加的钩子不影响别的块。两块写了同一个网址，报错说清是哪两个文件。 */
export async function routes(app: FastifyInstance): Promise<void> {
  const from = new Map<string, string>()
  for (const [file, { default: plugin }] of Object.entries(files)) {
    if (typeof plugin !== 'function') throw new Error(`接口：${file} 没有 export default 一个函数`)
    await app.register(async (block) => {
      block.addHook('onRoute', ({ method, url }) => {
        for (const one of [method].flat().filter((name) => name !== 'HEAD')) { // HEAD 是 Fastify 跟着 GET 自己加的
          const name = `${one} ${url}`
          if (from.has(name)) throw new Error(`接口里有两个“${name}”：${from.get(name)} 和 ${file}。一个网址只归一块，改掉其中一个`)
          from.set(name, file)
        }
      })
      await plugin(block, {})
    })
  }
}
