// 页面测试时 /api 转给谁。按这个次序找：
// 1. API_URLS：已经开着的后端，逗号隔开，一个端口一个。
// 2. 后端项目：WEAPP_BACKEND 指的目录，没设就是上一层（小程序放在 weapp/ 里的时候）。用它自己的 scripts/e2e-server.mjs 正式构建、
//    正式启动，一个端口一个网站、一个库；open 时用它的 scripts/open.mjs，带演示数据和账号。
// 3. tests/fake-api.mjs：后端是别人的、测试时调不到，才写这个。export default () => (request, response) => {…}，每个端口一份数据。
// 4. 都没有：/api 一律 502，说没有后端。
import { spawn } from 'node:child_process'
import fs from 'node:fs'
import http from 'node:http'
import net from 'node:net'
import path from 'node:path'
import { pathToFileURL } from 'node:url'

const root = path.resolve(import.meta.dirname, '..')
const say = (s, code, body) => { s.writeHead(code, { 'content-type': 'application/json; charset=utf-8' }); s.end(JSON.stringify(body)) }

/** 占一下再放开，拿到一个空端口；说好的端口有人在用就报错。 */
export const claim = (port = 0) => new Promise((done, fail) => {
  const probe = net.createServer()
  probe.on('error', () => fail(new Error(`端口 ${port} 有人在用，不能拿来测`)))
  probe.listen(port, '127.0.0.1', () => { const got = probe.address().port; probe.close(() => done(got)) })
})

/** 小程序发来的（带 x-preview），照微信的样子：浏览器自己加的头去掉，cookie 换回真的头。测试自己发的原样。 */
function asked(headers) {
  if (!headers['x-preview']) return { ...headers }
  const cookie = headers['x-preview-cookie']
  const rest = Object.fromEntries(Object.entries(headers).filter(([k]) => !/^(origin|referer|cookie|sec-.*|x-preview.*|accept-language)$/.test(k)))
  return { ...rest, referer: 'https://servicewechat.com/touristappid/0/page-frame.html', ...(cookie && { cookie: decodeURIComponent(cookie) }) }
}
/** 回给小程序的 set-cookie 换一个名字：浏览器不许脚本读它，微信给。 */
function told(q, { 'set-cookie': cookies, ...rest } = {}) {
  if (!cookies) return rest
  return q.headers['x-preview'] || q.preview ? { ...rest, 'x-preview-set-cookie': encodeURIComponent(JSON.stringify([cookies].flat())) } : { ...rest, 'set-cookie': cookies }
}
const forward = (base) => (q, s) => {
  const ask = http.request(base + q.url, { method: q.method, headers: { ...asked(q.headers), host: new URL(base).host } }, (r) => { s.writeHead(r.statusCode, told(q, r.headers)); r.pipe(s) })
  ask.on('error', (e) => { if (!s.headersSent) say(s, 502, { code: 'BACKEND_DOWN', message: `后端没有回话：${e.message}` }); else s.destroy() })
  q.pipe(ask)
}
/** 假接口照平常的写法读 cookie、写 set-cookie，不用知道有替身这回事。 */
const pretend = (handler) => (q, s) => {
  const write = s.writeHead.bind(s)
  q.preview = !!q.headers['x-preview']
  q.headers = asked(q.headers)
  s.writeHead = (code, headers) => write(code, told(q, headers))
  Promise.resolve().then(() => handler(q, s)).catch((e) => { console.error('假接口出错：', e); if (!s.headersSent) say(s, 500, { code: 'FAKE_API', message: e.message }) })
}

/** count 个端口各用哪个后端。返回 {what, handlers, stop, stopped}；stopped 只在后端自己倒下时有结果。 */
export async function backends(count, opening, signal) {
  const never = new Promise(() => {}), none = { stop: async () => {}, stopped: never }
  const given = (process.env.API_URLS ?? '').split(',').filter(Boolean)
  if (given.length) {
    if (given.length < count) throw new Error(`要开 ${count} 个网站，API_URLS 只有 ${given.length} 个：几路测试不能共用一份数据，加 ORDEXA_WORKERS=${given.length}，或者 E2E_PORTS 少给几个`)
    return { ...none, what: `已经开着的后端 ${given.join('、')}`, handlers: given.map((url) => forward(url.replace(/\/$/, ''))) }
  }
  const home = path.resolve(process.env.WEAPP_BACKEND ?? path.join(root, '..'))
  if (fs.existsSync(path.join(home, 'scripts/e2e-server.mjs')) && fs.existsSync(path.join(home, 'scripts/site.mjs'))) return start(home, count, opening, signal)
  if (process.env.WEAPP_BACKEND) throw new Error(`WEAPP_BACKEND=${home} 里没有 scripts/e2e-server.mjs：它要是 node-next 或 node-fastify-next 搭的后端`)
  const fake = path.join(root, 'tests/fake-api.mjs')
  if (fs.existsSync(fake)) { const { default: make } = await import(pathToFileURL(fake).href); return { ...none, what: '假接口 tests/fake-api.mjs，没有连真后端', handlers: Array.from({ length: count }, () => pretend(make())) } }
  return { ...none, what: '没有后端', handlers: Array(count).fill((q, s) => say(s, 502, { code: 'NO_BACKEND', message: '没有后端：见 preview/backend.mjs' })) }
}

async function start(home, count, opening, signal) {
  const ports = []
  for (let n = 0; n < count; n++) ports.push(await claim())
  const env = { ...process.env, E2E_PORT: String(ports[0]), E2E_PORTS: ports.join(',') }
  const script = opening ? 'scripts/open.mjs' : 'scripts/e2e-server.mjs'
  if (opening) { delete env.E2E_PORTS; console.log('下面先开后端，它说的“系统开着”是后端的网址；小程序的网址最后打印。') }
  // 它的标准输入接着我们：我们被直接杀掉，管子断了，它自己会停、会删库。open.mjs 不看管子，替它带上 leash.mjs
  const child = spawn(process.execPath, [...(opening ? ['--import', new URL('leash.mjs', import.meta.url).href] : []), script], { cwd: home, env, stdio: ['pipe', opening ? 'pipe' : 'inherit', 'inherit'] })
  let ready = !opening // open 放好演示数据才算开好
  child.stdout?.on('data', (data) => { process.stdout.write(data); if (String(data).includes('系统开着')) ready = true })
  let over, asked = false
  const ended = new Promise((done) => { child.on('error', done); child.on('exit', (code) => done(code)) }).then((code) => { over = code ?? 1; return code })
  const stop = async () => { asked = true; if (over === undefined) child.kill('SIGTERM'); await ended }
  const urls = ports.map((port) => `http://127.0.0.1:${port}`)
  while (!signal.aborted) {
    if (over !== undefined) throw new Error(`后端没起来，退出码 ${over}：${path.join(home, script)}`)
    if (ready && await fetch(urls[0], { signal }).then(() => true, () => false)) break // 它最后开第一个
    await new Promise((done) => setTimeout(done, 200))
  }
  return { what: `真后端 ${home}`, handlers: urls.map(forward), stop, stopped: ended.then((code) => (asked ? new Promise(() => {}) : code)) }
}
