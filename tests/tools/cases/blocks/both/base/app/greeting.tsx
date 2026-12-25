'use client'
import { useState } from 'react'
import { menu } from '@/lib/menu'
import { text } from '@/lib/texts'

/** 浏览器里也读得到菜单和文案。 */
export function Greeting() {
  const [open, setOpen] = useState(false)
  return (
    <div>
      <button type="button" onClick={() => setOpen(true)}>有什么</button>
      {open && <p role="status">{text('shell.pages', { count: Object.keys(menu).length })}</p>}
    </div>
  )
}
