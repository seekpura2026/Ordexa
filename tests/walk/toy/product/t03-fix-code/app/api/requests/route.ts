import { pool } from '@/lib/db'
import { parseQuantity } from '@/lib/quantity'

export async function GET(): Promise<Response> {
  const items = await pool().query('select id, name, stock from item order by id')
  const requests = await pool().query('select id::text, item_id as item, quantity, requester from request order by id')
  return Response.json({ items: items.rows, requests: requests.rows })
}

export async function POST(request: Request): Promise<Response> {
  const body = await request.json().catch(() => null)
  const quantity = parseQuantity(body?.quantity)
  if (quantity === null || typeof body?.item !== 'string') return Response.json({ error: 'bad_request' }, { status: 400 })

  // 扣库存和写记录在一条语句里：同时来多少人，都不会扣成负数。
  const done = await pool().query(
    `with taken as (
       update item set stock = stock - $2 where id = $1 and stock >= $2 returning id, stock
     ), created as (
       insert into request (item_id, quantity, requester) select id, $2, $3 from taken returning id
     )
     select created.id::text, taken.stock from created, taken`,
    [body.item, quantity, typeof body.requester === 'string' ? body.requester.trim() || null : null],
  )
  if (done.rowCount === 0) {
    const left = (await pool().query('select stock from item where id = $1', [body.item])).rows[0]?.stock ?? 0
    return Response.json({ error: 'out_of_stock', left }, { status: 409 })
  }
  return Response.json({ id: done.rows[0].id, item: body.item, quantity, left: done.rows[0].stock }, { status: 201 })
}
