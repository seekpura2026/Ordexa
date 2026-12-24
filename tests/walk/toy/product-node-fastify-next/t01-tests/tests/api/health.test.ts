import { afterEach, expect, test } from 'vitest'
import { buildApp } from '@/server/app'

const good = process.env.DATABASE_URL
afterEach(() => { process.env.DATABASE_URL = good })

test('B-001 数据库通的时候健康检查返回 200', async () => {
  const response = await buildApp().inject({ url: '/api/health' })
  expect(response.statusCode).toBe(200)
  expect(response.json()).toEqual({ status: 'ok' })
})

test('B-002 数据库不通的时候健康检查返回 503', async () => {
  process.env.DATABASE_URL = 'postgres://app:app@127.0.0.1:1/none'
  const response = await buildApp().inject({ url: '/api/health' })
  expect(response.statusCode).toBe(503)
  expect(response.json()).toEqual({ status: 'database_down' })
})
