import type { InjectOptions } from 'fastify'
import { buildApp } from '@/server/app'
import { loginAs } from './login'

// 接口测试从这里调接口：await api.as('主管').post('/api/requests/7/approve', { note: '急用' })。不登录写 as(null)。
// 用 app.inject() 直接调，不开端口。

export type Sent = { headers?: Record<string, string>; body?: string }
export type Reply = { status: number; headers: Headers; text: string; body: any }

const app = buildApp()

/** 调一个接口。没有这个网址是 404。 */
export async function call(method: string, url: string, { headers, body }: Sent = {}): Promise<Reply> {
  const reply = await app.inject({ method: method as InjectOptions['method'], url, headers, payload: body })
  const got = new Headers(Object.entries(reply.headers).flatMap(([name, value]) => [value].flat().map((one): [string, string] => [name, String(one)])))
  return { status: reply.statusCode, headers: got, text: reply.payload, body: (got.get('content-type') ?? '').includes('json') && reply.payload ? reply.json() : reply.payload }
}

export const api = {
  as(who: string | null) {
    const send = (method: string) => async (url: string, data?: unknown, headers: Record<string, string> = {}) =>
      call(method, url, {
        headers: { ...(data === undefined ? {} : { 'content-type': 'application/json' }), ...(who === null ? {} : await loginAs(who)), ...headers },
        body: data === undefined ? undefined : JSON.stringify(data),
      })
    return { get: (url: string, headers?: Record<string, string>) => send('GET')(url, undefined, headers), post: send('POST'), put: send('PUT'), patch: send('PATCH'), delete: send('DELETE') }
  },
}
