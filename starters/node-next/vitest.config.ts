import { defineConfig } from 'vitest/config'

// 单元测试：不碰数据库，不碰网络。
export default defineConfig({
  resolve: { alias: { '@': import.meta.dirname } },
  test: { include: ['tests/unit/**/*.test.ts'], retry: 0 },
})
