// 内置组件替身怎么动：输入、开关、选择、轮播、跳转、表单。和微信对得上的部分才写，别的一用就停，说出名字。
import { pick } from './panel.js'
import { take } from './phone.js'

const host = (me) => me._$.getBackendElement()
/** 替身模板里 class="i" 的那个元素。样式隔离会给 class 加前缀，所以看结尾。 */
const part = (el, name = 'i') => el?.querySelector(`:scope > [class$="--${name}"]`)
/** 停下来报名字。先写一行控制台报错：页面自己把错误接住了，checkState 也看得到。 */
export function stop(what, more = '') {
  const said = `浏览器替身没有${what}：${more && more + '；别的'}在 preview/ 里补一个，或者这个状态只能在开发者工具、真机里看`
  refuse(said)
}
/** 写得不对、微信里会出事的，也这样停。 */
export function refuse(said) { console.error(said); throw new Error(said) }

/** 表单收得到的东西：浏览器元素上记着叫什么、现在的值、怎么清空。虚拟节点（virtualHost）自己没有元素，记在它的第一个孩子上。 */
export const field = (me, value, reset) => { (host(me) ?? me._$.getShadowRoot().childNodes[0].getBackendElement()).previewField = { name: () => me.data.name, value, reset } }
const inOther = (el, form) => { for (let e = el.parentElement; e && e !== form; e = e.parentElement) if (e.previewField) return true; return false }
const fieldsOf = (form) => [...form.querySelectorAll('*')].filter((el) => el.previewField && !inOther(el, form)).map((el) => el.previewField)
const FORMS = new WeakMap()
const press = (el) => { if (el.tabIndex < 0) el.tabIndex = 0; el.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target === el) el.click() }) }

const typed = {
  attached() {
    const el = part(host(this))
    const grow = () => { if (this.data.autoHeight) { host(this).style.height = 'auto'; el.style.height = 'auto'; el.style.height = `${el.scrollHeight}px` } }
    for (const name of ['input', 'focus', 'blur']) el.addEventListener(name, (e) => { e.stopPropagation(); this.triggerEvent(name, { value: el.value, cursor: el.selectionStart }); grow() })
    el.addEventListener('change', (e) => e.stopPropagation())
    el.addEventListener('keydown', (e) => { if (e.key === 'Enter' && el.tagName === 'INPUT') this.triggerEvent('confirm', { value: el.value }) })
    field(this, () => el.value, () => { el.value = '' })
    if (this.data.focus) setTimeout(() => el.focus())
    setTimeout(grow)
  },
  observers: {
    value(value) { const el = part(host(this)); if (el && el.value !== value) el.value = value },
    focus(on) { const el = part(host(this)); if (el && on) setTimeout(() => el.focus()) },
  },
}

const MODES = { scaleToFill: 'object-fit:fill', aspectFit: 'object-fit:contain', aspectFill: 'object-fit:cover', widthFix: 'height:auto', heightFix: 'width:auto' }

// 微信文档列的那些标签；别的连同里面的内容都不画。https://developers.weixin.qq.com/miniprogram/dev/component/rich-text.html
const TAGS = /^(a|abbr|address|article|aside|b|bdi|bdo|big|blockquote|br|caption|center|cite|code|col|colgroup|dd|del|div|dl|dt|em|fieldset|font|footer|h[1-6]|header|hr|i|img|ins|label|legend|li|mark|nav|ol|p|pre|q|rt|ruby|s|section|small|span|strong|sub|sup|table|tbody|td|tfoot|th|thead|tr|tt|u|ul)$/
const ATTRS = /^(class|style|alt|src|width|height|colspan|rowspan|align|start|type|dir|span)$/
function rich(node) {
  if (typeof node === 'string') return document.createTextNode(node)
  if (node instanceof Node) {
    if (node.nodeType === 3) return node.cloneNode()
    if (node.nodeType !== 1) return document.createTextNode('')
    return rich({ name: node.localName, attrs: Object.fromEntries([...node.attributes].map((a) => [a.name, a.value])), children: [...node.childNodes] })
  }
  if (node.type === 'text') return document.createTextNode(node.text ?? '')
  const name = String(node.name ?? '').toLowerCase()
  if (!TAGS.test(name)) return document.createTextNode('')
  const el = document.createElement(name)
  for (const [key, value] of Object.entries(node.attrs ?? {})) if (ATTRS.test(key)) el.setAttribute(key, value)
  el.append(...(node.children ?? []).map(rich))
  return el
}

