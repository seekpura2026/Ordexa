import { sendCode } from '@/lib/code'
import { pool } from '@/lib/db'

export async function POST(request: Request) {
  return Response.json({}, { status: await sendCode(pool(), (await request.json()).phone) })
}
