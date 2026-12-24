import type { NextConfig } from 'next'

const config: NextConfig = {
  // 只在打镜像时开：镜像里只要这一份，不带开发依赖。平时开着，next start 会警告。
  output: process.env.BUILD_STANDALONE ? 'standalone' : undefined,
  poweredByHeader: false,
}
export default config
