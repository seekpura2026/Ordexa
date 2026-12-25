import { defineConfig } from '@playwright/test'

// 几个测试进程同时跑，一个进程一个端口。这个文件主进程读一遍，每个测试进程也各读一遍。和网页那两套同一个办法。
const ports = (process.env.E2E_PORTS || process.env.E2E_PORT || '').split(',').filter(Boolean)
if (!ports.length) throw new Error('缺少环境变量 E2E_PORT：用 ordexa.py 跑，或自己给一个空闲端口')
process.env.E2E_PORTS = ports.join(',')
const run = (process.env.ORDEXA_RUN_ALL ??= process.env.ORDEXA_RUN ?? `local_${process.pid}`)
const index = process.env.TEST_PARALLEL_INDEX // 只有测试进程里有
if (index !== undefined && !ports[Number(index)]) throw new Error(`测试进程比端口多：E2E_PORTS 只有 ${ports.length} 个，不要另外加 --workers`)
// 在测试进程里，E2E_PORT 和 ORDEXA_RUN 说的都是它自己的网站
process.env.E2E_PORT = ports[Number(index ?? 0)]
process.env.ORDEXA_RUN = index === undefined ? run : `${run}_w${index}`

// 三种手机宽度。checkState 照它查页面规则、截图；写法见 tests/support/page.ts
process.env.ORDEXA_SIZES ||= '375,320,430'

export default defineConfig({
  testDir: 'tests',
  testMatch: '**/*.spec.ts',
  retries: 0, // 重试才过不算过
  workers: ports.length, // 每个进程有自己的网站、后端和数据，见 preview/serve.mjs
  fullyParallel: true,
  timeout: 20_000,
  expect: { timeout: 5_000 },
  globalTeardown: './tests/support/e2e-teardown.ts',
  use: {
    browserName: 'chromium', baseURL: `http://127.0.0.1:${process.env.E2E_PORT}`, trace: 'retain-on-failure', actionTimeout: 5_000,
    viewport: { width: 375, height: 667 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, locale: 'zh-CN', timezoneId: 'Asia/Shanghai',
  },
  webServer: {
    command: 'node preview/serve.mjs',
    url: `http://127.0.0.1:${ports[0]}/`, // 它最后一个开，它好了就是全部好了
    reuseExistingServer: false, // 端口上有旧网站时要报错，不能拿来用
    gracefulShutdown: { signal: 'SIGTERM', timeout: 10_000 }, // 后面的后端要先停、先删库
    timeout: 180_000,
  },
})
