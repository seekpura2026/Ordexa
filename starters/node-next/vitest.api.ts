import { defineConfig } from 'vitest/config'

// 接口测试：真的 PostgreSQL，直接调用接口函数。
export default defineConfig({
  resolve: { alias: { '@': import.meta.dirname } },
  test: {
    include: ['tests/api/**/*.test.ts'],
    globalSetup: ['tests/support/api-database.ts'],
    fileParallelism: false, // 各文件共用这一次的库，一个一个来
    retry: 0,
  },
})
