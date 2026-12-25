import { NextRequest } from 'next/server'
import { loginAs } from './login'

// 接口测试从这里调接口：await api.as('主管').post('/api/requests/7/approve', { note: '急用' })。不登录写 as(null)。
// 直接调 app/ 里的 route.ts，不开端口。所以登录要从传进来的 request 上读，不用 next/headers 的 cookies()；proxy.ts 也不经过。

export type Sent = { headers?: Record<string, string>; body?: string }
export type Reply = { status: number; headers: Headers; text: string; body: any }

type Handler = (request: NextRequest, context: { params: Promise<Record<string, string | string[]>> }) => Response | Promise<Response>
const files = import.meta.glob<Record<string, Handler>>('/app/**/route.ts')

/** [数字越小越先匹配, 每一段]：写死的先，[id] 其次，[...rest] 最后，和 Next.js 一样。 */
const routes = Object.entries(files).map(([file, load]) => {
  const parts = file.split('/').slice(2, -1).filter((part) => !/^\(.*\)$/.test(part))
  const rank = parts.map((part) => (part.startsWith('[[...') ? 3 : part.startsWith('[...') ? 2 : part.startsWith('[') ? 1 : 0)).join('')
  return { parts, load, rank }
}).sort((a, b) => (a.rank < b.rank ? -1 : 1))

function match(parts: string[], path: string[]) {
  const params: Record<string, string | string[]> = {}
  for (const [n, part] of parts.entries()) {
    const rest = /^\[{1,2}\.\.\.(\w+)\]{1,2}$/.exec(part)
    if (rest) {
      if (path.length === n) return part.startsWith('[[') ? params : undefined
      params[rest[1]] = path.slice(n)
      return params
    }
    const one = /^\[(\w+)\]$/.exec(part)
    if (n >= path.length || (!one && part !== path[n])) return undefined
    if (one) params[one[1]] = path[n]
  }
  return parts.length === path.length ? params : undefined
}

/** 调一个接口。没有这个网址是 404，有网址没有这个方法是 405。 */
export async function call(method: string, url: string, { headers, body }: Sent = {}): Promise<Reply> {
  const request = new NextRequest(new URL(url, 'http://test'), { method, headers, body })
  const path = request.nextUrl.pathname.split('/').filter(Boolean).map(decodeURIComponent)
  let response = new Response(null, { status: 404 })
  for (const { parts, load } of routes) {
    const params = match(parts, path)
    if (!params) continue
    const handler = (await load())[method]
    response = handler ? await Promise.resolve(handler(request, { params: Promise.resolve(params) })).catch(thrown) : new Response(null, { status: 405 })
    break
  }
  const text = await response.text()
  return { status: response.status, headers: response.headers, text, body: (response.headers.get('content-type') ?? '').includes('json') && text ? JSON.parse(text) : text }
}

/** Next.js 的 notFound()、redirect() 是抛出来的；别的是真的出错，照样抛。 */
function thrown(error: Error & { digest?: string }) {
  const status = /^NEXT_HTTP_ERROR_FALLBACK;(\d+)|^NEXT_REDIRECT;.*;(\d+);$/.exec(error?.digest ?? '')
  if (!status) throw error
  return new Response(null, { status: Number(status[1] ?? status[2]) })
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
