import { pool } from '@/lib/db'
import { refuse } from '@/lib/permissions'
import { whoIs } from '@/lib/who'

export async function GET(request: Request): Promise<Response> {
  const no = refuse('listSuppliers', (await whoIs(request.headers.get('cookie')))?.role)
  if (no) return Response.json({ error: 'no' }, { status: no })
  return Response.json({ items: (await pool().query('select id::text, name from supplier order by name')).rows })
}

export async function POST(request: Request): Promise<Response> {
  const no = refuse('createSupplier', (await whoIs(request.headers.get('cookie')))?.role)
  if (no) return Response.json({ error: 'no' }, { status: no })
  const { name } = await request.json().catch(() => ({}))
  if (typeof name !== 'string' || !name) return Response.json({ error: 'bad_request' }, { status: 400 })
  await pool().query('insert into supplier (name) values ($1)', [name])
  return Response.json({ name }, { status: 201 })
}
