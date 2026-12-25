// 只有小程序时的部署演练，deploy.json 里的步骤都从这里走。演练的是能不能装上、停掉、升级、退回：
// “服务器”是编译好的浏览器替身，“手机”是 {dir} 里一份浏览器的用户目录，wx.setStorage 存的都在里面，换版本不动它。
// 真正的上传、提审、发布要负责人给 AppID 和上传密钥，这里不做，也不算做过。
import { spawn, execFileSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { pathToFileURL } from 'node:url'
import { chromium } from '@playwright/test'

const [step, dir, port, version] = process.argv.slice(2)
const root = path.resolve(import.meta.dirname, '..')
const need = (value, what) => { if (!value) throw new Error(`用法：node scripts/rehearse.mjs ${step} <目录> <端口> <版本>，缺${what}`); return value }
const home = step === 'build' ? '' : path.join(path.resolve(need(dir, '目录')), 'weapp'), notes = path.join(home, 'state.json')
const load = () => (fs.existsSync(notes) ? JSON.parse(fs.readFileSync(notes, 'utf8')) : { versions: {} })
const save = (state) => { fs.mkdirSync(home, { recursive: true }); fs.writeFileSync(notes, JSON.stringify(state, null, 1)) }
const wait = (ms) => new Promise((done) => setTimeout(done, ms))
const url = () => `http://127.0.0.1:${need(port, '端口')}/`
/** 还是我们开的那个。进程号会被系统再用，所以看它在跑什么。 */
const alive = (pid) => { try { return !!pid && execFileSync('ps', ['-o', 'command=', '-p', String(pid)], { encoding: 'utf8' }).includes('preview/serve.mjs') } catch { return false } }

async function stop() {
  const state = load(), { pid } = state
  if (alive(pid)) {
    process.kill(pid, 'SIGTERM')
    for (let n = 0; n < 100 && alive(pid); n++) await wait(100)
    if (alive(pid)) throw new Error(`进程 ${pid} 10 秒没停下来`)
  }
  if (pid) save({ ...state, pid: undefined })
}
/** 开某一版。那一版的代码在哪个目录，是它自己 up 或 upgrade 时记下的。 */
async function start(name) {
  const state = load(), where = state.versions[name]
  if (!where) throw new Error(`没有装过 ${name} 这一版`)
  await stop()
  const log = path.join(home, 'serve.log'), out = fs.openSync(log, 'a')
  const child = spawn(process.execPath, ['preview/serve.mjs'], { cwd: where, detached: true, stdio: ['ignore', out, out], env: { ...process.env, E2E_PORTS: '', E2E_PORT: need(port, '端口'), WEAPP_BUILT: '1' } })
  let code
  child.on('exit', (c) => { code = c ?? 1 })
  save({ ...load(), now: name, pid: child.pid })
  for (let n = 0; n < 150; n++) {
    if (code !== undefined) throw new Error(`替身没开起来：\n${fs.readFileSync(log, 'utf8').slice(-1500)}`)
    if (await fetch(url()).then((r) => r.ok, () => false)) { child.unref(); console.log(`${name} 开着：${url()}（浏览器替身，不是微信）`); return }
    await wait(200)
  }
  await stop()
  throw new Error('替身 30 秒没开起来')
}
const install = () => { const state = load(); state.versions[need(version, '版本')] = root; save(state) }

/** 用 {dir} 里那只“手机”打开首页，看到主内容，再做 work。 */
async function phone(work = async () => {}) {
  const context = await chromium.launchPersistentContext(path.join(home, 'phone'), { viewport: { width: 375, height: 667 }, isMobile: true, hasTouch: true, locale: 'zh-CN' })
  try {
    const page = context.pages()[0] ?? await context.newPage(), wrong = []
    page.on('pageerror', (e) => wrong.push(e.message))
    await page.goto(url(), { timeout: 15_000 })
    const main = page.locator('[data-main]').filter({ visible: true, hasText: /\S/ }).first()
    await main.waitFor({ timeout: 15_000 }).catch(() => { throw new Error('首页 15 秒没看到主内容（data-main）') })
    const said = await work(page) ?? (await main.innerText()).replace(/\s+/g, ' ').slice(0, 80)
    if (wrong.length) throw new Error(`页面出错：${wrong.join('；')}`)
    return said
  } finally { await context.close() }
}
const stored = async (name) => {
  const file = path.join(root, 'scripts/stored.mjs')
  if (!fs.existsSync(file)) throw new Error('没有 scripts/stored.mjs：手机里存东西的，导出 mark(page) 和 read(page)，从页面写、从页面读；不存的，在 deploy.json 的 not_needed 写 mark、read')
  return phone((await import(pathToFileURL(file).href))[name])
}

/** 换版本，前后各读一遍手机里存的，不一样就不过。手机里还没有东西就先写一个。原来那一版还不会存的，没有东西可比，说一声。 */
async function change(to) {
  const { now, versions } = load(), can = fs.existsSync(path.join(versions[now] ?? '', 'scripts/stored.mjs'))
  if (can && !await stored('read')) await stored('mark')
  const before = can ? await stored('read') : ''
  if (can && !before) throw new Error('mark 之后 read 什么都没读到，换版本前后没有东西可比')
  await start(to)
  if (!can) return console.log('手机里存的东西没有比：原来那一版没有 scripts/stored.mjs')
  const after = await stored('read')
  if (after !== before) throw new Error(`换成 ${to} 以后，手机里存的不一样了。之前：${before}；之后：${after || '没有了'}`)
  console.log(`手机里存的没有变：${after}`)
}

const steps = {
  build: async () => (await import('../preview/build.mjs')).build(),
  up: () => { install(); return start(version) },
  smoke: async () => console.log(`首页看得到：${await phone()}`),
  mark: () => stored('mark'),
  read: async () => console.log(await stored('read')),
  restart: () => start(load().now),
  upgrade: () => { install(); return change(version) },
  rollback: () => change(need(version, '版本')),
  stop,
  down: async () => { await stop(); fs.rmSync(home, { recursive: true, force: true }) },
}
try {
  if (!Object.hasOwn(steps, step)) throw new Error(`没有 ${step} 这一步，有的是 ${Object.keys(steps).join('、')}`)
  await steps[step]()
  if (step === 'up' || step === 'upgrade') console.log('没跑：真正的上传、提审、发布，要负责人给 AppID 和上传密钥')
  process.exit(0)
} catch (error) { console.error(error.message); process.exit(1) }
