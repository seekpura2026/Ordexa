#!/usr/bin/env node
/* 看样板页：截图、点一遍、量对比、量宽窄、称重量。不要项目代码，只要手边有个装了 playwright 的目录。
 *
 *   NODE_PATH=<装了 playwright 的目录>/node_modules node <skill>/tool/look.cjs <做什么> <页面.html 或网址，可以带 #状态> [选项]
 *
 * shot      截图，只管截。
 *     node look.cjs shot demo.html#出错 --size 1440x900,390x844 --full --out /tmp/图
 *     --size 几种大小，逗号隔开；--full 整页；--y 600 先滚到哪；--half 宽高各减一半，等于放大两倍；--still 关掉动效
 *     --grey 调灰再调糊，看眼睛不好的人还认不认得出；--slow 处理器放慢六倍，报多久画出来
 * press     把看得见、能点的都点一遍，每次从新打开的页面开始。列出：点了没反应的、点出脚本错误的、点不到的、弹层里被盖住的。
 *     node look.cjs press demo.html                     （弹层里的按钮只查点不点得到，不往下点；输入框和原生下拉不点）
 * contrast  字和背后真的像素比。大字 3:1，其余 4.5:1。从上滚到下一屏一屏查；弹层里的字用 #状态 打开了再查。
 *     node look.cjs contrast demo.html#弹窗
 * fit       几种宽度下页面有没有左右滚、谁撑的；点得到的地方手机上不到 44、电脑上不到 32 的。
 *     node look.cjs fit demo.html --width 320,390,768,1440
 * weigh     首屏真下载了多少，代码、图、字体分开。--max 500 超过 500 KB 就算毛病。
 *     node look.cjs weigh demo.html --max 500
 *
 * 都可以加：--size（fit 用 --width）、--out 图放哪（没写就放临时目录，会打印；不能是页面所在的文件夹）、--wait 1000 打开后多等几毫秒。
 * 600 宽以内当手机：两倍像素、手指点。除了 shot，都关着动效查。不联网：页面要去别处拿的东西不拿，会说出来。
 * 一样毛病一行，最后一行是结论。返回 0 没毛病，1 有毛病，2 用错了或打不开。写着“没查”的，要自己看。
 */
'use strict'
const fs = require('fs'), os = require('os'), path = require('path'), { pathToFileURL, fileURLToPath } = require('url')

const DOES = { shot: ['size', 'full', 'y', 'half', 'still', 'grey', 'slow'], press: ['size'], contrast: ['size'], fit: ['width'], weigh: ['size', 'max'] }
const SWITCH = ['full', 'half', 'still', 'grey', 'slow'], NUMBER = ['y', 'wait', 'max']
class Misuse extends Error {}

