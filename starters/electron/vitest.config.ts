import { defineConfig } from 'vitest/config'

// 单元测试：存盘和调用。用 Node 自己的 node:sqlite 跑，不开 Electron。
export default defineConfig({ test: { include: ['tests/unit/**/*.test.ts'], retry: 0 } })
