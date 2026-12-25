import { logIn } from '@/lib/who'

/** 用这个角色的一个人登录，返回以后每个请求要带的头。人在 migrations/002-people.sql 里。 */
export async function loginAs(who: string): Promise<Record<string, string>> {
  const cookie = process.env.DATABASE_URL ? await logIn(who) : await overHttp(who) // 页面测试里没有库的地址，走网站自己的登录
  if (!cookie) throw new Error(`没有账号 ${who}`)
  return { cookie: cookie.split(';')[0] }
}

async function overHttp(login: string) {
  const reply = await fetch(`http://127.0.0.1:${process.env.E2E_PORT}/api/login`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ login }) })
  return reply.headers.get('set-cookie')
}
