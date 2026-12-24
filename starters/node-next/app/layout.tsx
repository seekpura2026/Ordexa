import type { Metadata } from 'next'
import { connection } from 'next/server'
import type { ReactNode } from 'react'
import './globals.css'

export const metadata: Metadata = { title: '应用' }

export default async function RootLayout({ children }: { children: ReactNode }) {
  await connection() // 带随机数的 CSP 要求每次请求现出页面，不能提前生成
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  )
}
