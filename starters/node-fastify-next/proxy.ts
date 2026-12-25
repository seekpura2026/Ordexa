import { NextResponse, type NextRequest } from 'next/server'

// 每次请求一个随机数，页面只认带这个随机数的脚本和 <style>。组件库运行时要自己写 <style>，把 x-nonce 传给它。
// 样式分两项：style="…" 没有地方写随机数，只能整项放开；它不能跑脚本，也写不了选择器，弹层定位、拖动都靠它。
// 不认识这两项的旧浏览器退回 default-src 'self'，是更严，不是更松。
export function proxy(request: NextRequest) {
  const nonce = btoa(crypto.randomUUID())
  const csp = [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'`,
    `style-src-elem 'self' 'nonce-${nonce}'`,
    "style-src-attr 'unsafe-inline'",
    "img-src 'self' data:",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join('; ')
  const headers = new Headers(request.headers)
  headers.set('x-nonce', nonce)
  headers.set('content-security-policy', csp)
  const response = NextResponse.next({ request: { headers } })
  response.headers.set('content-security-policy', csp)
  return response
}

export const config = { matcher: ['/((?!_next/static|_next/image|favicon.ico).*)'] }
