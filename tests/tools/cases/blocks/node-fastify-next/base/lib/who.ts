import { pool } from './db.ts'

export type Staff = { id: string; name: string; role: string; department: string }

/** 这个请求是谁发的。没登录是 null。 */
export async function whoIs(cookie: string | null | undefined): Promise<Staff | null> {
  const session = /(?:^|; )session=([\w-]+)/.exec(cookie ?? '')?.[1]
  if (!session) return null
  return (await pool().query('select id::text, name, role, department from staff where session = $1', [session])).rows[0] ?? null
}

/** 账号对就换一个新的登录，返回 cookie。 */
export async function logIn(login: unknown): Promise<string | null> {
  const session = crypto.randomUUID()
  const { rowCount } = await pool().query('update staff set session = $2 where login = $1', [String(login), session])
  return rowCount ? `session=${session}; Path=/; HttpOnly` : null
}
