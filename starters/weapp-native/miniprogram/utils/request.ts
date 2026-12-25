import { base } from './config'

/** offline 没连上；timeout 等太久；login 没登录或过期；refused 后端不答应（看 code）；server 后端坏了。 */
export type Trouble = 'offline' | 'timeout' | 'login' | 'refused' | 'server'

export class ApiError extends Error {
  readonly kind: Trouble
  readonly status: number
  readonly code: string
  constructor(kind: Trouble, status = 0, code = '') {
    super(`${kind} ${status} ${code}`.trim())
    this.kind = kind
    this.status = status
    this.code = code
  }
}

const COOKIES = 'cookies'
/** 微信不替我们存 cookie：自己记下，下次带上。 */
function remember(cookies: string[]) {
  if (!cookies.length) return
  const jar: Record<string, string> = wx.getStorageSync(COOKIES) || {}
  for (const cookie of cookies) {
    const [pair = ''] = cookie.split(';')
    const at = pair.indexOf('=')
    const name = pair.slice(0, at).trim()
    if (/;\s*max-age=0\b/i.test(cookie)) delete jar[name]
    else jar[name] = pair.slice(at + 1).trim()
  }
  wx.setStorageSync(COOKIES, jar)
}
const cookie = () => Object.entries((wx.getStorageSync(COOKIES) || {}) as Record<string, string>).map(([name, value]) => `${name}=${value}`).join('; ')
export const forgetLogin = () => wx.removeStorageSync(COOKIES)

/**
 * 所有请求只走这里。服务器只要回了话，不管状态码多少，微信都进 success；断网、超时才进 fail。这里统一变成 ApiError。
 * 同时最多 10 个请求，不写 timeout 就等 60 秒。
 * https://developers.weixin.qq.com/miniprogram/dev/framework/ability/network.html
 */
export function call<T>(method: 'GET' | 'POST' | 'PUT' | 'DELETE', path: string, data?: WechatMiniprogram.IAnyObject): Promise<T> {
  return new Promise((resolve, reject) => {
    const saved = cookie()
    wx.request({
      url: base() + path, method, data, timeout: 10_000, header: saved ? { cookie: saved } : {},
      success: ({ statusCode, data: body, cookies }) => {
        remember(cookies ?? [])
        if (statusCode < 300) return resolve(body as T)
        const { code, error } = (typeof body === 'object' ? body : {}) as { code?: string; error?: string }
        if (statusCode === 401) forgetLogin()
        reject(new ApiError(statusCode === 401 ? 'login' : statusCode < 500 ? 'refused' : 'server', statusCode, code ?? error))
      },
      fail: ({ errMsg }) => reject(new ApiError(/timeout/.test(errMsg) ? 'timeout' : 'offline')),
    })
  })
}
