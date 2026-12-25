import { pool } from '@/lib/db'
import { known } from '@/lib/code'

export const dynamic = 'force-dynamic'

export async function GET(request: Request) {
  if (!await known(pool(), request.headers.get('authorization'))) return Response.json({}, { status: 401 })
  const { rows } = await pool().query('select text from note')
  return Response.json(rows)
}

export async function POST(request: Request) {
  if (!await known(pool(), request.headers.get('authorization'))) return Response.json({}, { status: 401 })
  await pool().query("insert into note (text) values ('留着')")
  return Response.json({}, { status: 201 })
}
