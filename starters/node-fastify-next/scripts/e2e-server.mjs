// 浏览器测试用的网站：自己的数据库 + 正式构建 + 正式启动。由 playwright.config.ts 启动。
import { spawn, spawnSync } from 'node:child_process'
import { createTestDatabase } from './test-db.mjs'

const port = process.env.E2E_PORT
if (!port) throw new Error('缺少环境变量 E2E_PORT')
const env = { ...process.env, DATABASE_URL: await createTestDatabase('e2e') }

const built = spawnSync(process.execPath, ['node_modules/next/dist/bin/next', 'build'], { env, stdio: 'inherit' })
if (built.status !== 0) process.exit(built.status ?? 1)

const server = spawn(process.execPath, ['server/index.ts'], {
  env: { ...env, NODE_ENV: 'production', HOSTNAME: '127.0.0.1', PORT: port }, stdio: 'inherit' })
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => server.kill(signal))
server.on('exit', (code) => process.exit(code ?? 0))
