// 浏览器里的壳：导航栏、胶囊、底部栏、页面栈、页面生命周期。
import { glassEasel } from 'glass-easel-miniprogram-adapter'
import { BAR, answerWith, did, install, own, pageFonts, under } from './wx.js'
import { teach } from './canvas.js'
import { covered } from './covered.js'
import { field, stop } from './behave.js'
import { pages, tabs, home } from 'preview-config' // pages：{路径: {title, custom, reach}}

const set = Element.prototype.setAttribute // style="width:40rpx"：样式文件里的 rpx 编译时换过了，写在标签上的在这里换
Element.prototype.setAttribute = function (n, v) { return set.call(this, n, n === 'style' ? String(v).replace(/(-?[\d.]+)rpx/g, (_, x) => `${x / 7.5}vw`) : v) }
// behaviors: ['wx://form-field'] 这类微信自带的，适配器不认字符串，换成同名属性的空壳
const builtin = {
  'wx://form-field': { properties: { name: String, value: null }, lifetimes: { attached() { field(this, () => this.data.value, () => this.setData({ value: '' })) } } },
  'wx://form-field-group': {}, 'wx://form-field-button': {}, 'wx://component-export': {},
}
for (const kind of ['Component', 'Behavior']) {
  let now
  Object.defineProperty(globalThis, kind, { configurable: true, get: () => now, set(make) {
    now = make && Object.assign((def) => def === undefined ? make() : make({ ...def, ...(def.behaviors && { behaviors: def.behaviors.map((b) => {
      if (typeof b !== 'string') return b
      if (!builtin[b]) stop(` behaviors 里的 ${b}`)
      return globalThis.Behavior(builtin[b])
    }) }) }), { trait: make.trait })
  } })
}
// 手指在哪：微信写在 e.touches、e.changedTouches 上，适配器放在别处。画布上的是离画布左上角多远的 x、y
// https://developers.weixin.qq.com/miniprogram/dev/framework/view/wxml/event.html
for (const name of ['touches', 'changedTouches']) Object.defineProperty(glassEasel.Event.prototype, name, { get() {
  const from = this.getOriginalEvent()
  return [...from?.[name] ?? []].map(({ identifier, clientX, clientY, pageX, pageY, target }) => {
    if (target.localName !== 'canvas') return { identifier, clientX, clientY: clientY - under(), pageX, pageY: pageY - under() }
    const at = target.getBoundingClientRect()
    return { identifier, x: clientX - at.left, y: clientY - at.top }
  })
} })
globalThis.getRegExp = (text, flags) => new RegExp(text, flags)
globalThis.getDate = (...a) => new Date(...a)

// 启动就出错时把话写在页面上，不留一张白屏
const dead = (why) => { if (!document.querySelector('wx-page')) document.querySelector('#pages').textContent = '小程序没起来：' + why }
addEventListener('error', (e) => dead(e.message))
addEventListener('unhandledrejection', (e) => dead(e.reason?.message ?? e.reason))

// 页面栈最多十层。https://developers.weixin.qq.com/miniprogram/dev/api/route/wx.navigateTo.html
const MOST = 10
const $ = (id) => document.querySelector(id)
const stack = [], kept = new Map() // kept：底部栏各页，切走了也留着
const top = () => stack.at(-1)
let app = {}, space, backend
globalThis.App = (o) => { app = o; o.onLaunch?.({ path: '', query: {}, scene: 1001 }); o.onShow?.({ path: '', query: {}, scene: 1001 }) }
globalThis.getApp = () => app
globalThis.getCurrentPages = () => stack.map((p) => p.page)

