import type { Pool } from 'pg'

/** 验证码只从短信出去，接口不说。 */
export async function sendCode(pool: Pool, phone: string): Promise<number> {
  const key = process.env.SMS_KEY
  if (!key) return 503 // 没配密钥就不发
  const code = String(Math.random()).slice(2, 8)
  await pool.query('insert into login_code values ($1, $2) on conflict (phone) do update set code = excluded.code', [phone, code])
  return (await fetch(`${process.env.SMS_URL}/send`, { method: 'POST', headers: { 'x-key': key }, body: JSON.stringify({ phone, code }) })).ok ? 201 : 502
}

/** 带着“手机号 验证码”来的才算登录了。 */
export async function known(pool: Pool, authorization: string | null | undefined): Promise<boolean> {
  const { rowCount } = await pool.query("select 1 from login_code where phone || ' ' || code = $1", [authorization ?? ''])
  return rowCount === 1
}
