import { sendCode } from '@/lib/sms'

export async function POST(request: Request): Promise<Response> {
  const { phone } = await request.json()
  return Response.json({}, { status: await sendCode(phone) })
}