/** 问号后面的值不解码：微信也是原样给，要自己 decodeURIComponent。 */
function split(url) {
  const at = new URL(url, `${location.origin}/${top()?.path ?? ''}`)
  const query = Object.fromEntries(at.search.slice(1).split('&').filter(Boolean).map((one) => { const n = one.indexOf('='); return n < 0 ? [one, ''] : [one.slice(0, n), one.slice(n + 1)] }))
  return { path: at.pathname.slice(1), query, href: at.pathname + at.search }
}
const fonts = (it, how) => { for (const face of pageFonts.get(it.page) ?? []) document.fonts[how](face) }
const hide = (it) => { fonts(it, 'delete'); it.box.hidden = true; it.scroll = scrollY; it.page.onHide?.(); it.root.getComponent().triggerPageLifetime?.('hide', []) }
function show(it) {
  it.box.hidden = false; fonts(it, 'add')
  const { title, custom } = pages[it.path], tab = tabs.some((t) => t.path === it.path)
  document.title = title; $('#nav-title').textContent = title; $('#back').hidden = stack.length < 2
  document.body.className = [custom && 'custom', tab && 'tabbed'].filter(Boolean).join(' ')
  $('#tabs').hidden = !tab
  for (const one of $('#tabs').children) { const on = one.dataset.path === it.path; if (on) set.call(one, 'aria-current', 'page'); else one.removeAttribute('aria-current'); one.style.color = on ? one.dataset.on : one.dataset.off }
  scrollTo(0, it.scroll ?? 0)
  it.page.onShow?.(); it.root.getComponent().triggerPageLifetime?.('show', [])
}
function open(url) {
  const { path, query, href } = split(url)
  if (!pages[path]) throw new Error(`app.json 里没有这个页面：${path}`)
  if (kept.has(path)) { stack.push(kept.get(path)); return show(top()) }
  const box = document.createElement('div'), mark = document.createElement('span')
  box.className = 'page-box'; box.append(mark); $('#pages').append(box)
  const root = backend.createRoot('page', space, path), page = root.get(), it = { path, page, box, root, href }
  teach(page.createSelectorQuery(), under); page.route = path; page.options = query
  stack.push(it); if (tabs.some((t) => t.path === path)) kept.set(path, it)
  page.onLoad?.(query); root.attach(box, mark); show(it); page.onReady?.()
}
const remove = (it) => { fonts(it, 'delete'); it.page.onUnload?.(); it.root.release(); it.box.remove(); kept.delete(it.path) }
const empty = (tab) => { for (const it of stack.splice(0)) if (tab && kept.has(it.path)) hide(it); else remove(it); if (!tab) for (const it of kept.values()) remove(it) }
const mark = (how) => history[how]({ depth: stack.length }, '', top().href)
const isTab = (url) => tabs.some((t) => t.path === split(url).path)

const go = (name, how) => (o = {}) => answerWith(o, () => { try { how(o) } catch (e) { throw { errMsg: `${name}:fail ${e.message}` } } return { errMsg: `${name}:ok` } })
const nav = {
  navigateTo: go('navigateTo', ({ url }) => {
    if (stack.length >= MOST) throw new Error('webview count limit exceed')
    if (isTab(url)) throw new Error('can not navigateTo a tabbar page')
    const { href, path } = split(url)
    if (!pages[path]) throw new Error(`page "${path}" is not found`)
    hide(top()); open(href); mark('pushState')
  }),
  redirectTo: go('redirectTo', ({ url }) => {
    if (isTab(url)) throw new Error('can not redirectTo a tabbar page')
    const { href, path } = split(url)
    if (!pages[path]) throw new Error(`page "${path}" is not found`)
    remove(stack.pop()); open(href); mark('replaceState')
  }),
  reLaunch: go('reLaunch', ({ url }) => { const { href } = split(url); empty(false); open(href); mark('replaceState') }),
  switchTab: go('switchTab', ({ url }) => { if (!isTab(url)) throw new Error('can not switch to no-tabBar page'); const { href } = split(url); if (stack.length === 1 && top().path === href.slice(1)) return; empty(true); open(href); mark('replaceState') }),
  navigateBack: go('navigateBack', ({ delta = 1 }) => { if (stack.length < 2) throw new Error('cannot navigate back at first page.'); history.go(-Math.min(delta, stack.length - 1)) }),
}
addEventListener('popstate', () => {
  const depth = history.state?.depth ?? 1
  if (stack.length <= depth) return location.reload() // 往前走，或者刷新过、前面的页面不在了
  while (stack.length > depth) remove(stack.pop())
  show(top())
})
$('#back').addEventListener('click', () => nav.navigateBack({ fail() {} }))
addEventListener('scroll', () => {
  const it = top()
  if (!it) return
  it.page.onPageScroll?.({ scrollTop: scrollY })
  const near = document.documentElement.scrollHeight - innerHeight - scrollY <= pages[it.path].reach
  if (near && !it.near) it.page.onReachBottom?.()
  it.near = near
})
for (const { path, text, icon, color, selected } of tabs) {
  const one = document.createElement('button')
  Object.assign(one.dataset, { path, off: color, on: selected })
  if (icon) one.append(Object.assign(document.createElement('img'), { src: icon, alt: '' }))
  one.append(text); one.addEventListener('click', () => nav.switchTab({ url: '/' + path, fail: console.error })); $('#tabs').append(one)
}
/** 浏览器里做不出的手势，测试这样叫：await page.evaluate(() => preview.pullDown()) */
globalThis.preview = { pullDown: () => top().page.onPullDownRefresh?.(), did, own, covered: (width) => covered(width, BAR) }

install({
  ...nav,
  createSelectorQuery: () => { const query = top().page.createSelectorQuery(), within = query.in?.bind(query); return Object.assign(query, { in: (component) => within?.(component) ?? component.createSelectorQuery() }) },
})
// 先装好 App、wx，再载入小程序的代码
import('code/index.js').then((m) => {
  const code = m.default ?? m
  const context = new glassEasel.CurrentWindowBackendContext()
  code.registerGlobalEventListener(context); space = code.codeSpace; backend = code.initWithBackend(context)
  open(location.pathname === '/' ? '/' + home : location.pathname + location.search)
  mark('replaceState')
}).catch((e) => { console.error(e); dead(e.message) })