// ---- 在页面里跑的 ----
function inPage() {
  const attach = Element.prototype.attachShadow // 关着的影子也打开，不然里面的字查不到
  Element.prototype.attachShadow = function (how) { return attach.call(this, { ...how, mode: 'open' }) }
  const up = (el) => el.parentElement ?? el.getRootNode().host ?? null
  const climb = (el, test) => { for (; el; el = up(el)) if (test(el)) return el; return null }
  const inside = (box, el) => !!climb(el, (e) => e === box)
  const roots = (root = document) => [root, ...[...root.querySelectorAll('*')].flatMap((e) => (e.shadowRoot ? roots(e.shadowRoot) : []))]
  const all = (sel) => roots().flatMap((root) => [...root.querySelectorAll(sel)])
  const flat = (t) => (t ?? '').replace(/\s+/g, ' ').trim()
  const short = (t, n = 24) => ([...flat(t)].length > n ? [...flat(t)].slice(0, n).join('') + '…' : flat(t))
  const name = (el) => {
    const cls = [...el.classList].slice(0, 2).map((c) => '.' + c).join(''), tag = el.tagName.toLowerCase()
    const said = short(el.getAttribute('aria-label') || el.labels?.[0]?.innerText || (/^(submit|button|reset)$/.test(el.type) && el.value) || el.innerText || el.placeholder || el.alt || el.title)
    return `${tag}${el.id ? '#' + el.id : cls}${said ? `“${said}”` : ''}`
  }
  const shown = (el) => el.checkVisibility({ opacityProperty: true, visibilityProperty: true, contentVisibilityAuto: true })
  const onScreen = (r) => r.width > 1 && r.height > 1 && r.right > 0 && r.bottom > 0 && r.left < innerWidth && r.top < innerHeight
  const stack = (x, y) => { // 这一点上从上到下是谁，影子里的也算
    const out = new Set(), dig = (root) => { for (const e of root.elementsFromPoint(x, y)) if (!out.has(e)) { if (e.shadowRoot && !out.has(e.shadowRoot)) { out.add(e.shadowRoot); dig(e.shadowRoot) } out.add(e) } }
    dig(document)
    return [...out].filter((e) => e.nodeType === 1)
  }
  const top = (x, y) => { let e = document.elementFromPoint(x, y); for (let n; e?.shadowRoot && (n = e.shadowRoot.elementFromPoint(x, y)) && n !== e;) e = n; return e }
  const pen = document.createElement('canvas').getContext('2d', { willReadFrequently: true }), colors = new Map()
  const rgba = (text) => { // 什么写法的颜色都让画布换成数
    if (!colors.has(text)) { pen.canvas.width = pen.canvas.height = 1; pen.fillStyle = text; pen.fillRect(0, 0, 1, 1); const [r, g, b, a] = pen.getImageData(0, 0, 1, 1).data; colors.set(text, [r, g, b, a / 255]) }
    return colors.get(text)
  }
  const see = (el) => { let o = 1; climb(el, (e) => { o *= +getComputedStyle(e).opacity; return false }); return o }
  const paints = (el) => /^(IMG|VIDEO|CANVAS|IFRAME|svg)$/.test(el.tagName) || rgba(getComputedStyle(el).backgroundColor)[3] > 0.05 || getComputedStyle(el).backgroundImage !== 'none'
  /** 这一点上看不看得见 el：null 看得见；不然是盖着它的那一个，或者 el 自己（被裁掉、滚出去了）。 */
  const hides = (el, x, y) => {
    while (getComputedStyle(el).display === 'contents' && up(el)) el = up(el)
    for (const e of stack(x, y)) {
      if (e === el) return null
      if (!inside(e, el) && !inside(el, e) && paints(e) && see(e) > 0.05) return e
    }
    return el
  }
  const scroller = () => { // 页面自己不滚时，多半是里面一大块在滚
    const doc = document.scrollingElement ?? document.documentElement
    if (doc.scrollHeight > innerHeight + 1) return doc
    return all('*').filter((e) => e.scrollHeight > e.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(e).overflowY) && e.clientWidth * e.clientHeight > innerWidth * innerHeight / 2 && shown(e))[0] ?? doc
  }

  // ---- 能点的 ----
  const CLICK = 'a[href], button, summary, area[href], input[type=button], input[type=submit], input[type=reset], input[type=image], input[type=checkbox], input[type=radio], input[type=file], [onclick], [role=button], [role=link], [role=tab], [role=menuitem], [role=checkbox], [role=radio], [role=switch], [role=option]'
  const FIELD = 'input:not([type=hidden]), select, textarea'
  const off = (el) => !!climb(el, (e) => e.matches(':disabled, [aria-disabled=true], [inert]'))
  const hand = (el) => getComputedStyle(el).cursor === 'pointer'
  const clicks = () => all('*').filter((el) => {
    const r = el.getBoundingClientRect()
    if (off(el) || !shown(el) || r.width < 2 || r.right + scrollX <= 0 || r.bottom + scrollY <= 0) return false // 藏在屏幕上边、左边外头的“跳到正文”，按键盘才出来
    if (el.matches(CLICK)) return true
    return hand(el) && !el.matches(FIELD) && el.tagName !== 'OPTION' && !climb(up(el), (e) => hand(e) || e.matches(CLICK)) && !el.querySelector(CLICK) && !(el.tagName === 'LABEL' && el.control) // 只有手形，用脚本接的点击
  })
  const mine = (el, hit) => !!hit && (inside(el, hit) || [...(el.labels ?? [])].some((l) => inside(l, hit)))
  const locked = () => [document.documentElement, document.body].some((e) => /hidden|clip/.test(getComputedStyle(e).overflowY))
  /** 滚到看得见。人滚不动的地方（overflow:hidden）不许脚本替他滚。 */
  const bring = (el) => {
    const stuck = []
    climb(up(el), (e) => { const root = e === document.scrollingElement || e === document.body; if (root ? locked() : /hidden|clip/.test(getComputedStyle(e).overflowY)) stuck.push([e, e.scrollTop, e.scrollLeft]); return false })
    el.scrollIntoView({ block: 'center', inline: 'center', behavior: 'instant' })
    for (const [e, t, l] of stuck) { e.scrollTop = t; e.scrollLeft = l }
  }
  /** 折成几行的链接有几个框，拿露出来最多的那个。 */
  const face = (el) => {
    const open = (q) => Math.max(0, Math.min(innerWidth, q.right) - Math.max(0, q.left)) * Math.max(0, Math.min(innerHeight, q.bottom) - Math.max(0, q.top))
    const best = [...el.getClientRects()].sort((a, b) => open(b) - open(a))[0]
    return best && open(best) ? best : el.getBoundingClientRect()
  }
  /** 点不点得到：点得到返回 null，不然说为什么。取五个点，看最上面是不是它自己。 */
  const blocked = (el) => {
    bring(el)
    const r = face(el)
    const l = Math.max(0, r.left), t = Math.max(0, r.top), w = Math.min(innerWidth, r.right) - l, h = Math.min(innerHeight, r.bottom) - t // 比屏幕还大的，看露出来的那块
    if (w < Math.min(r.width, innerWidth) / 2 || h < Math.min(r.height, innerHeight) / 2) return '在屏幕外面，滚不过去'
    const spots = [[0.5, 0.5], [0.25, 0.25], [0.75, 0.25], [0.25, 0.75], [0.75, 0.75]].map(([x, y]) => [l + w * x, t + h * y])
    const bad = spots.map(([x, y]) => top(x, y)).filter((hit) => hit && !mine(el, hit))
    return bad.length > 1 ? `五个点有 ${bad.length} 个点到的是 ${name(bad[0])}` : null
  }
  /** 轮播里没轮到的：被外面一层横着裁掉大半，竖着没裁，同一层里还有别的点得到。返回那一层，不是就返回 null。 */
  const aside = (el) => {
    const r = el.getBoundingClientRect(), shut = []
    climb(up(el), (e) => { if (e !== document.body && e !== document.documentElement && /hidden|clip/.test(getComputedStyle(e).overflowX)) shut.push([e, e.getBoundingClientRect()]); return false })
    const part = (a, b, c, d) => (Math.min(b, d) - Math.max(a, c)) / (b - a) // a 到 b 这一段有多少落在 c 到 d 里
    if (shut.some(([, q]) => part(r.top, r.bottom, q.top, q.bottom) < 0.5)) return null
    const box = shut.find(([, q]) => part(r.left, r.right, q.left, q.right) < 0.5)?.[0]
    return box && clicks().some((e) => e !== el && inside(box, e) && !blocked(e)) ? box : null
  }
  const lines = (box) => { // 每段字各行的框
    const out = []
    for (const root of [box, ...(box.querySelectorAll ? [...box.querySelectorAll('*')] : [])].flatMap((e) => (e.shadowRoot ? [e, e.shadowRoot] : [e]))) for (const node of root.childNodes) {
      const el = node.parentElement ?? root.host
      if (node.nodeType !== 3 || !flat(node.data) || /^(SCRIPT|STYLE|NOSCRIPT|TITLE|OPTION|TEXTAREA)$/.test(el?.tagName)) continue
      const range = document.createRange(); range.selectNodeContents(node)
      for (const r of range.getClientRects()) if (r.width > 1 && r.height > 1) out.push({ el, r, text: node.data })
    }
    return out
  }

  let before = new Set(), picked = null, from = ''
  const seen = () => new Set(all('body *').filter((e) => onScreen(e.getBoundingClientRect()) && shown(e)))
  const state = () => ({ url: location.href.replace(/#$/, ''), text: roots().map((r) => (r === document ? document.body.innerText : [...r.children].map((c) => c.innerText ?? '').join(' '))).join('\n'), high: document.documentElement.scrollHeight, at: [scrollX, scrollY], values: all(FIELD).map((e) => (/^(checkbox|radio)$/.test(e.type) ? e.checked : e.value)).join('|'), focus: document.activeElement === picked || document.activeElement === document.body ? '' : name(document.activeElement ?? document.body) })

  window.__look = {
    list: () => clicks().map(name),
    blind: () => ({ frames: all('iframe, frame, object, embed').filter((e) => shown(e) && e.getBoundingClientRect().width > 1).map((e) => e.getAttribute('src') || e.getAttribute('data') || name(e)), canvas: all('canvas').filter((e) => shown(e) && e.getBoundingClientRect().width > 1).map(name) }),
    viewport: () => !!document.querySelector('meta[name=viewport][content*=width]'),
    pick: (at, said) => {
      picked = clicks()[at]
      if (!picked || name(picked) !== said) return { lost: true }
      const no = blocked(picked), r = face(picked)
      const href = picked.closest('a[href]')?.getAttribute('href') ?? ''
      const mid = (a, b, most) => (Math.max(0, a) + Math.min(most, b)) / 2
      const layer = all('dialog[open], [aria-modal=true], [role=dialog], [role=alertdialog]').some((e) => shown(e) && onScreen(e.getBoundingClientRect()) && !inside(e, picked))
      const box = no && !layer ? aside(picked) : null
      return { no, behind: no && layer, aside: box && { at: all('*').indexOf(box), name: name(box) }, drag: picked.matches('[role=slider], [role=separator], [role=scrollbar], [role=spinbutton]'), x: mid(r.left, r.right, innerWidth), y: mid(r.top, r.bottom, innerHeight), skip: /^(mailto|tel|sms):/i.test(href), already: picked.matches('[aria-current]:not([aria-current=false]), [aria-selected=true], [aria-pressed=true], [aria-checked=true], input[type=radio]:checked') || (!!href && href !== '#' && picked.href === location.href) }
    },
    remember: () => { before = seen(); from = `${scrollX},${scrollY}`; return state() },
    state,
    blur: () => { if (document.activeElement === picked) picked.blur() },
    /** 刚打开的弹层里，最后一行和每个按钮点不点得到。 */
    layers: () => {
      const now = seen(), fresh = [...now].filter((e) => !before.has(e)), out = []
      const floats = (e, how) => how.test(getComputedStyle(e).position), still = from === `${scrollX},${scrollY}` // 滚动带出来的不是弹层
      const boxes = fresh.filter((e) => e instanceof HTMLElement && !fresh.includes(up(e)) && !inside(picked, e) && e.offsetWidth >= 60 && e.offsetHeight >= 30
        && ((still && floats(e, /absolute/)) || climb(e, (p) => floats(p, /fixed/) || p.matches('dialog, [popover], [role=dialog], [role=alertdialog], [role=menu], [role=listbox]'))))
      for (const box of boxes) {
        const buttons = clicks().filter((e) => inside(box, e)), rows = lines(box).filter(({ el }) => shown(el))
        if (!rows.length && !buttons.length) continue
        for (const el of buttons) { const why = blocked(el); if (why) out.push(`弹层 ${name(box)} 里的 ${name(el)} 点不到：${why}`) }
        const last = rows.sort((a, b) => b.r.bottom - a.r.bottom)[0]
        if (!last || buttons.some((b) => inside(b, last.el))) continue
        bring(last.el)
        const r = lines(last.el).at(-1)?.r ?? last.el.getBoundingClientRect()
        const who = [0.2, 0.5, 0.8].map((x) => hides(last.el, r.left + r.width * x, r.top + r.height / 2)).filter(Boolean)
        if (who.length > 1) out.push(`弹层 ${name(box)} 的最后一行“${short(last.text)}”看不到：${who[0] === last.el ? '滚不过去，被裁掉了' : `被 ${name(who[0])} 盖住`}`)
      }
      return out
    },

    // ---- 对比 ----
    screens: () => { const s = scroller(); return { high: s.scrollHeight, step: Math.max(100, Math.floor(s.clientHeight * 0.8)), more: all('*').filter((e) => e !== s && e !== document.body && e !== document.documentElement && e.scrollHeight > e.clientHeight + 4 && /auto|scroll/.test(getComputedStyle(e).overflowY) && shown(e)).map(name) } },
    scroll: (y) => { scroller().scrollTo({ top: y, behavior: 'instant' }) },
    /** 现在这一屏的字：颜色、大小、切成一格一格的位置。顺手把字变透明，等着截图。 */
    texts: () => {
      const found = [], skip = { filter: 0, clip: 0, pseudo: 0 }
      /** 描在字外面、露出来不小于 1px 的边：[颜色, 透明度]。人是拿字和这圈边比的。边画在字上面、太细，都不算。 */
      const edge = (el, s) => {
        const svg = el.closest('svg'), order = s.paintOrder.split(' '), first = order.includes('stroke') && !(order.indexOf('fill') >= 0 && order.indexOf('fill') < order.indexOf('stroke'))
        if (!first || (svg && !/^(rgb|color|okl|lab|lch|hsl)/.test(s.stroke))) return null
        const width = svg ? parseFloat(s.strokeWidth) * Math.abs(el.getScreenCTM?.()?.a ?? 1) : parseFloat(s.webkitTextStrokeWidth), [r, g, b, a] = rgba(svg ? s.stroke : s.webkitTextStrokeColor)
        return width / 2 >= 1 ? [[r, g, b], a * (svg ? +s.strokeOpacity : 1) * see(el)] : null
      }
      const add = (el, text, rects, color) => {
        const s = getComputedStyle(el), size = parseFloat(s.fontSize), alpha = rgba(color)
        if (off(el) || !shown(el) || !/[\p{L}\p{N}]/u.test(text)) return
        if (/text/.test(s.webkitBackgroundClip) && alpha[3] < 0.05) { skip.clip++; return }
        if (climb(el, (e) => { const c = getComputedStyle(e); return c.filter !== 'none' || c.mixBlendMode !== 'normal' })) { skip.filter++; return }
        const strong = alpha[3] * see(el)
        if (strong < 0.02) return
        const cells = rects.filter(onScreen).flatMap((r) => { // 一格一个字大小；行高里多出来的不算
          const n = Math.max(1, Math.round(r.width / size)), h = Math.min(size, r.height), y = r.top + (r.height - h) / 2
          return Array.from({ length: n }, (_, k) => [r.left + (r.width / n) * k, y, r.width / n, h])
        })
        found.push({ el, cells, name: name(el), text: short(text), color: alpha.slice(0, 3), alpha: strong, edge: edge(el, s), size, need: size >= 24 || (size >= 18.66 && +s.fontWeight >= 700) ? 3 : 4.5 })
      }
      const rows = new Map()
      for (const { el, r, text } of lines(document.documentElement)) { const it = rows.get(el) ?? { text: '', rects: [] }; if (!it.text.includes(text)) it.text += text; it.rects.push(r); rows.set(el, it) }
      for (const [el, { text, rects }] of rows) { const s = getComputedStyle(el); add(el, text, rects, el.closest('svg') ? s.fill : s.webkitTextFillColor) }
      for (const el of all(FIELD)) { // 输入框里的字没有自己的框，拿里面那一块算
        const s = getComputedStyle(el), r = el.getBoundingClientRect(), value = el.tagName === 'SELECT' ? el.selectedOptions[0]?.text : /^(checkbox|radio|file|range|color|image)$/.test(el.type) ? '' : el.type === 'password' ? '' : el.value
        const text = value || el.placeholder
        if (!text) continue
        const l = r.left + parseFloat(s.paddingLeft) + parseFloat(s.borderLeftWidth), t = r.top + parseFloat(s.paddingTop) + parseFloat(s.borderTopWidth), size = parseFloat(s.fontSize)
        const box = new DOMRect(l, t, Math.max(size, Math.min(r.right - parseFloat(s.paddingRight) - l, [...text].length * size)), el.tagName === 'TEXTAREA' ? size * 1.3 : Math.max(size, r.bottom - parseFloat(s.paddingBottom) - t))
        add(el, text, [box], value ? s.webkitTextFillColor : getComputedStyle(el, '::placeholder').webkitTextFillColor)
      }
      for (const el of all('body *')) if (shown(el) && onScreen(el.getBoundingClientRect())) for (const which of ['::before', '::after']) if (/^".*[\p{L}\p{N}].*"/u.test(getComputedStyle(el, which).content)) skip.pseudo++
      const sheet = new CSSStyleSheet() // 只改字的填色：跟着文字颜色走的边框、图标不变。不写进页面，CSP 也不拦
      sheet.replaceSync('*, *::before, *::after, *::placeholder { -webkit-text-fill-color: transparent !important; -webkit-text-stroke-color: transparent !important; text-decoration-color: transparent !important; caret-color: transparent !important; transition: none !important; pointer-events: auto !important } text, tspan { fill: transparent !important }')
      for (const root of roots()) root.adoptedStyleSheets = [...root.adoptedStyleSheets, sheet]
      window.__look.back = () => { for (const root of roots()) root.adoptedStyleSheets = root.adoptedStyleSheets.filter((s) => s !== sheet) }
      return { skip, found: found.map(({ el, ...it }) => ({ ...it, cells: it.cells.filter(([x, y, w, h]) => hides(el, x + w / 2, y + h / 2) === null) })).filter((it) => it.cells.length) }
    },

    // ---- 宽窄 ----
    wide: () => {
      const doc = document.documentElement, clip = (el) => climb(up(el), (e) => e !== doc && e !== document.body && getComputedStyle(e).overflowX !== 'visible')
      const more = Math.max(doc.scrollWidth, document.body.scrollWidth) - doc.clientWidth
      const shut = [doc, document.body].some((e) => /hidden|clip/.test(getComputedStyle(e).overflowX))
      if (more <= 1) return { more: 0 }
      const out = [...all('body *').filter(shown).map((el) => ({ el, r: el.getBoundingClientRect() })), ...lines(document.body)].map(({ el, r }) => ({ el, over: Math.round(r.right + scrollX - doc.clientWidth) })).filter(({ el, over }) => over > 1 && !clip(el))
      const deep = out.filter((a) => !out.some((b) => b.el !== a.el && inside(a.el, b.el) && b.over >= a.over - 1)).sort((a, b) => b.over - a.over)
      return { more, shut, who: [...new Set(deep.map(({ el, over }) => `${name(el)} 伸出去 ${over}px`))].slice(0, 3) }
    },
    small: (least) => clicks().concat(all(FIELD).filter((e) => shown(e) && !off(e) && !e.matches(CLICK))).flatMap((el) => {
      let r = el.getBoundingClientRect()
      if (r.width < 2 || Math.min(r.width, r.height) >= least - 0.5) return []
      if (getComputedStyle(el).display === 'inline' && [...up(el).childNodes].some((n) => n.nodeType === 3 && flat(n.data).length > 1)) return [] // 夹在一句话里的链接
      bring(el); r = el.getBoundingClientRect()
      // 从中间往四边一格一格试，还点得到它就算；外面包着的 label、能点的一层也算它的
      const outer = climb(up(el), (e) => e.matches(CLICK)) ?? (up(el) && hand(up(el)) && up(el).querySelectorAll(CLICK).length === 1 ? up(el) : el)
      const own = (x, y) => { const hit = top(x, y); return mine(el, hit) || (!!hit && inside(outer, hit)) }
      const x = r.left + r.width / 2, y = r.top + r.height / 2
      if (!own(x, y)) return [] // 被盖住了，归 press 说
      const reach = (dx, dy) => { let n = 0; while (n < least && own(x + dx * (n + 1), y + dy * (n + 1))) n++; return n }
      const w = Math.max(r.width, reach(-1, 0) + reach(1, 0) + 1), h = Math.max(r.height, reach(0, -1) + reach(0, 1) + 1)
      return Math.min(w, h) >= least - 0.5 ? [] : [{ line: `${name(el)} 点得到的地方只有 ${Math.round(w)}×${Math.round(h)}`, key: `${el.tagName}.${el.className} ${Math.round(h)}` }]
    }),
  }
}

/** 等页面停下来：字体好了，动画完了，内容 120 毫秒没再变。一直在动的最多等 limit。 */
const quiet = (page, limit = 1500) => page.evaluate(async (limit) => {
  const until = Date.now() + limit
  let last = Date.now()
  const watcher = new MutationObserver(() => { last = Date.now() })
  watcher.observe(document, { subtree: true, childList: true, attributes: true, characterData: true })
  const moving = () => document.getAnimations().some((a) => a.playState === 'running' && Number.isFinite(Number(a.effect?.getComputedTiming().endTime)))
  await Promise.race([document.fonts.ready, new Promise((r) => setTimeout(r, limit))])
  do await new Promise((r) => setTimeout(r, 30)); while (Date.now() < until && (Date.now() - last < 120 || moving()))
  watcher.disconnect()
}, limit)

/** 在空白页里算像素：每个像素和字比，一格里从低到高排取四分之一处的那个；整段取最差的一格。
 * 为什么是四分之一：最低的那几个常是压缩噪点、边线，人看不出；一个字底下有四分之一都不够，这个字就认不清了。取平均又会让半边亮半边暗的混过去。 */
async function measure({ png, items }) {
  const image = new Image(); image.src = 'data:image/png;base64,' + png; await image.decode()
  const pen = new OffscreenCanvas(image.width, image.height).getContext('2d', { willReadFrequently: true }); pen.drawImage(image, 0, 0)
  const line = Float64Array.from({ length: 256 }, (_, v) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4))
  const light = (r, g, b) => 0.2126 * line[Math.round(r)] + 0.7152 * line[Math.round(g)] + 0.0722 * line[Math.round(b)]
  const hex = (c) => '#' + c.map((v) => Math.round(v).toString(16).padStart(2, '0')).join('')
  return items.map(({ cells, color, alpha, edge }) => {
    let worst = null
    for (const [x, y, w, h] of cells) {
      const l = Math.max(0, Math.round(x)), t = Math.max(0, Math.round(y)), W = Math.min(image.width - l, Math.max(1, Math.round(w))), H = Math.min(image.height - t, Math.max(1, Math.round(h)))
      if (W < 1 || H < 1) continue
      const d = pen.getImageData(l, t, W, H).data, row = []
      for (let i = 0; i < d.length; i += 4) {
        if (edge) for (let k = 0; k < 3; k++) d[i + k] = edge[0][k] * edge[1] + d[i + k] * (1 - edge[1]) // 有描边：字底下当作铺了一层描边的颜色
        const back = [d[i], d[i + 1], d[i + 2]], a = light(...color.map((v, k) => v * alpha + back[k] * (1 - alpha))), b = light(...back)
        row.push([(Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05), i])
      }
      row.sort((a, b) => a[0] - b[0])
      const [ratio, i] = row[Math.floor(row.length / 4)]
      if (!worst || ratio < worst.ratio) worst = { ratio, back: hex([d[i], d[i + 1], d[i + 2]]), fore: hex(color.map((v, k) => v * alpha + d[i + k] * (1 - alpha))) }
    }
    return worst
  })
}

/** 两张图一不一样。同一页截两次，边上会差一两级，不算。 */
async function differ([a, b]) {
  const [one, two] = await Promise.all([a, b].map(async (png) => {
    const image = new Image(); image.src = 'data:image/png;base64,' + png; await image.decode()
    const pen = new OffscreenCanvas(image.width, image.height).getContext('2d'); pen.drawImage(image, 0, 0)
    return pen.getImageData(0, 0, image.width, image.height).data
  }))
  if (one.length !== two.length) return true
  let n = 0
  for (let i = 0; i < one.length; i++) if (Math.abs(one[i] - two[i]) > 6 && ++n > 3) return true
  return false
}

async function main(argv) {
  const [verb, target, ...rest] = argv
  if (!DOES[verb]) throw new Misuse(`第一个词写要做什么：${Object.keys(DOES).join('、')}。用法在 ${__filename} 开头`)
  if (!target || target.startsWith('--')) throw new Misuse('第二个写页面：文件或网址，后面可以带 #状态')
  const opt = {}
  for (let i = 0; i < rest.length; i++) {
    const [, key, given] = /^--(\w+)(?:=(.*))?$/.exec(rest[i]) ?? []
    if (![...DOES[verb], 'out', 'wait'].includes(key)) throw new Misuse(`${verb} 不认识 ${rest[i]}，能写的有：${[...DOES[verb], 'out', 'wait'].map((k) => '--' + k).join(' ')}`)
    opt[key] = SWITCH.includes(key) ? true : given ?? rest[++i]
    if (opt[key] === undefined || (NUMBER.includes(key) && !/^\d+$/.test(opt[key]))) throw new Misuse(`--${key} 后面要写${NUMBER.includes(key) ? '数字' : '内容'}`)
  }
  const sizes = (opt.width ? opt.width.split(',').map((w) => `${w}x${+w <= 600 ? 844 : 900}`) : (opt.size ?? { fit: '390x844,768x1024,1440x900', weigh: '1440x900', shot: '1440x900' }[verb] ?? '1440x900,390x844').split(',')).map((one) => {
    const [, w, h] = /^(\d{2,4})x(\d{2,5})$/.exec(one.trim()) ?? []
    if (!w) throw new Misuse(opt.width ? `--width 写成 390,1440，不是 ${opt.width}` : `--size 写成 1440x900,390x844，不是 ${opt.size}`)
    return { width: +w, height: +h }
  })

  let url = target, folder = null
  if (!/^https?:\/\//.test(target)) {
    const plain = target.startsWith('file:') ? decodeURIComponent(new URL(target).pathname) + new URL(target).search + decodeURIComponent(new URL(target).hash) : target
    const [, file, tail] = fs.existsSync(plain) ? [0, plain, ''] : /^([^?#]*)(.*)$/s.exec(plain)
    if (!fs.existsSync(file) || !fs.statSync(file).isFile()) throw new Misuse(`没有这个文件：${path.resolve(file)}`)
    folder = path.dirname(fs.realpathSync(file))
    url = pathToFileURL(path.resolve(file)).href + tail
  }
  let out = null
  const place = () => { // 要写文件时才建
    if (!out) { out = opt.out ? path.resolve(opt.out) : fs.mkdtempSync(path.join(os.tmpdir(), 'look-')); if (!/\.png$/i.test(out)) fs.mkdirSync(out, { recursive: true }); else fs.mkdirSync(path.dirname(out), { recursive: true }) }
    return out
  }
  if (opt.out && folder) {
    let real = path.resolve(opt.out), tail = ''
    while (!fs.existsSync(real)) { tail = path.join(path.basename(real), tail); real = path.dirname(real) }
    const inner = path.relative(folder, path.join(fs.realpathSync(real), tail))
    if (!inner.startsWith('..') && !path.isAbsolute(inner)) throw new Misuse(`--out 在页面所在的文件夹里：${folder}。换一个地方`)
  }
  if (/\.png$/i.test(opt.out ?? '') && sizes.length > 1) throw new Misuse('几种大小就把 --out 写成文件夹')

  let chromium
  for (const kit of ['playwright', '@playwright/test', 'playwright-core']) try { chromium ??= require(kit).chromium } catch (error) { if (error.code !== 'MODULE_NOT_FOUND') throw error }
  if (!chromium) throw new Misuse('找不到 playwright：在前面写 NODE_PATH=<装了 playwright 的目录>/node_modules')
  const browser = await chromium.launch().catch((error) => { throw new Misuse(`浏览器开不起来：${error.message.split('\n')[0]}。没装就在那个目录里 npx playwright install chromium；装在别处就设 PLAYWRIGHT_BROWSERS_PATH`) })

  const faults = new Map(), unseen = new Map(), say = (line) => console.log(line)
  const put = (map) => (line, width) => map.set(line, new Set([...(map.get(line) ?? []), ...(width ? [width] : [])]))
  const fault = put(faults), skip = put(unseen)
  /** 长得一样、毛病也一样的合成一行。 */
  const alike = (list, key) => { const rows = new Map(); for (const it of list) rows.set(key(it), [...(rows.get(key(it)) ?? []), it]); return [...rows.values()].map((same) => ({ ...same[0], more: same.length > 1 ? `（同样的还有 ${same.length - 1} 个）` : '' })) }
  const here = /^https?:/.test(url) ? new URL(url).host : null
  const local = (u) => !/^(https?|wss?):$/.test(u.protocol) || u.host === here || /^(localhost|127\.\d+\.\d+\.\d+|\[::1\])$/.test(u.hostname)

  /** 每次都是新的一份：缓存、存在浏览器里的东西都不带过来。 */
  async function open(size, { motion = false, before = async () => {} } = {}) {
    const phone = size.width <= 600
    const context = await browser.newContext({ viewport: opt.half ? { width: Math.round(size.width / 2), height: Math.round(size.height / 2) } : size, deviceScaleFactor: phone || opt.half ? 2 : 1, hasTouch: phone, reducedMotion: motion ? 'no-preference' : 'reduce', locale: 'zh-CN', serviceWorkers: 'block' })
    await context.addInitScript(inPage)
    await context.route((u) => !local(u), (route) => { skip(`不联网，没去拿 ${route.request().url().slice(0, 120)}`); return route.abort() })
    const page = await context.newPage(), errors = []
    page.on('pageerror', (error) => errors.push(String(error.message ?? error).split('\n')[0]))
    await before(page, context)
    const reply = await page.goto(url, { waitUntil: 'load', timeout: 20000 }).catch((error) => { throw new Misuse(`打不开 ${target}：${error.message.split('\n')[0]}`) })
    if (reply && reply.status() >= 400) throw new Misuse(`打不开 ${target}：${reply.status()}`)
    await quiet(page)
    if (opt.wait) await page.waitForTimeout(+opt.wait)
    return { page, context, errors, phone }
  }
  async function blind(page, what) {
    const { frames, canvas } = await page.evaluate(() => __look.blind())
    for (const one of frames) skip(`框 ${one} 里的内容，单独打开它再查一遍`)
    for (const one of canvas) skip(`画布 ${one} 里的${what}`)
  }

  const does = {
    async shot() {
      for (const size of sizes) {
        const { page, context, errors } = await open(size, { motion: !opt.still, before: async (page, context) => { if (opt.slow) await (await context.newCDPSession(page)).send('Emulation.setCPUThrottlingRate', { rate: 6 }) } })
        if (opt.slow) {
          const t = await page.evaluate(async () => { // 放慢以后这几个数来得晚，等它，最多 3 秒
            const got = {}
            for (const type of ['paint', 'largest-contentful-paint']) new PerformanceObserver((list) => { for (const one of list.getEntries()) got[one.name || type] = one.startTime }).observe({ type, buffered: true })
            for (let n = 0; n < 30; n++) { await new Promise((r) => setTimeout(r, 100)); if (n > 2 && got['first-contentful-paint'] && got['largest-contentful-paint']) break }
            return { first: got['first-contentful-paint'], big: got['largest-contentful-paint'], load: performance.getEntriesByType('navigation')[0].loadEventEnd }
          })
          const s = (ms) => (ms === undefined ? '没量到' : `${(ms / 1000).toFixed(1)} 秒`)
          say(`${size.width}x${size.height} 放慢六倍：看见第一样东西 ${s(t.first)}，最大的一块 ${s(t.big)}，全部下完 ${s(t.load)}`)
        }
        const { high, step } = await page.evaluate(() => __look.screens())
        if (opt.full || opt.y) { // 滚到才出来的内容，先让它出来
          for (let y = 0; y < Math.min(opt.full ? high : +opt.y, 30000); y += step) { await page.evaluate((y) => __look.scroll(y), y); await page.waitForTimeout(80) }
          await page.evaluate((y) => __look.scroll(y), +(opt.y ?? 0)); await quiet(page)
        }
        let png = await page.screenshot({ fullPage: !!opt.full, animations: opt.still ? 'disabled' : 'allow' })
        if (opt.grey) {
          const bench = await browser.newPage()
          png = Buffer.from(await bench.evaluate(async ({ png, blur }) => {
            const image = new Image(); image.src = 'data:image/png;base64,' + png; await image.decode()
            const canvas = document.createElement('canvas'); canvas.width = image.width; canvas.height = image.height
            const pen = canvas.getContext('2d'); pen.filter = `grayscale(1) blur(${blur}px)`; pen.drawImage(image, 0, 0)
            return canvas.toDataURL('image/png').split(',')[1]
          }, { png: png.toString('base64'), blur: size.width <= 600 || opt.half ? 4 : 2 }), 'base64')
          await bench.close()
        }
        const label = [path.basename(decodeURIComponent(new URL(url).pathname), '.html') || 'page', decodeURIComponent(new URL(url).hash.slice(1)), `${size.width}x${size.height}`, ...SWITCH.filter((k) => opt[k]), opt.y && `y${opt.y}`].filter(Boolean).join('-').replace(/[^\p{L}\p{N}.-]+/gu, '_')
        const file = /\.png$/i.test(place()) ? out : path.join(out, label + '.png')
        fs.writeFileSync(file, png)
        say(`${file}  页面高 ${high}`)
        for (const error of new Set(errors)) say(`顺便说：页面脚本出错 ${error}`)
        await context.close()
      }
    },

    async press() {
      const bench = await browser.newPage(), snap = async (page) => (await page.screenshot()).toString('base64')
      const groups = new Map(), gather = (key, one) => groups.set(key, [...(groups.get(key) ?? []), one]) // 同一类没查的，几种宽度合成一行
      const unlike = async (a, b) => a !== b && await bench.evaluate(differ, [a, b])
      for (const size of sizes) {
        const first = await open(size), names = await first.page.evaluate(() => __look.list()), jobs = names.slice(0, 150).map((said, at) => ({ said, at }))
        if (names.length > jobs.length) skip(`能点的有 ${names.length} 个，只点了前 ${jobs.length} 个`, size.width)
        for (const error of new Set(first.errors)) fault(`一打开就有脚本错误：${error}`, size.width)
        await blind(first.page, '东西，点没点到')
        // 不点它，看它自己会不会变：会变的那一样就不能拿来比
        const look = async (page) => { const s = await page.evaluate(() => __look.state()); return { text: s.text, shot: await snap(page) } }
        const a = await look(first.page); await first.page.waitForTimeout(700); const b = await look(first.page)
        const still = { text: a.text === b.text, shot: !await unlike(a.shot, b.shot) }
        if (!still.shot) skip('页面自己一直在动，截图没法比，只比了网址、焦点、文字和填的内容', size.width)
        await first.context.close()
        const one = async ({ said, at }) => {
          let moved = false, gone = null
          const { page, context, errors, phone } = await open(size)
          const did = () => { moved = true }
          page.on('dialog', (d) => { did(); d.dismiss().catch(() => {}) })
          for (const event of ['popup', 'download', 'filechooser']) page.on(event, did)
          page.on('request', (r) => { if (r.isNavigationRequest() && r.frame() === page.mainFrame()) did() })
          page.on('requestfailed', (r) => { if (r.isNavigationRequest() && r.url().startsWith('file:') && !/ABORTED/.test(r.failure()?.errorText)) gone = r.url() })
          errors.length = 0
          const it = await page.evaluate(([at, said]) => __look.pick(at, said), [at, said])
          if (it.lost) skip(`${said} 再打开一次就不在原处了`, size.width)
          else if (it.skip) skip(`${said} 要打开别的程序，没点`, size.width)
          else if (it.behind) skip(`${said} 被一打开就在的弹层挡着，没点`, size.width)
          else if (it.aside) gather(`${it.aside.at}`, { said, at, width: size.width, tell: (who) => `${it.aside.name} 里的 ${who} 被裁在外面，要靠别的按钮挪过来，挪过来再看一眼` })
          else if (it.no) fault(`${said} 点不到：${it.no}`, size.width)
          else {
            const cold = await page.evaluate(() => __look.state())
            await page.mouse.move(it.x, it.y) // 先悬停，不然悬停的样子会当成反应；手指点过也会留着悬停的样子
            await quiet(page, 600)
            const warm = still.text && JSON.stringify(await page.evaluate(() => __look.state())) !== JSON.stringify(cold) // 悬停就打开的菜单，也算有反应
            const was = await page.evaluate(() => __look.remember()), shot = async () => (still.shot ? snap(page) : '')
            const old = await shot()
            await (phone ? page.touchscreen.tap(it.x, it.y) : page.mouse.click(it.x, it.y))
            const changed = async () => {
              await quiet(page, 1000)
              if (moved) return true
              const now = await page.evaluate(() => __look.state())
              if (!still.text) now.text = was.text
              if (JSON.stringify(now) !== JSON.stringify(was)) return true
              if (!await unlike(await shot(), old)) return false
              await page.evaluate(() => __look.blur()); await quiet(page, 400) // 只是自己身上的焦点圈，不算反应
              return unlike(await shot(), old)
            }
            let yes = await changed().catch((error) => { if (moved || /context was destroyed|navigation/i.test(error.message)) return true; throw error })
            for (let n = 0; !yes && !moved && n < 3; n++) { await page.waitForTimeout(400); yes = await changed().catch(() => true) }
            if (gone) fault(`${said} 点了去的页面打不开：${decodeURIComponent(gone.split('/').pop())}`, size.width)
            else if (!yes && !warm && !errors.length && !it.already && it.drag) gather('拖', { said, at, width: size.width, tell: (who) => `${who} 要拖或者按左右键，自己试一下` })
            else if (!yes && !warm && !errors.length && !it.already) fault(`${said} 点了什么都没变`, size.width)
            else if (yes && !moved) for (const line of await page.evaluate(() => __look.layers()).catch(() => [])) fault(`点 ${said} 打开的${line}`, size.width)
            for (const error of new Set(errors)) fault(`${said} 点出脚本错误：${error}`, size.width)
          }
          await context.close()
        }
        await Promise.all(Array.from({ length: 4 }, async () => { for (let job; (job = jobs.shift());) await one(job) }))
        say(`${size.width} 宽：点了 ${Math.min(names.length, 150)} 个`)
      }
      for (const group of groups.values()) {
        const who = [...new Set(group.sort((a, b) => a.at - b.at).map((it) => it.said))], line = group[0].tell(who.slice(0, 3).join('、') + (who.length > 3 ? ` 等 ${who.length} 个` : ''))
        for (const { width } of sizes) if (group.some((it) => it.width === width)) skip(line, width)
      }
    },

    async contrast() {
      const bench = await browser.newPage(), rows = new Map()
      for (const size of sizes) {
        const { page, context } = await open(size), { high, step, more } = await page.evaluate(() => __look.screens())
        await blind(page, '字')
        if (more.length) skip(`${[...new Set(more)].slice(0, 3).join('、')}${more.length > 3 ? ' 等' : ''} 里面自己会滚，滚出去的字`, size.width)
        const last = Math.min(high, step * 40), hidden = { filter: 0, clip: 0, pseudo: 0 }
        if (last < high) skip(`页面太长，${last} 往下的`, size.width)
        for (let y = 0; y < last; y += step) {
          await page.evaluate((y) => __look.scroll(y), y); await quiet(page, 600)
          const { found, skip: missed } = await page.evaluate(() => __look.texts())
          for (const key in missed) hidden[key] = Math.max(hidden[key], missed[key])
          const png = (await page.screenshot({ scale: 'css' })).toString('base64')
          await page.evaluate(() => __look.back())
          const worst = await bench.evaluate(measure, { png, items: found.map(({ cells, color, alpha, edge }) => ({ cells, color, alpha, edge })) })
          found.forEach((it, i) => {
            if (!worst[i]) return
            const key = `${it.name}|${it.text}|${it.size}`, old = rows.get(key)
            rows.set(key, { ...it, ...(old && old.ratio <= worst[i].ratio ? old : { ...worst[i], at: `${size.width} 宽、滚到 ${y}` }) })
          })
        }
        if (hidden.filter) skip(`${hidden.filter} 段字带滤镜或混合，算不准`, size.width)
        if (hidden.clip) skip(`${hidden.clip} 段字用图或渐变填色`, size.width)
        if (hidden.pseudo) skip(`${hidden.pseudo} 处字写在 ::before、::after 里，找不到位置`, size.width)
        await context.close()
      }
      const tell = (it) => `${(Math.floor(it.ratio * 100) / 100).toFixed(2)}:1，要 ${it.need}:1  ${it.name}${it.name.replace(/\s/g, '').includes(it.text.replace(/[\s…]/g, '')) ? '' : `“${it.text}”`}  字 ${it.fore} 底 ${it.back}（${it.at}）`
      const order = [...rows.values()].sort((a, b) => a.ratio / a.need - b.ratio / b.need), good = order.filter((it) => it.ratio >= it.need)
      for (const it of alike(order.filter((it) => it.ratio < it.need), (it) => [it.name.split('“')[0], it.fore, it.back].join())) fault(`对比不够 ${tell(it)}${it.more}`)
      say(`查了 ${rows.size} 段字${good.length ? '；够的里面最低的五处：' : ''}`)
      for (const it of alike(good, (it) => [it.name.split('“')[0], it.fore, it.back].join()).slice(0, 5)) say(`  ${tell(it)}${it.more}`)
    },

    async fit() {
      for (const size of sizes) {
        const { page, context, phone } = await open(size), least = phone ? 44 : 32
        const wide = await page.evaluate(() => __look.wide())
        if (wide.more && wide.shut) say(`看一眼：${size.width} 宽锁住了左右滚，伸出去的会被裁掉：${wide.who.join('；') || '没找到是谁'}`)
        else if (wide.more) fault(`页面能左右滚，多出 ${wide.more}px：${wide.who.join('；') || '没找到是谁'}`, size.width)
        if (phone && !await page.evaluate(() => __look.viewport())) fault('没写 <meta name="viewport" content="width=device-width">，真手机上会整页缩小', size.width)
        for (const { line, more } of alike(await page.evaluate((n) => __look.small(n), least), (it) => it.key)) fault(`${line}，要 ${least}${more}`, size.width)
        await blind(page, '东西')
        await context.close()
      }
    },

    async weigh() {
      for (const size of sizes) {
        const got = new Map(), KIND = { Document: '代码', Stylesheet: '代码', Script: '代码', Image: '图', Font: '字体' }
        const { page, context } = await open(size, { before: async (page, context) => {
          const wire = await context.newCDPSession(page); await wire.send('Network.enable')
          wire.on('Network.requestWillBeSent', ({ requestId, request, type }) => got.set(requestId, { url: request.url, kind: KIND[type] ?? '别的', bytes: 0, ok: null }))
          wire.on('Network.loadingFinished', ({ requestId, encodedDataLength }) => { const it = got.get(requestId); if (it) Object.assign(it, { bytes: encodedDataLength, ok: true }) })
          wire.on('Network.loadingFailed', ({ requestId, errorText, canceled }) => { const it = got.get(requestId); if (it && !canceled && !/BLOCKED|ERR_FAILED/.test(errorText)) it.ok = false })
          wire.on('Network.responseReceived', ({ requestId, response }) => { const it = got.get(requestId); if (it && response.status >= 400) it.bad = response.status })
        } })
        const sum = { 代码: 0, 图: 0, 字体: 0, 别的: 0 }, kb = (n) => `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} KB`, big = [], seen = new Set()
        for (const it of got.values()) {
          if (/^(blob|about):/.test(it.url) || seen.has(it.url)) continue
          if (!local(new URL(it.url))) continue // 没去拿的，open 里已经说了
          seen.add(it.url)
          const label = it.url.startsWith('data:') ? `写在代码里的${it.kind}` : decodeURIComponent(new URL(it.url).pathname.split('/').pop() || '/')
          const file = it.url.startsWith('file:') ? fileURLToPath(it.url.split(/[?#]/)[0]) : null
          if (it.ok === false || it.bad || (file && !fs.existsSync(file))) { fault(`没下载到 ${label}${it.bad ? `：${it.bad}` : ''}`, size.width); continue }
          if (it.url.startsWith('data:')) { it.bytes = it.url.length; if (it.kind !== '代码') sum.代码 -= it.bytes } // 已经算在代码里了，挪出来
          else if (file) it.bytes = fs.statSync(file).size
          sum[it.kind] += it.bytes; big.push([it.bytes, `${label} ${kb(it.bytes)}`])
        }
        sum.代码 = Math.max(0, sum.代码)
        const total = Object.values(sum).reduce((a, b) => a + b, 0)
        const { frames } = await page.evaluate(() => __look.blind())
        for (const one of frames) skip(`框 ${one} 里下载的可能没算进来`, size.width)
        say(`${size.width}x${size.height} 首屏一共 ${kb(total)}：${Object.entries(sum).filter(([k, n]) => k !== '别的' || n).map(([k, n]) => `${k} ${kb(n)}`).join('，')}${folder ? '（按文件大小算，没压缩）' : ''}`)
        if (big.length) say(`  最大的：${big.sort((a, b) => b[0] - a[0]).slice(0, 5).map(([, t]) => t).join('，')}`)
        if (opt.max && total > opt.max * 1024) fault(`首屏 ${kb(total)}，超过 ${opt.max} KB`, size.width)
        await context.close()
      }
    },
  }
  try { await does[verb]() } finally { await browser.close() }
  const wide = (set) => (set.size ? `（${[...set].join('、')} 宽）` : '')
  for (const [line, set] of faults) say(`毛病：${line}${wide(set)}`)
  for (const [line, set] of unseen) say(`没查：${line}${wide(set)}`)
  say(`结论：${verb === 'shot' ? '截好了' : faults.size ? `查出 ${faults.size} 处毛病` : '没有毛病'}${unseen.size ? `；有 ${unseen.size} 样没查，要自己看` : ''}`)
  return faults.size ? 1 : 0
}

main(process.argv.slice(2)).then((code) => { process.exitCode = code }, (error) => {
  console.log(error instanceof Misuse ? `用错了或打不开：${error.message}` : `没查成：${error.stack}`)
  process.exitCode = 2
})
