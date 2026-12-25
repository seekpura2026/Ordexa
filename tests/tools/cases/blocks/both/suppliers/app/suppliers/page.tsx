import { pool } from '@/lib/db'
import { text } from '@/lib/texts'

export default async function Suppliers() {
  const { rows } = await pool().query('select id::text, name from supplier order by name')
  return (
    <main>
      <h1>供应商</h1>
      {rows.length === 0 ? <p>{text('suppliers.empty')}</p> : <ul>{rows.map((row) => <li key={row.id}>{row.name}</li>)}</ul>}
    </main>
  )
}
