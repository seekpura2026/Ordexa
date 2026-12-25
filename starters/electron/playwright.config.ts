import { defineConfig } from '@playwright/test'

// 最小窗口、常用、常用再放大到 200%。checkState 照它查页面规则、截图；写法见 tests/support/page.ts
process.env.ORDEXA_SIZES ||= '640x480,900x640,900x640@2'

export default defineConfig({
  testDir: 'tests',
  testMatch: '**/*.spec.ts',
  retries: 0, // 重试才过不算过
  workers: Number(process.env.ORDEXA_WORKERS || 1), // 每条测试有自己的数据目录，可以同时跑；每一路都真的开一个程序，慢的机器别多开
  fullyParallel: true,
  timeout: 90_000, // 在忙着的机器上打开一次约 10 秒，一条测试最多开三次
  expect: { timeout: 5_000 },
  use: { actionTimeout: 5_000 },
})
