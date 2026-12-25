// 先把小程序编成网页，再开网站：E2E_PORTS 里每个端口一个，各有各的后端和数据。由 playwright.config.ts 启动。设了 WEAPP_BUILT 就用上次编好的，部署演练用。
// node scripts/open.mjs：给人看，挑一个空端口，后端带演示数据，按 Ctrl-C 停。
import fs from 'node:fs'
import http from 'node:http'
import path from 'node:path'
import { backends, claim } from './backend.mjs'
import { assets, build, out } from './build.mjs'

const opening = process.argv[2] === 'open'
const wanted = (process.env.E2E_PORTS || process.env.E2E_PORT || '').split(',').filter(Boolean)
if (!wanted.length && !opening) throw new Error('缺少环境变量 E2E_PORT')

const stopper = new AbortController()
for (const name of ['SIGINT', 'SIGTERM']) process.on(name, () => stopper.abort())
// Playwright 被直接杀掉时不会来叫我们停；它手里的那根管子会断，断了就自己停
const stdin = fs.fstatSync(0)
if (stdin.isSocket() || stdin.isFIFO()) {
  for (const stream of [process.stdout, process.stderr]) stream.on('error', () => {})
  process.stdin.on('end', () => stopper.abort()).resume()
}

const TYPES = { '.js': 'text/javascript', '.html': 'text/html; charset=utf-8', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif', '.webp': 'image/webp', '.svg': 'image/svg+xml', '.mp3': 'audio/mpeg', '.m4a': 'audio/mp4', '.wav': 'audio/wav' }
function page(q, s) {
  const { pathname } = new URL(q.url, 'http://x'), name = decodeURIComponent(pathname)
  const file = path.extname(name) ? [out, assets].map((dir) => path.join(dir, name)).find((f) => (f.startsWith(out + path.sep) || f.startsWith(assets + path.sep)) && fs.existsSync(f)) : path.join(out, 'index.html')
  if (!file || !(path.extname(file) in TYPES)) { s.writeHead(404); return s.end() }
  s.writeHead(200, { 'content-type': TYPES[path.extname(file)] }); fs.createReadStream(file).pipe(s)
}

let behind, code = 0
try {
  const ports = []
  for (const port of wanted.length ? wanted : [0]) ports.push(await claim(Number(port)))
  if (process.env.WEAPP_BUILT) { if (!fs.existsSync(path.join(out, 'index.html'))) throw new Error('WEAPP_BUILT 是用编好的那份，可是还没编：先 node scripts/rehearse.mjs build') }
  else await build()
  behind = await backends(ports.length, opening, stopper.signal)
  if (!stopper.signal.aborted) {
    // 第一个最后开：它能访问时全部都好了
    for (const n of ports.map((_, i) => i).reverse()) await new Promise((done, fail) => {
      http.createServer((q, s) => (q.url.startsWith('/api/') || q.headers['x-preview'] ? behind.handlers[n](q, s) : page(q, s))).on('error', fail).listen(ports[n], '127.0.0.1', done)
    })
    console.log(`浏览器替身开着（不是微信）：${ports.map((port) => `http://127.0.0.1:${port}`).join(' ')}；接口：${behind.what}`)
    if (opening) console.log('按 Ctrl-C 停。')
    const fell = await Promise.race([behind.stopped, new Promise((done) => stopper.signal.addEventListener('abort', () => done('asked')))])
    if (fell !== 'asked') throw new Error(`后端自己停了，退出码 ${fell}`)
  }
} catch (error) {
  if (!stopper.signal.aborted) { console.error(error.message); code = 1 }
}
await behind?.stop()
process.exit(code)
