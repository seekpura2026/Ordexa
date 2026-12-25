import { pool } from '@/lib/db'

export const dynamic = 'force-dynamic'

export default async function TakersPage() {
  const takers = (await pool().query('select requester as name, sum(quantity)::int as total from request group by requester order by requester nulls last')).rows
  return (
    <main data-main>
      <h1>领用人</h1>
      <ul>
        {takers.map((row) => <li key={row.name ?? ''}>{row.name ?? '没写姓名'} {row.total} 支</li>)}
      </ul>
    </main>
  )
}
