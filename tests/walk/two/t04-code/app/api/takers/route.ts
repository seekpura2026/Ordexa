import { pool } from '@/lib/db'

export async function GET(): Promise<Response> {
  const takers = await pool().query('select requester as name, sum(quantity)::int as total from request group by requester order by requester nulls last')
  return Response.json({ takers: takers.rows })
}
