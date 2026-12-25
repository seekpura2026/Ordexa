import type { NextConfig } from 'next'

const config: NextConfig = {
  // 只在打镜像时开：镜像里只要这一份，不带开发依赖。平时开着，next start 会警告。
  output: process.env.BUILD_STANDALONE ? 'standalone' : undefined,
  poweredByHeader: false,
  experimental: { isrFlushToDisk: false }, // 缓存只留在内存：测试时几个网站共用一份 .next，写到磁盘会互相读到；线上几个实例也是各管各的缓存
}
export default config