/** 按钮替我们问手机的。事件名就是它的小写。 */
const ASKS = ['getPhoneNumber', 'getRealtimePhoneNumber', 'chooseAvatar', 'agreePrivacyAuthorization', 'openSetting']

const behave = {
  image: {
    methods: { ok(e) { const el = e?.target && host(this).querySelector('img'); this.triggerEvent('load', { width: el?.naturalWidth ?? 0, height: el?.naturalHeight ?? 0 }) }, bad() { this.triggerEvent('error', { errMsg: 'load fail' }) } },
    observers: { mode(mode) {
      if (!MODES[mode]) stop(` <image> 的 mode="${mode}"`)
      this.setData({ fit: MODES[mode] })
      const el = host(this)
      if (el && mode === 'widthFix') el.style.height = 'auto'
      if (el && mode === 'heightFix') el.style.width = 'auto'
    } },
    attached() { if (this.data.mode === 'widthFix') host(this).style.height = 'auto'; if (this.data.mode === 'heightFix') host(this).style.width = 'auto' },
  },
  input: typed,
  textarea: typed,
  button: {
    attached() {
      press(host(this))
      this._$.addListener('tap', () => {
        const { openType, formType, disabled } = this.data
        if (disabled) return
        if (openType) {
          const said = ASKS.includes(openType) ? take(openType) ?? stop(` <button open-type="${openType}">`, `测试里先用 phone(page, '${openType}', …) 说好怎么答`) : stop(` <button open-type="${openType}">`)
          return this.triggerEvent(openType.toLowerCase(), { errMsg: said.errMsg ?? `${openType}:ok`, ...said.value }) // 成不成都是这一个事件
        }
        const form = formType && host(this).closest('wx-form')
        if (form && FORMS.has(form)) FORMS.get(form)[formType === 'reset' ? 'clear' : 'send']()
      })
    },
  },
  label: {
    attached() {
      const el = host(this)
      el.addEventListener('click', (e) => {
        const at = this.data.for ? el.closest('wx-page')?.querySelector(`[id$="${CSS.escape(this.data.for)}"]`) : el
        const control = at?.matches('input,textarea') ? at : at?.querySelector('input,textarea')
        if (!control || control === e.target || control.disabled) return
        if (control.type === 'checkbox') control.click()
        else control.focus()
      })
    },
  },
  canvas: {
    attached() {
      const el = part(host(this)), { type, disableScroll } = this.data
      if (type !== '2d') stop(type ? ` <canvas type="${type}">` : '不写 type 的旧 <canvas>（微信也不再维护，写 type="2d"）')
      if (disableScroll) el.style.touchAction = 'none'
    },
  },
  form: {
    attached() { FORMS.set(host(this), this) },
    methods: {
      send() { this.triggerEvent('submit', { value: Object.fromEntries(fieldsOf(host(this)).filter((f) => f.name()).map((f) => [f.name(), f.value()])) }) },
      clear() { for (const f of fieldsOf(host(this))) f.reset(); this.triggerEvent('reset', {}) },
    },
  },
  switch: {
    attached() {
      const el = part(host(this))
      if (this.data.type !== 'switch') stop(` <switch type="${this.data.type}">`)
      const set = (checked) => { el.checked = checked; this.setData({ checked }) }
      el.addEventListener('change', (e) => { e.stopPropagation(); set(el.checked); this.triggerEvent('change', { value: el.checked }) })
      field(this, () => el.checked, () => set(false))
    },
    observers: { checked(on) { const el = part(host(this)); if (el) el.checked = on } },
  },
  picker: {
    attached() {
      field(this, () => this.data.value, () => this.setData({ value: this.data.mode === 'multiSelector' ? [] : '' }))
      this._$.addListener('tap', () => {
        const { mode, range, rangeKey, value, start, end, fields, headerText, disabled } = this.data
        if (disabled) return
        if (!['selector', 'multiSelector', 'date', 'time'].includes(mode)) stop(` <picker mode="${mode}">`)
        if (mode === 'date' && !['day', 'month'].includes(fields)) stop(` <picker fields="${fields}">`)
        const words = (list) => (list ?? []).map((one) => String(rangeKey ? one[rangeKey] : one))
        pick({
          title: headerText || '请选择', mode: mode === 'date' && fields === 'month' ? 'month' : mode, value, start, end,
          columns: () => (mode === 'multiSelector' ? this.data.range.map(words) : [words(range)]),
          moved: (column, index) => this.triggerEvent('columnchange', { column, value: index }),
          done: (chosen) => { this.setData({ value: chosen }); this.triggerEvent('change', { value: chosen }) },
          left: () => this.triggerEvent('cancel', {}),
        })
      })
    },
  },
  navigator: {
    attached() {
      press(host(this))
      this._$.addListener('tap', () => {
        const { url, openType, delta, target } = this.data
        if (target !== 'self') stop(` <navigator target="${target}">`)
        const go = { navigate: 'navigateTo', redirect: 'redirectTo', switchTab: 'switchTab', reLaunch: 'reLaunch', navigateBack: 'navigateBack' }[openType]
        if (!go) stop(` <navigator open-type="${openType}">`)
        const tell = (name) => (detail) => this.triggerEvent(name, detail)
        globalThis.wx[go]({ url, delta, success: tell('success'), fail: (e) => { console.error(e.errMsg); tell('fail')(e) }, complete: tell('complete') })
      })
    },
  },
  'rich-text': {
    attached() { this.draw() },
    methods: { draw() {
      const el = part(host(this)), { nodes } = this.data
      if (!el) return
      el.replaceChildren(...(Array.isArray(nodes) ? nodes : [...new DOMParser().parseFromString(String(nodes ?? ''), 'text/html').body.childNodes]).map(rich))
    } },
    observers: { nodes() { this.draw() } },
  },
  'scroll-view': {
    attached() {
      const el = host(this), at = {}
      this.lay()
      el.addEventListener('scroll', () => {
        const { scrollTop, scrollLeft, scrollHeight, scrollWidth, clientHeight, clientWidth } = el
        this.triggerEvent('scroll', { scrollTop, scrollLeft, scrollHeight, scrollWidth })
        const x = this.data.scrollX && !this.data.scrollY
        const near = { scrolltoupper: (x ? scrollLeft : scrollTop) <= this.data.upperThreshold, scrolltolower: (x ? scrollWidth - clientWidth - scrollLeft : scrollHeight - clientHeight - scrollTop) <= this.data.lowerThreshold }
        for (const [name, on] of Object.entries(near)) { if (on && !at[name]) this.triggerEvent(name, { direction: x ? (name.endsWith('lower') ? 'right' : 'left') : name.endsWith('lower') ? 'bottom' : 'top' }); at[name] = on }
      })
    },
    methods: { lay() {
      const el = host(this), { scrollX, scrollY } = this.data
      if (!el) return
      Object.assign(el.style, { overflowX: scrollX ? 'auto' : 'hidden', overflowY: scrollY ? 'auto' : 'hidden', scrollbarWidth: this.data.showScrollbar ? '' : 'none', display: this.data.hidden ? 'none' : this.data.enableFlex ? 'flex' : '' })
      if (scrollX || scrollY) el.tabIndex = 0
    } },
    observers: {
      'scrollX,scrollY,enableFlex,showScrollbar'() { this.lay() },
      scrollTop(y) { const el = host(this); if (el) setTimeout(() => { el.scrollTop = y }) },
      scrollLeft(x) { const el = host(this); if (el) setTimeout(() => { el.scrollLeft = x }) },
      scrollIntoView(id) { const el = host(this); if (el && id) setTimeout(() => el.querySelector(`[id$="${CSS.escape(id)}"]`)?.scrollIntoView({ block: 'start' })) },
    },
  },
  swiper: { // 用位移，不用浏览器的滚动：整页截图、换宽度时，滚动的位置会被浏览器挪掉
    attached() {
      const el = host(this), track = part(el, 's'), dots = part(el, 'd'), items = () => [...track.querySelectorAll('wx-swiper-item')]
      let now = 0, from
      const paint = () => {
        const { vertical, indicatorDots, indicatorColor, indicatorActiveColor } = this.data
        track.style.flexDirection = vertical ? 'column' : 'row'
        track.style.transform = `translate${vertical ? 'Y' : 'X'}(${-100 * now}%)`
        el.style.touchAction = vertical ? 'pan-x' : 'pan-y'
        items().forEach((one, n) => { one.inert = n !== now })
        dots.replaceChildren(...(indicatorDots ? items() : []).map((_, n) => { const dot = document.createElement('i'); dot.style.cssText = `width:8px;height:8px;border-radius:50%;background:${n === now ? indicatorActiveColor : indicatorColor}`; return dot }))
      }
      this.turn = (to, source) => {
        const count = items().length, next = this.data.circular && count ? (to + count) % count : Math.max(0, Math.min(count - 1, to))
        if (next === now || !count) return
        now = next; paint()
        this.triggerEvent('change', { current: now, currentItemId: '', source })
        setTimeout(() => this.triggerEvent('animationfinish', { current: now, currentItemId: '', source }), this.data.duration)
      }
      el.addEventListener('pointerdown', (e) => { from = this.data.vertical ? e.clientY : e.clientX })
      addEventListener('pointerup', this.lift = (e) => { if (from === undefined) return; const far = (this.data.vertical ? e.clientY : e.clientX) - from; from = undefined; if (Math.abs(far) > 40) this.turn(now - Math.sign(far), 'touch') })
      this.watcher = new MutationObserver(() => { if (now >= items().length) now = 0; paint() })
      this.watcher.observe(track, { childList: true })
      now = this.data.current; paint()
      const auto = () => { this.timer = setTimeout(() => { if (this.data.autoplay && !matchMedia('(prefers-reduced-motion: reduce)').matches) this.turn(now + 1, 'autoplay'); auto() }, this.data.interval) }
      auto()
    },
    detached() { clearTimeout(this.timer); this.watcher.disconnect(); removeEventListener('pointerup', this.lift) },
    observers: { current(n) { this.turn?.(n, '') } },
  },
}

