// 旧小程序配新后端：node scripts/old-weapp.mjs <上一次发布的提交或标签> [测试名里的字，默认 主旅程]
// 用户手机里的旧版本不会马上换，后端先上线的那段时间，是旧小程序在调新接口。这里取出旧提交的整份代码，
// 用旧的小程序、旧的页面测试，对着现在的后端跑。后端是哪个：WEAPP_BACKEND，没设就是上一层；已经开着的用 API_URLS。
import { execFileSync, spawnSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { claim } from '../preview/backend.mjs'

const root = path.resolve(import.meta.dirname, '..')
const [ref, words = '主旅程'] = process.argv.slice(2)
if (!ref) { console.error('没做：写上一次发布的提交或标签，node scripts/old-weapp.mjs v1.2.0。第一次发布没有旧版本，不用跑。'); process.exit(1) }
const git = (...args) => execFileSync('git', args, { cwd: root, encoding: 'utf8', maxBuffer: 1 << 28 }).trim()
const commit = git('rev-parse', '--verify', `${ref}^{commit}`), top = git('rev-parse', '--show-toplevel')
const inside = path.relative(fs.realpathSync(top), fs.realpathSync(root)) // 小程序在仓库的哪个目录里
const backend = process.env.API_URLS ? undefined : path.resolve(process.env.WEAPP_BACKEND ?? path.join(root, '..'))
if (backend && !fs.existsSync(path.join(backend, 'scripts/e2e-server.mjs'))) { console.error(`没做：没有后端可以配。${backend} 里没有 scripts/e2e-server.mjs；后端在别处就设 WEAPP_BACKEND，已经开着的设 API_URLS`); process.exit(1) }

const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'old-weapp-'))
let code = 1
try {
  const tar = path.join(temp, 'old.tar'), old = path.join(temp, 'old'), weapp = path.join(old, inside)
  fs.mkdirSync(old)
  execFileSync('git', ['archive', '--format=tar', '-o', tar, commit], { cwd: top })
  execFileSync('tar', ['-xf', tar, '-C', old])
  if (!fs.existsSync(path.join(weapp, 'preview/serve.mjs'))) throw new Error(`${ref} 里没有小程序（${inside || '根目录'}/preview/serve.mjs）`)
  const lock = 'pnpm-lock.yaml', same = fs.existsSync(path.join(root, 'node_modules')) && fs.readFileSync(path.join(weapp, lock)).equals(fs.readFileSync(path.join(root, lock)))
  if (same) fs.symlinkSync(path.join(root, 'node_modules'), path.join(weapp, 'node_modules')) // 依赖没变，借用现在这一套
  else execFileSync('pnpm', ['install', '--frozen-lockfile'], { cwd: weapp, stdio: 'inherit' })
  const port = process.env.E2E_PORT ?? String(await claim())
  console.log(`旧小程序 ${commit.slice(0, 10)}（${ref}），配 ${process.env.API_URLS ?? backend} 现在的后端`)
  const env = { ...process.env, E2E_PORT: port, E2E_PORTS: port, ...(backend && { WEAPP_BACKEND: backend }) }
  delete env.ORDEXA_RUN_ALL
  const args = [path.join(weapp, 'node_modules/@playwright/test/cli.js'), 'test', '-c', weapp, '--grep', words]
  code = spawnSync(process.execPath, args, { cwd: weapp, env, stdio: 'inherit' }).status ?? 1
  if (code) console.error(`旧小程序配新后端没过。旧版本还在用户手机里：接口要让它也能用，新字段只加不改，旧的留到旧版本都换掉以后。没找到测试的，把主旅程那条的名字里写上“${words}”。`)
  else console.log('旧小程序配新后端过了（浏览器替身里跑的）。')
} catch (e) { console.error(`没跑成：${e.message}`) } finally { fs.rmSync(temp, { recursive: true, force: true }) }
process.exit(code)
