import { defineConfig } from '@playwright/test'

const port = process.env.E2E_PORT
export default defineConfig({
  testDir: 'tests', testMatch: '**/*.spec.ts', retries: 0, workers: Number(process.env.ORDEXA_WORKERS) || 1, timeout: 60_000, expect: { timeout: 5_000 },
  use: { browserName: 'chromium', baseURL: `http://127.0.0.1:${port}`, locale: 'zh-CN', actionTimeout: 3_000 },
  webServer: { command: `node scripts/build.mjs && node scripts/serve.mjs dist ${port}`, url: `http://127.0.0.1:${port}/`, reuseExistingServer: false },
})
