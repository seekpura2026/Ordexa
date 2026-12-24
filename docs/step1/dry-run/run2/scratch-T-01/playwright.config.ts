import { readFileSync } from 'node:fs';
import { defineConfig, devices } from '@playwright/test';

const port = Number(process.env.E2E_PORT ?? 8000);
const run = process.env.ORDEXA_RUN ?? 'local';
const admin = process.env.TEST_DATABASE_URL ?? 'postgres://supplies:supplies@127.0.0.1:55432/postgres';

const appDb = new URL(admin);
appDb.pathname = `/app_${run}`;

// global-setup 和网站读同一份环境，不会连到两个库。
const env = {
  DATABASE_URL: appDb.toString(),
  ADMIN_DATABASE_URL: admin,
  SECRET_KEY: 'only-for-tests',
  SITE_HOST: '127.0.0.1',
  DEBUG: '1', // 没有 Caddy，静态文件由 Django 发；TEST_NOW 也只在 DEBUG 下有效
  E2E_PORT: String(port),
};
Object.assign(process.env, env);

const commands = JSON.parse(readFileSync('package/commands.json', 'utf8')) as { start: string };

export default defineConfig({
  testDir: 'tests',
  testMatch: ['e2e/**/*.spec.ts', 'a11y/**/*.spec.ts'],
  globalSetup: './tests/global-setup.ts',
  forbidOnly: true,
  use: { baseURL: `http://127.0.0.1:${port}`, locale: 'zh-CN', timezoneId: 'Asia/Shanghai', trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'], viewport: { width: 1280, height: 900 } } }],
  webServer: {
    command: commands.start,
    // 只等端口，不能等 /api/health：webServer 先于 globalSetup 启动，那时库还没建。
    port,
    reuseExistingServer: false,
    timeout: 30_000,
    env,
    stdout: 'pipe',
  },
  // retries 和 reporter 不写，由 ordexa.py 加。
});
