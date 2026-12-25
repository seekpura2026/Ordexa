import { pool } from '@/lib/db'
import { refuse } from '@/lib/permissions'
import { whoIs } from '@/lib/who'

export async function GET(request: Request, { params }: { params: Promise<{ id: string }> }): Promise<Response> {
  const who = await whoIs(request.headers.get('cookie'))
  const no = refuse('getRequest', who?.role)
  if (no) return Response.json({ error: 'no' }, { status: no })
  const { rows } = await pool().query('select id::text, item, quantity from request where id::text = $1', [(await params).id])
  return rows[0] ? Response.json(rows[0]) : Response.json({ error: 'not_found' }, { status: 404 })
}
