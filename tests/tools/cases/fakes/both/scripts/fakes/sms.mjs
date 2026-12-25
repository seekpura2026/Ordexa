export const name = '短信'
export const env = 'SMS_URL'
export const also = { SMS_KEY: "it's a test" }

/** 密钥不对、尾号 0000 的拒绝。 */
export default ({ headers, body }) => (headers['x-key'] !== also.SMS_KEY || body.phone.endsWith('0000') ? { status: 403, body: { error: 'blocked' } } : { status: 200, body: { ok: true } })
