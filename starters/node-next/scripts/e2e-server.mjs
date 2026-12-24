// 浏览器测试用的网站：自己的数据库 + 正式构建 + 正式启动。由 playwright.config.ts 启动。
import { serve } from './site.mjs'

if (!process.env.E2E_PORT) throw new Error('缺少环境变量 E2E_PORT')
process.exit(await serve('e2e', process.env.E2E_PORT))
