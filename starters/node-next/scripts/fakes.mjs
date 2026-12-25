// 外面服务的替身（短信、支付），只给开发、测试、试用，不进正式镜像。一个服务一个文件 scripts/fakes/<名字>.mjs，这里自动收齐；加一个不改这个文件。
//
// 每个文件：
//   export const name = '短信'      打印给人看的
//   export const env = 'SMS_URL'    网站从哪个环境变量读它的地址
//   export const also = { SMS_KEY: 'test' }   可以不写：网站还要的变量，例如密钥。没配密钥就不发的，少了它假服务收不到东西
//   export default async (request, { received, siteUrl }) => ({ status: 200, body: { ok: true } })
//
// request 是 { at, method, path, headers, body, raw }，body 是 JSON 就已经解开。received 是这个网站到现在发给它的，这一次的在最后。
// 要演拒绝就看号码、金额回别的 status；要演超时就等久一点再返回。支付要回头通知的，用 siteUrl 去调（接口测试里没有网站，是空的）。
//
// 谁启动：site.mjs（浏览器测试和 open）、tests/support/worker-database.ts（接口测试）、deploy/rehearse.sh（部署演练）。一个网站、一个测试进程各有自己的一份，不会串。
// 看收到了什么：测试里 await received('sms')，名字是文件名；人打开 open 打印的地址。
import { readdir, readFile, rm, writeFile } from 'node:fs/promises'
import { createServer } from 'node:http'
import { tmpdir } from 'node:os'
import path from 'node:path'

const folder = new URL('./fakes/', import.meta.url)
/** 网站和测试不在一个进程，地址写在这里传过去。 */
const noteOf = (run) => path.join(tmpdir(), `ordexa-fakes-${run}.json`)

/** 都开起来。env 交给网站，地址和 also 都在里面；list 是 [{ file, name, env, url }]。没有 scripts/fakes/ 就什么都不做。
 *  run：别的进程要来看，就写网站的 ORDEXA_RUN。first：在演练的容器里跑，端口从它往后排，别的容器连得到。 */
export async function startFakes({ run, siteUrl, first } = {}) {
  const files = (await readdir(folder).catch((error) => { if (error.code === 'ENOENT') return []; throw error })).filter((file) => file.endsWith('.mjs')).sort()
  const env = {}, from = {}, list = [], servers = []
  const give = (variable, value, file) => {
    if (variable in env && env[variable] !== value) throw new Error(`假服务里有两个 ${variable}，值不一样：scripts/fakes/${from[variable]} 和 ${file}。改掉其中一个`)
    env[variable] = value
    from[variable] = file
  }
  const stop = async () => {
    for (const server of servers) { server.close(); server.closeAllConnections() }
    if (run && list.length) await rm(noteOf(run), { force: true })
  }
  try {
    for (const file of files) {
      const { name, env: variable, also = {}, default: answer } = await import(new URL(file, folder).href)
      if (!name || !variable || typeof answer !== 'function') throw new Error(`假服务：scripts/fakes/${file} 要写 name、env，再 export default 一个函数`)
      const server = serverOf(file, answer, siteUrl)
      await new Promise((resolve, reject) => server.on('error', reject).listen(first ? first + servers.length : 0, first ? '0.0.0.0' : '127.0.0.1', resolve)) // 平常端口由系统给，几路同时跑不会撞
      if (!first) server.unref()
      servers.push(server)
      const url = `http://127.0.0.1:${server.address().port}`
      give(variable, url, file)
      for (const [key, value] of Object.entries(also)) give(key, String(value), file)
      list.push({ file: file.replace(/\.mjs$/, ''), name, env: variable, url })
    }
    if (list.length) env.ORDEXA_FAKES = JSON.stringify(Object.fromEntries(list.map(({ file, url }) => [file, url])))
    if (run && list.length) await writeFile(noteOf(run), env.ORDEXA_FAKES)
  } catch (error) {
    await stop()
    throw error
  }
  return { env, list, stop }
}

function serverOf(file, answer, siteUrl) {
  const received = []
  return createServer(async (request, response) => {
    const say = (status, body) => response.writeHead(status, { 'content-type': 'application/json; charset=utf-8' }).end(JSON.stringify(body, null, 2))
    if (request.method === 'GET' && request.url === '/received') return say(200, received.map(({ at, method, path, body }) => ({ at, method, path, body })))
    try {
      const chunks = []
      for await (const chunk of request) chunks.push(chunk)
      const raw = Buffer.concat(chunks).toString()
      let body = raw
      try { body = JSON.parse(raw) } catch { /* 不是 JSON，原样给 */ }
      const one = { at: new Date().toISOString(), method: request.method, path: request.url, headers: request.headers, body, raw }
      received.push(one)
      const reply = await answer(one, { received, siteUrl }) ?? {}
      say(reply.status ?? 200, reply.body ?? {})
    } catch (error) {
      console.error(`假服务 scripts/fakes/${file} 出错：`, error)
      if (!response.headersSent) say(500, { error: String(error) })
    }
  })
}

/** 这个测试进程的网站发给某个假服务的，先来的在前：[{ at, method, path, body }]。验证码刚点完可能还没到，用 expect.poll 等。
 * @returns {Promise<{ at: string, method: string, path: string, body: any }[]>} */
export async function received(file) {
  const urls = JSON.parse(process.env.ORDEXA_FAKES ?? await readFile(noteOf(process.env.ORDEXA_RUN), 'utf8').catch(() => '{}'))
  if (!urls[file]) throw new Error(`没有开着的假服务 ${file}：要有 scripts/fakes/${file}.mjs`)
  return (await fetch(`${urls[file]}/received`)).json()
}
