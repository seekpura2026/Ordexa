export const name = '短信'
export const env = 'SMS_URL'

/** 尾号 0000 的拒绝。 */
export default ({ body }) => (body.phone.endsWith('0000') ? { status: 403, body: { error: 'blocked' } } : { status: 200, body: { ok: true } })
