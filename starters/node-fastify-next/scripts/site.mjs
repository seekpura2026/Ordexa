// 起一个完整的网站：自己的数据库、正式构建、正式启动；停的时候连数据库一起删。e2e-server.mjs 和 open.mjs 共用。
import { spawn } from 'node:child_process'
import { createTestDatabase, dropTestDatabase } from './test-db.mjs'

const BUILD = ['node_modules/next/dist/bin/next', 'build']
const START = () => ['server/index.ts']
const START_ENV = (port) => ({ NODE_ENV: 'production', HOSTNAME: '127.0.0.1', PORT: String(port) })

/** 跑到它退出为止，返回退出码；signal 一响就停掉它，也等它真的退出。 */
function run(command, env, signal) {
  const child = spawn(process.execPath, command, { env, stdio: 'inherit' })
  const stop = () => {
    child.kill('SIGTERM')
    setTimeout(() => child.kill('SIGKILL'), 3000).unref()
  }
  if (signal.aborted) stop()
  else signal.addEventListener('abort', stop, { once: true })
  return new Promise((resolve, reject) => {
    child.on('error', reject)
    child.on('exit', (code) => resolve(code ?? 1))
  })
}

async function untilAnswering(url, signal) {
  while (!signal.aborted) {
    if (await fetch(url, { signal }).then(() => true, () => false)) return
    await new Promise((resolve) => setTimeout(resolve, 200))
  }
}

/** 一直开到收到 SIGINT 或 SIGTERM。ready 在网站能访问之后调用一次。返回退出码。 */
export async function serve(suffix, port, ready = async () => {}) {
  const stopper = new AbortController()
  const { signal } = stopper
  let asked = false
  for (const name of ['SIGINT', 'SIGTERM']) process.on(name, () => { asked = true; stopper.abort() })
  try {
    const databaseUrl = await createTestDatabase(suffix)
    const env = { ...process.env, DATABASE_URL: databaseUrl }
    const built = signal.aborted ? 1 : await run(BUILD, env, signal)
    if (asked || built !== 0) return asked ? 0 : built
    const url = `http://127.0.0.1:${port}`
    const site = run(START(port), { ...env, ...START_ENV(port) }, signal)
    let failure
    const prepare = async () => {
      await untilAnswering(url, signal)
      if (!signal.aborted) await ready({ url, databaseUrl })
    }
    await Promise.race([site, prepare().catch((error) => { failure = error; stopper.abort() })])
    const code = await site
    if (asked) return 0
    if (failure) throw failure
    return code || 1 // 没人叫它停，自己退出了，就是出错
  } finally {
    await dropTestDatabase(suffix).catch((error) => console.error(`数据库没删掉：${error.message}`))
  }
}
