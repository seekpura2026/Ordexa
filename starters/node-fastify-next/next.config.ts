import type { NextConfig } from 'next'

const config: NextConfig = {
  poweredByHeader: false,
  experimental: { isrFlushToDisk: false }, // 缓存只留在内存：测试时几个网站共用一份 .next，写到磁盘会互相读到；线上几个实例也是各管各的缓存
}
export default config
