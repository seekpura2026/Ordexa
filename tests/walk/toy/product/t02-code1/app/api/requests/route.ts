import { pool } from '@/lib/db'
import { parseQuantity } from '@/lib/quantity'

export async function GET(): Promise<Response> {
  const items = await pool().query('select id, name, stock from item order by id')
  const requests = await pool().query('select id::text, item_id as item, quantity from request order by id')
  return Response.json({ items: items.rows, requests: requests.rows })
}

export async function POST(request: Request): Promise<Response> {
  const body = await request.json().catch(() => null)
  const quantity = parseQuantity(body?.quantity)
  if (quantity === null || typeof body?.item !== 'string') return Response.json({ error: 'bad_request' }, { status: 400 })

  const found = await pool().query('select stock from item where id = $1', [body.item])
  const stock = found.rows[0]?.stock ?? 0
  if (stock < quantity) return Response.json({ error: 'out_of_stock', left: stock }, { status: 409 })
  await pool().query('update item set stock = stock - $2 where id = $1', [body.item, quantity])
  const created = await pool().query(
    'insert into request (item_id, quantity) values ($1, $2) returning id::text', [body.item, quantity])
  return Response.json({ id: created.rows[0].id, item: body.item, quantity, left: stock - quantity }, { status: 201 })
}
