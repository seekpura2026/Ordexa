import { defineConfig } from 'vitest/config'

// 接口测试：真的 PostgreSQL，用 app.inject() 调接口，不开端口。
export default defineConfig({
  resolve: { alias: { '@': import.meta.dirname } },
  test: {
    include: ['tests/api/**/*.test.ts'],
    globalSetup: ['tests/support/api-database.ts'],
    setupFiles: ['tests/support/worker-database.ts'], // 每个测试进程有自己的库
    maxWorkers: Number(process.env.ORDEXA_WORKERS) || 4,
    retry: 0,
  },
})
