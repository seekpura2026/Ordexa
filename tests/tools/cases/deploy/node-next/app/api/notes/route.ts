import { pool } from '@/lib/db'

export const dynamic = 'force-dynamic'

export async function GET() {
  const { rows } = await pool().query('select text from note')
  return Response.json(rows)
}

export async function POST() {
  await pool().query("insert into note (text) values ('留着')")
  return Response.json({}, { status: 201 })
}
