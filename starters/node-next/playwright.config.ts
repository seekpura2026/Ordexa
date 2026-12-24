import { defineConfig, devices } from '@playwright/test'

const port = process.env.E2E_PORT
if (!port) throw new Error('缺少环境变量 E2E_PORT：用 ordexa.py 跑，或自己给一个空闲端口')

export default defineConfig({
  testDir: 'tests',
  testMatch: ['e2e/**/*.spec.ts', 'a11y/**/*.spec.ts'],
  retries: 0, // 重试才过不算过
  workers: 2,
  timeout: 20_000,
  expect: { timeout: 5_000 },
  globalTeardown: './tests/support/e2e-teardown.ts',
  use: { baseURL: `http://127.0.0.1:${port}`, trace: 'retain-on-failure', actionTimeout: 5_000 },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: 'node scripts/e2e-server.mjs',
    url: `http://127.0.0.1:${port}/`,
    reuseExistingServer: false, // 端口上有旧网站时要报错，不能拿来用
    gracefulShutdown: { signal: 'SIGTERM', timeout: 5_000 },
    timeout: 120_000,
  },
})
