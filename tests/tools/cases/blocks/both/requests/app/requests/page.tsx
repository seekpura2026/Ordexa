import { headers } from 'next/headers'
import { listRequests } from '@/lib/request-list'
import { text } from '@/lib/texts'
import { whoIs } from '@/lib/who'

export default async function Requests() {
  const who = await whoIs((await headers()).get('cookie'))
  const rows = who ? await listRequests(who) : []
  return (
    <main>
      <h1>我的申请</h1>
      {rows.length === 0 ? <p>{text('requests.empty')}</p> : <ul>{rows.map((row) => <li key={row.id}>{row.name}：{row.item} {row.quantity} 件</li>)}</ul>}
    </main>
  )
}
