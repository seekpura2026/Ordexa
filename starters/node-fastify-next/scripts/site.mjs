// 起完整的网站，一个或几个：自己的数据库、自己的假服务（scripts/fakes/，有才起）、正式构建、正式启动；停的时候连数据库一起删。e2e-server.mjs 和 open.mjs 共用。
import { spawn } from 'node:child_process'
import { connect } from 'node:net'
import { startFakes } from './fakes.mjs'
import { createTestDatabase, dropTestDatabase, runName } from './test-db.mjs'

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

/** 端口上有没有人应答。 */
export function answering(port) {
  return new Promise((resolve) => {
    const probe = connect(Number(port), '127.0.0.1')
    probe.on('connect', () => { probe.destroy(); resolve(true) })
    probe.on('error', () => resolve(false))
  })
}

/** 一直开到收到 SIGINT 或 SIGTERM。ports 是一个端口，或者几个：几个就构建一次、开几个网站，第 n 个的 ORDEXA_RUN 后面加 _w<n>，
 *  库也各用各的；第一个最后开，它能访问时全部都好了。ready 这时调用一次。任何一个自己停了，就全部停。返回退出码。 */
export async function serve(suffix, ports, ready = async () => {}) {
  const stopper = new AbortController()
  const { signal } = stopper
  let asked = false
  let failure
  for (const name of ['SIGINT', 'SIGTERM']) process.on(name, () => { asked = true; stopper.abort() })
  const fail = (error) => { failure ??= error; stopper.abort() }

  const sites = [ports].flat().map((port, n) => ({ port, url: `http://127.0.0.1:${port}`, tag: Array.isArray(ports) ? `_w${n}` : '' }))
  const [first, ...others] = sites
  const running = []
  const prepare = async (site) => {
    site.databaseUrl = await createTestDatabase(suffix + site.tag)
    site.fakes = await startFakes({ run: runName + site.tag, siteUrl: site.url })
    site.env = { ...process.env, ...site.fakes.env, DATABASE_URL: site.databaseUrl, E2E_PORT: String(site.port), ORDEXA_RUN: runName + site.tag }
  }
  const start = async (site) => {
    if (signal.aborted) return
    running.push(run(START(site.port), { ...site.env, ...START_ENV(site.port) }, signal).then((code) => {
      if (!signal.aborted) fail(new Error(`${site.url} 上的网站自己停了，退出码 ${code}`))
    }, fail))
    await untilAnswering(site.url, signal)
  }

  try {
    for (const { port } of sites) if (await answering(port)) throw new Error(`端口 ${port} 有人在用，不能拿来测`)
    await prepare(first) // 构建时也可能要读库
    const built = signal.aborted ? 1 : await run(BUILD, first.env, signal)
    if (asked || built !== 0) return asked ? 0 : built
    // 出错只记下来，等每一个都有了结果再往下走：不然收尾时还有库正在建
    await Promise.all(others.map((site) => prepare(site).then(() => start(site)).catch(fail)))
    await start(first)
    if (!signal.aborted) await ready({ url: first.url, databaseUrl: first.databaseUrl, fakes: first.fakes.list }).catch(fail)
    await Promise.all(running)
    if (asked) return 0
    throw failure
  } finally {
    await Promise.all(sites.map((site) => site.fakes?.stop()))
    await dropTestDatabase(suffix).catch((error) => console.error(`数据库没删掉：${error.message}`))
  }
}
