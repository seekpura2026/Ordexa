// wx 接口在浏览器里的替身。没写的一调就停，说出是哪个，不返回假的成功。
import { hosts, info } from 'preview-config'
import { stop } from './behave.js'
import { audio } from './audio.js'
import { loaded } from './canvas.js'
import { names, promised, show, take, temporary } from './phone.js'
import { modal, sheet, toast } from './panel.js'

// 打开时窗口高 800 以上的，当它是有刘海的手机。开了以后再换宽度不变：手机也不会变
export const BAR = innerHeight >= 800 ? 59 : 20
const NAV = 44
document.documentElement.style.setProperty('--bar', `${BAR}px`)
/** 页面从屏幕多高的地方开始：自定义导航栏的从最上面。 */
export const under = () => (document.body.classList.contains('custom') ? 0 : BAR + NAV)
/** 震动、放声音，浏览器里看不出来：记下来，测试用 page.evaluate(() => preview.did) 看。 */
export const did = []
const note = (name, more) => did.push({ name, ...more })

/** 自己的字。https 网址或 Data URL；不写 global 的只在当前页面算数。https://developers.weixin.qq.com/miniprogram/dev/api/ui/font/wx.loadFontFace.html */
export const pageFonts = new WeakMap()
const loadFontFace = (o) => answer(o, async () => {
  const bad = (why) => { throw { errMsg: `loadFontFace:fail ${why}`, status: 'error' } }
  const source = /^\s*(?:url\(\s*)?["']?(.*?)["']?\s*\)?\s*$/s.exec(o.source)[1], page = globalThis.getCurrentPages().at(-1)
  if (!o.global && !page) bad('还没有页面，在 app.ts 里调要写 global: true')
  let from = source, more
  if (!source.startsWith('data:')) {
    const url = URL.parse(source) ?? bad('网址读不懂'), mine = hosts.includes(url.origin)
    if (url.protocol !== 'https:' && !mine) bad('要 https 网址，不能是包里的路径')
    if (mine) [from, more] = [url.pathname + url.search, { headers: { 'x-preview': '1' } }]
  }
  const reply = await fetch(from, more).catch((e) => bad(e.message))
  if (!reply.ok) bad(`状态码 ${reply.status}`)
  const face = new FontFace(o.family, await reply.arrayBuffer(), { style: o.desc?.style ?? 'normal', weight: o.desc?.weight ?? 'normal' })
  await face.load().catch(() => bad('不是认得的字体文件'))
  document.fonts.add(face); loaded.add(face)
  if (!o.global) pageFonts.set(page, [...(pageFonts.get(page) ?? []), face])
  return { status: 'loaded', errMsg: 'loadFontFace:ok' }
})
/** 照微信的规矩回话：给了回调就走回调，没给就是 Promise。 */
function answer(o, work) {
  const told = o?.success || o?.fail || o?.complete
  const run = new Promise((done) => setTimeout(done)).then(work)
  if (!told) return run
  run.then((r) => { o.success?.(r); o.complete?.(r) }, (e) => { const r = { errMsg: e.errMsg ?? e.message, ...e }; o.fail?.(r); o.complete?.(r) })
}
const ok = (name, more) => (o) => answer(o, () => ({ errMsg: `${name}:ok`, ...more }))
const load = (key) => { const text = localStorage.getItem(key); return text === null ? '' : JSON.parse(text) }

/** 请求真的发出去：发给 serve.mjs，由它转给后端。cookie 走另外的头：浏览器会自己存 cookie、自己带上，微信不会。make 给出方法、正文；read 把回话变成微信的样子。 */
function send(name, o, make, read) {
  const off = new AbortController()
  const fail = (errMsg, more) => { const r = { errMsg: `${name}:fail ${errMsg}`, ...more }; o.fail?.(r); o.complete?.(r) }
  const task = new Proxy({ abort: () => off.abort() }, { get: (t, key) => (key in t || typeof key !== 'string' ? t[key] : stop(` wx.${name}() 返回的 ${key}`)) })
  const url = URL.parse(o.url)
  if (!url) { setTimeout(() => fail('invalid url')); return task }
  if (!hosts.includes(url.origin)) { setTimeout(() => fail('url not in domain list', { errno: 600002 })); return task }
  const headers = { 'x-preview': '1' }
  for (const [key, value] of Object.entries(o.header ?? {})) headers[key.toLowerCase()] = String(value)
  if (headers.cookie) { headers['x-preview-cookie'] = encodeURIComponent(headers.cookie); delete headers.cookie }
  let late = false
  const timer = setTimeout(() => { late = true; off.abort() }, o.timeout ?? 60_000) // 微信默认 60 秒
  Promise.resolve().then(() => make(url, headers))
    .then((more) => fetch(url.pathname + url.search, { headers, signal: off.signal, credentials: 'omit', ...more }))
    .then(async (r) => {
      const header = Object.fromEntries(r.headers), cookies = JSON.parse(decodeURIComponent(header['x-preview-set-cookie'] ?? '%5B%5D'))
      delete header['x-preview-set-cookie']
      return { statusCode: r.status, header, cookies, errMsg: `${name}:ok`, ...await read(r, url) }
    })
    .then((r) => { o.success?.(r); o.complete?.(r) }, (e) => fail(late ? 'timeout' : e.name === 'AbortError' ? 'abort' : e.message))
    .finally(() => clearTimeout(timer))
  return task
}
function request(o) {
  if (o.responseType && o.responseType !== 'text') stop(` wx.request 的 responseType "${o.responseType}"`)
  return send('request', o, (url, headers) => {
    const method = (o.method ?? 'GET').toUpperCase()
    headers['content-type'] ??= 'application/json'
    let body
    if (method === 'GET') for (const [key, value] of Object.entries(o.data ?? {})) url.searchParams.set(key, value)
    else if (o.data !== undefined) body = typeof o.data === 'string' ? o.data : headers['content-type'].includes('urlencoded') ? String(new URLSearchParams(o.data)) : JSON.stringify(o.data)
    return { method, body }
  }, async (r) => {
    const text = await r.text()
    if ((o.dataType ?? 'json') === 'json') try { return { data: JSON.parse(text) } } catch { /* 不是 JSON 就给原文，微信也是 */ }
    return { data: text }
  })
}
/** 上传：filePath 是选图、拍照、下载给的临时路径，内容原样发出去。回话里的 data 是文字，要自己 JSON.parse。 */
const uploadFile = (o) => send('uploadFile', o, async (_, headers) => {
  if (!String(o.filePath).startsWith('blob:')) throw new Error(`file doesn't exist ${o.filePath}`)
  const body = new FormData(), blob = await fetch(o.filePath).then((r) => r.blob())
  for (const [key, value] of Object.entries(o.formData ?? {})) body.append(key, String(value))
  body.append(o.name, blob, decodeURIComponent(o.filePath.split('#')[1] ?? 'file'))
  delete headers['content-type'] // 分隔符由浏览器写
  return { method: 'POST', body }
}, async (r) => ({ data: await r.text() }))
/** 下载：服务器回了话就算 success，404 也是，要看 statusCode。 */
const downloadFile = (o) => {
  if (o.filePath) stop(' wx.downloadFile 的 filePath')
  return send('downloadFile', o, () => ({}), async (r, url) => ({ tempFilePath: temporary(await r.blob(), decodeURIComponent(url.pathname.split('/').at(-1))) }))
}

const real = {
  // 这台手机
  getAccountInfoSync: () => ({ miniProgram: { appId: 'touristappid', envVersion: 'develop', version: '' } }),
  getWindowInfo: () => ({ pixelRatio: devicePixelRatio, screenWidth: innerWidth, screenHeight: innerHeight, windowWidth: innerWidth, windowHeight: innerHeight - under(), statusBarHeight: BAR, safeArea: { left: 0, right: innerWidth, top: BAR, bottom: innerHeight - 34, width: innerWidth, height: innerHeight - BAR - 34 } }),
  getAppBaseInfo: () => ({ SDKVersion: info.lib, language: 'zh_CN', theme: 'light', version: '8.0.60', host: { env: 'WeChat' } }),
  getDeviceInfo: () => ({ platform: 'ios', system: 'iOS 18.0', brand: 'preview', model: 'preview' }),
  getSystemInfoSync: () => ({ ...real.getWindowInfo(), ...real.getAppBaseInfo(), ...real.getDeviceInfo() }),
  getMenuButtonBoundingClientRect: () => ({ width: 87, height: 32, top: BAR + 6, bottom: BAR + 38, right: innerWidth - 7, left: innerWidth - 94 }),
  nextTick: (f) => queueMicrotask(f),
  canIUse: (name) => { const [one] = String(name).split('.'); return one in real || promised(one) },
  // 存在手机里的
  getStorageSync: load,
  setStorageSync: (key, value) => localStorage.setItem(key, JSON.stringify(value)),
  removeStorageSync: (key) => localStorage.removeItem(key),
  clearStorageSync: () => localStorage.clear(),
  getStorage: (o) => answer(o, () => { if (localStorage.getItem(o.key) === null) throw { errMsg: 'getStorage:fail data not found' }; return { data: load(o.key), errMsg: 'getStorage:ok' } }),
  setStorage: (o) => answer(o, () => { real.setStorageSync(o.key, o.data); return { errMsg: 'setStorage:ok' } }),
  removeStorage: (o) => answer(o, () => { localStorage.removeItem(o.key); return { errMsg: 'removeStorage:ok' } }),
  // 提示
  showToast: (o) => { toast(o); return ok('showToast')(o) },
  hideToast: (o) => { document.querySelector('#toast')?.remove(); return ok('hideToast')(o) },
  showLoading: (o) => { toast(o, true); return ok('showLoading')(o) },
  hideLoading: (o) => { document.querySelector('#toast')?.remove(); return ok('hideLoading')(o) },
  showModal: (o) => answer(o, () => modal(o)),
  showActionSheet: (o) => answer(o, () => sheet(o)),
  vibrateShort: (o) => { note('vibrateShort', { type: o?.type }); return ok('vibrateShort')(o) },
  vibrateLong: (o) => { note('vibrateLong'); return ok('vibrateLong')(o) },
  createInnerAudioContext: () => audio(note),
  loadFontFace,
  hideKeyboard: (o) => { document.activeElement?.blur(); return ok('hideKeyboard')(o) },
  // 页面
  setNavigationBarTitle: (o) => { document.querySelector('#nav-title').textContent = o.title; document.title = o.title; return ok('setNavigationBarTitle')(o) },
  setNavigationBarColor: (o) => { Object.assign(document.querySelector('#bar').style, { color: o.frontColor, background: o.backgroundColor }); return ok('setNavigationBarColor')(o) },
  pageScrollTo: (o) => { scrollTo(0, o.selector ? document.querySelector('.page-box:not([hidden])').querySelector(`[id$="${CSS.escape(o.selector.replace(/^#/, ''))}"]`).getBoundingClientRect().top + scrollY - under() : o.scrollTop); return ok('pageScrollTo')(o) },
  stopPullDownRefresh: ok('stopPullDownRefresh'),
  // 登录：code 只能用一次，拿去让自己的后端换 openid。这里给的是假的，微信不认；后端测试时要把请求发给一个假的 code2Session。
  // https://developers.weixin.qq.com/miniprogram/dev/framework/open-ability/login.html
  login: (o) => answer(o, () => ({ code: `preview-${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`, errMsg: 'login:ok' })),
  request, uploadFile, downloadFile,
}
export const answerWith = answer
/** 测试说好的回答里，有没有替身自己会做的。 */
export const own = () => names().find((name) => name in real) ?? ''
/** 说好了的照着答；调的时候已经答完了，照旧停下来。名字以 Sync 结尾的直接给值。 */
const phoned = (name) => (o) => {
  const said = take(name) ?? unknown(name)
  if (name.endsWith('Sync')) { if (said.errMsg) throw new Error(said.errMsg); return said.value }
  return answer(o, () => { if (said.errMsg) throw { errMsg: said.errMsg }; return { errMsg: `${name}:ok`, ...said.value } })
}
const unknown = (name) => stop(` wx.${name}`, '扫码、付款、选图这类手机才答得上来的，测试里先用 phone() 说好怎么答')
export function install(extra) {
  Object.assign(real, extra)
  show()
  globalThis.wx = new Proxy(real, { get: (t, key) => (key in t || typeof key !== 'string' ? t[key] : promised(key) ? phoned(key) : unknown(key)) })
}
