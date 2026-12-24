import { expect, test } from 'vitest'
import { POST } from '@/app/api/requests/route'

test('B-009 数量是 0 时接口返回 400', async () => {
  const response = await POST(new Request('http://test/', { method: 'POST', body: JSON.stringify({ item: 'pen', quantity: 0 }) }))
  expect(response.status).toBe(400)
  expect(await response.json()).toEqual({ error: 'bad_request' })
})
