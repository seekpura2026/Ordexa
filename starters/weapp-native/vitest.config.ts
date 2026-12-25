import { defineConfig } from 'vitest/config'

// 单元测试：只测纯函数，不碰页面、不碰 wx、不碰网络。不写 include，它会把 tests/e2e 的 .spec.ts 也捡进来。
export default defineConfig({
  test: { root: import.meta.dirname, include: ['tests/unit/**/*.test.ts'], retry: 0 },
})
