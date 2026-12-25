import type { Metadata } from 'next'
import { headers } from 'next/headers'
import type { ReactNode } from 'react'
import { menuFor } from '@/lib/menu'
import { whoIs } from '@/lib/who'
import './globals.css'
import { Greeting } from './greeting'

export const metadata: Metadata = { title: '办公用品申领' }

export default async function RootLayout({ children }: { children: ReactNode }) {
  const who = await whoIs((await headers()).get('cookie'))
  return (
    <html lang="zh-CN">
      <body>
        <nav aria-label="菜单">
          <ul>{who && menuFor(who.role).map(({ href, title }) => <li key={href}><a href={href}>{title}</a></li>)}</ul>
        </nav>
        <Greeting />
        {children}
      </body>
    </html>
  )
}
