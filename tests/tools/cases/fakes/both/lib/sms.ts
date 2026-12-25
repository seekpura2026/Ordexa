export async function sendCode(phone: string): Promise<number> {
  const key = process.env.SMS_KEY
  if (!key) return 503 // 没配密钥就不发
  const code = String(Math.random()).slice(2, 8)
  const reply = await fetch(`${process.env.SMS_URL}/send?from=app`, { method: 'POST', headers: { 'x-key': key }, body: JSON.stringify({ phone, code }) })
  return reply.ok ? 201 : 502
}
