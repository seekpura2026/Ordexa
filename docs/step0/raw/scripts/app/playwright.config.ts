import { defineConfig } from '@playwright/test';
export default defineConfig({
  testDir: 'tests/e2e',
  retries: Number(process.env.PW_RETRIES ?? 0),
  use: { baseURL: 'http://127.0.0.1:3100' },
  webServer: { command: 'pnpm dev', url: 'http://127.0.0.1:3100', reuseExistingServer: true },
});
