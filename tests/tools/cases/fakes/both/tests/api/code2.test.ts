import { expect, test } from 'vitest'
import { received } from '../../scripts/fakes.mjs'
import { api } from '../support/api'

test('B-462 验证码发到假的短信服务，只看得到自己这个进程的', async () => {
  expect((await api.as(null).post('/api/code', { phone: '13800000002' })).status).toBe(201)
  expect(await received('sms')).toEqual([{ at: expect.any(String), method: 'POST', path: '/send?from=app', body: { phone: '13800000002', code: expect.stringMatching(/^\d+$/) } }])
  expect((await api.as(null).post('/api/code', { phone: '13800000000' })).status).toBe(502)
})
