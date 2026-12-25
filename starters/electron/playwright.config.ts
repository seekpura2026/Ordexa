import { defineConfig } from '@playwright/test'

export default defineConfig({
  // 最小窗口、常用、常用再放大到 200%。项目里有 package/surfaces.json 时照那里写的，不看这一行
  metadata: { sizes: '640x480,900x640,900x640@2' },
  testDir: 'tests',
  testMatch: '**/*.spec.ts',
  retries: 0, // 重试才过不算过
  workers: Number(process.env.ORDEXA_WORKERS || 1), // 每条测试有自己的数据目录，可以同时跑；每一路都真的开一个程序，慢的机器别多开
  fullyParallel: true,
  timeout: 90_000, // 在忙着的机器上打开一次约 10 秒，一条测试最多开三次
  expect: { timeout: 5_000 },
  use: { actionTimeout: 5_000 },
})