/** 一个内置组件的定义。aria-role 在浏览器里叫 role；button、navigator 自带角色，能聚焦。 */
export function build(name, role, aria, properties) {
  const { attached, detached, observers, methods } = behave[name] ?? {}
  const paint = (me) => {
    const el = host(me)
    if (!el) return
    for (const a of aria) {
      const value = me.data['aria' + a], key = a === 'Role' ? 'role' : 'aria-' + a.toLowerCase()
      const inner = (a === 'Label' && part(el)?.matches('input,textarea,img')) || (a === 'Role' && part(el)?.matches('input,textarea')) // 名字和角色归里面真正的控件
      if (inner || value === undefined || value === null || value === '') el.removeAttribute(key)
      else el.setAttribute(key, String(value))
    }
    if (role && !el.getAttribute('role')) el.setAttribute('role', role)
    if (el.getAttribute('role') === 'button' && el.tabIndex < 0) el.tabIndex = 0
    if (properties.disabled && !part(el)) { if (me.data.disabled) el.setAttribute('aria-disabled', 'true'); el.style.pointerEvents = me.data.disabled && name === 'button' ? 'none' : '' }
    if (me.dataset?.main !== undefined) el.setAttribute('data-main', '') // 页面规则靠它认主内容
    el.style.display = me.data.hidden ? 'none' : ''
  }
  const common = globalThis.Behavior({ properties, lifetimes: { attached() { paint(this) } }, observers: { '**'() { paint(this) } } })
  return { behaviors: [common], lifetimes: { ...(attached && { attached }), ...(detached && { detached }) }, ...(observers && { observers }), ...(methods && { methods }) }
}
