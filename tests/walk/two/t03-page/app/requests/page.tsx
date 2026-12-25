import { pool } from '@/lib/db'
import { RequestForm } from './request-form'

export default async function RequestsPage() {
  const item = (await pool().query('select id, name, stock from item order by id limit 1')).rows[0]
  const requests = (await pool().query('select id::text, quantity, requester from request order by id')).rows
  return (
    <main data-main>
      <h1>申领{item.name}</h1>
      <p data-testid="stock">库存 {item.stock} 支</p>
      <RequestForm item={item.id} />
      <h2>申领记录</h2>
      <ul>
        {requests.map((row) => <li key={row.id}>{item.name} × {row.quantity}{row.requester && `，${row.requester}`}</li>)}
      </ul>
    </main>
  )
}
