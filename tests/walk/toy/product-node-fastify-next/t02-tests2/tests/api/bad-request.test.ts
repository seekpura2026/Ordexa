import { expect, test } from 'vitest'
import { buildApp } from '@/server/app'

test('B-009 数量是 0 时接口返回 400', async () => {
  const response = await buildApp().inject({ method: 'POST', url: '/api/requests', payload: { item: 'pen', quantity: 0 } })
  expect(response.statusCode).toBe(400)
  expect(response.json()).toEqual({ error: 'bad_request' })
})
