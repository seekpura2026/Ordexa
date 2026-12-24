import { defineConfig } from '@playwright/test'
const port = process.env.E2E_PORT
export default defineConfig({
  testDir: '.', timeout: 4000, expect: { timeout: 700 }, workers: 1, reporter: 'line',
  use: { baseURL: `http://127.0.0.1:${port}` },
  webServer: process.env.NO_SERVER ? undefined : { command: 'node server.mjs', url: `http://127.0.0.1:${port}/`, reuseExistingServer: process.env.REUSE === '1', timeout: 8000 },
})
