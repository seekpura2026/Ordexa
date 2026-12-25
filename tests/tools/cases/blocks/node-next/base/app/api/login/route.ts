import { logIn } from '@/lib/who'

export async function POST(request: Request): Promise<Response> {
  const cookie = await logIn((await request.json().catch(() => null))?.login)
  return cookie ? Response.json({}, { headers: { 'set-cookie': cookie } }) : Response.json({ error: 'bad_login' }, { status: 400 })
}
