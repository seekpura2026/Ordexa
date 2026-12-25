// 浏览器测试用的网站：正式构建一次，E2E_PORTS 里每个端口开一个，各有各的数据库。由 playwright.config.ts 启动。
import { fstatSync } from 'node:fs'
import { serve } from './site.mjs'

const ports = (process.env.E2E_PORTS || process.env.E2E_PORT || '').split(',').filter(Boolean)
if (!ports.length) throw new Error('缺少环境变量 E2E_PORT')

// Playwright 被直接杀掉时不会来叫我们停；它手里的那根管子会断，断了就自己停
const stdin = fstatSync(0)
if (stdin.isSocket() || stdin.isFIFO()) {
  for (const stream of [process.stdout, process.stderr]) stream.on('error', () => {}) // 那时输出也没人读了
  process.stdin.on('end', () => process.kill(process.pid, 'SIGTERM')).resume()
}

process.exit(await serve('e2e', ports))
