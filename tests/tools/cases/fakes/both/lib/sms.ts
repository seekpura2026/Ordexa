export async function sendCode(phone: string): Promise<number> {
  const code = String(Math.random()).slice(2, 8)
  const reply = await fetch(`${process.env.SMS_URL}/send?from=app`, { method: 'POST', body: JSON.stringify({ phone, code }) })
  return reply.ok ? 201 : 502
}
