import { pool } from '@/lib/db'
import { refuse } from '@/lib/permissions'
import { listRequests } from '@/lib/request-list'
import { whoIs } from '@/lib/who'

export async function GET(request: Request): Promise<Response> {
  const who = await whoIs(request.headers.get('cookie'))
  const no = refuse('listRequests', who?.role)
  if (no) return Response.json({ error: 'no' }, { status: no })
  return Response.json({ items: await listRequests(who!) })
}

export async function POST(request: Request): Promise<Response> {
  const who = await whoIs(request.headers.get('cookie'))
  const no = refuse('createRequest', who?.role)
  if (no) return Response.json({ error: 'no' }, { status: no })
  const { item, quantity } = await request.json().catch(() => ({}))
  if (typeof item !== 'string' || !Number.isInteger(quantity) || quantity < 1) return Response.json({ error: 'bad_request' }, { status: 400 })
  const { rows } = await pool().query('insert into request (staff_id, item, quantity) values ($1, $2, $3) returning id::text', [who!.id, item, quantity])
  return Response.json({ id: rows[0].id, item, quantity }, { status: 201 })
}
