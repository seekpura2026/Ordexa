import { defineConfig } from 'vitest/config'

// 量快慢：commands.json 里写着 "when": "stage"，不和别的测试抢机器。库和接口测试一样来，一次只跑一个文件。
export default defineConfig({
  resolve: { alias: { '@': import.meta.dirname } },
  test: {
    include: ['tests/speed/**/*.test.ts'],
    globalSetup: ['tests/support/api-database.ts'],
    setupFiles: ['tests/support/worker-database.ts'],
    maxWorkers: 1,
    fileParallelism: false,
    testTimeout: 120_000, // 灌数据、最多量三轮
    retry: 0,
  },
})
