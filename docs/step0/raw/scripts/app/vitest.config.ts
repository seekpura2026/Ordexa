import { defineConfig } from 'vitest/config';
export default defineConfig({ test: { include: ['tests/unit/**/*.test.ts'], retry: Number(process.env.VT_RETRY ?? 0) } });
