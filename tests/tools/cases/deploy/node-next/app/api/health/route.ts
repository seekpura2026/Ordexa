import { pool } from '@/lib/db'

export const dynamic = 'force-dynamic'

/** 连不上、没建表，都是 503。 */
export async function GET() {
  try {
    await pool().query('select text from note limit 1')
    return Response.json({ status: 'ok' })
  } catch {
    return Response.json({ status: 'not_ready' }, { status: 503 })
  }
}
