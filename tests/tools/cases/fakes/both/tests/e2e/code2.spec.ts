import { received } from '../../scripts/fakes.mjs'
import { expect, test } from '../support/page'

test('B-472 验证码发到假的短信服务，只看得到自己这个网站的', async ({ request }) => {
  expect((await request.post('/api/code', { data: { phone: '13800000002' } })).status()).toBe(201)
  expect((await received('sms')).map(({ body }) => body.phone)).toEqual(['13800000002'])
  await expect(received('pay')).rejects.toThrow('没有开着的假服务 pay')
})
