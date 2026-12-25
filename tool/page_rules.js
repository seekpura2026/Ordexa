/* 页面规则：在浏览器里跑，看现在这个宽度下的页面，返回 {stop: [...], note: [...]}。
 * 每条是 {rule, width, element, text, why, count}：哪条规则、多宽、哪个元素、看到的字、为什么、同样的有几处。
 * config：{width, zoomed: 放大过没有, ends: [最窄, 最宽], words: [{no, use}], formats: {date: [...], money: [...]}}，都可以不给。
 * 不依赖框架和库，也不改页面。宁可漏，不可错拦：拿不准的放进 note。
 * 控制台、请求、换宽度后丢了的内容不在这里，由起步模板的 tests/support/page.ts 查。 */
function pageRules(config) {
  const { words = [], formats = {} } = config ?? {}
  const width = config?.width ?? window.innerWidth
  const phone = width <= 480 && !config?.zoomed // 放大过的窗口窄，可它不是手机
  const root = document.documentElement
  const FAR = 1e7
  const found = new Map()

  // ---- 报出来 ----
  const attr = (el, name) => el.getAttribute?.(name) ?? ''
  const short = (text, max = 40) => { const t = text.replace(/\s+/g, ' ').trim(); return [...t].length > max ? [...t].slice(0, max).join('') + '…' : t }
  /** 像乱码的一截：字母数字来回混着，或者一长串十六进制。room-2、step3、q4 这种人起的不算。 */
  const jumble = (t) => {
    const parts = t.match(/\d+|[A-Za-z]+/g) ?? [], mixed = parts.length > 1
    if (/^r\d+c\d+$/i.test(t)) return false // 第几行第几列
    return (parts.length >= 4 && t.length >= 5) || (mixed && /^[0-9a-f]{8,}$/i.test(t)) || (mixed && t.length >= 8 && parts.some((p) => /^[^\daeiouy]{4,}$/i.test(p))) || /^\d{13,}$/.test(t)
  }
  /** 框架和界面库随手起的名字，每次打开都变，不能拿来认元素。 */
  const random = (t) => !/^[A-Za-z][\w-]*$/.test(t) || /^mantine-|^(radix|headlessui|react-aria|react-select|floating-ui|base-ui|mui|chakra|rc|el-id|downshift|cdk|mat)[-_].*\d|^ember\d|_r_\w+_/.test(t) || t.split(/[-_]+/).some(jumble)
  const isField = (el) => /^(SELECT|TEXTAREA)$/.test(el.tagName) || (el.tagName === 'INPUT' && !/^(hidden|button|submit|reset|image)$/.test(el.type)) || /^(checkbox|radio|switch|combobox|textbox|searchbox|spinbutton)$/.test(attr(el, 'role'))
  /** 输入框、勾选框旁边写的名字。label 里面套着的下拉、按钮的字不算。 */
  const labels = new Map()
  const labelOf = (el) => {
    if (labels.has(el)) return labels.get(el)
    const read = (node) => node.nodeType === 3 ? node.data : node.nodeType !== 1 || node === el || /^(SELECT|TEXTAREA|BUTTON|STYLE|SCRIPT)$/.test(node.tagName) ? '' : [...node.childNodes].map(read).join('')
    const tidy = (t) => t.replace(/\s+/g, ' ').replace(/^[\s*＊]+|[\s*＊:：]+$/g, '')
    const said = tidy([...(el.labels ?? [])].map(read).join(' ')) || tidy(attr(el, 'aria-labelledby').split(/\s+/).map((id) => (id && el.getRootNode().getElementById?.(id)?.textContent) || '').join(' ')) || tidy(attr(el, 'aria-label'))
    labels.set(el, said)
    return said
  }
  const cls = (el) => (typeof el.className === 'string' ? el.className : '').split(/\s+/).filter((c) => /^[A-Za-z][\w-]{1,30}$/.test(c) && !c.split(/[-_]+/).some(jumble)).slice(0, 2).map((c) => '.' + c).join('')
  /** 自己有名字就用名字。输入框先写它的 label，人才认得出是哪一个。 */
  const own = (el) => {
    const tag = el.tagName.toLowerCase(), id = el.id && !random(el.id) ? `#${el.id}` : ''
    const label = isField(el) ? labelOf(el) : ''
    if (label) return { name: `${tag}[label=${short(label, 20)}]${id}`, sure: true }
    if (id) return { name: tag + id, sure: true }
    const test = attr(el, 'data-testid'), name = attr(el, 'name')
    if (test) return { name: `${tag}[data-testid=${test}]`, sure: true }
    if (name && !name.split(/[-_]+/).some(jumble)) return { name: `${tag}[name=${name}]`, sure: true }
    const said = attr(el, 'aria-label'), hint = isField(el) && attr(el, 'placeholder')
    const nth = /^T[DH]$/.test(tag.toUpperCase()) && el.parentElement ? `:nth-child(${[...el.parentElement.children].indexOf(el) + 1})` : ''
    return { name: tag + cls(el) + nth + (said ? `[aria-label=${short(said, 20)}]` : hint ? `[placeholder=${short(hint, 20)}]` : ''), sure: false }
  }
  const named = (el) => {
    const me = own(el)
    if (me.sure || el === document.body) return me.name
    let up = parentOf(el), near = ''
    for (; up && up !== document.body; up = parentOf(up)) {
      const it = own(up)
      if (it.sure || attr(up, 'aria-label') || /^(DIALOG|TABLE|FORM|NAV|HEADER|MAIN|ASIDE|FOOTER)$/.test(up.tagName)) { near = it.name + ' '; break }
    }
    return near + me.name
  }
  const parentOf = (el) => el.parentElement ?? el.getRootNode().host ?? null
  /** 在表格的哪一列；不在表格里就是 null。 */
  const column = (el) => {
    const cell = climb(el, (e) => /^T[DH]$/.test(e.tagName) || /^(cell|gridcell|columnheader|rowheader)$/.test(attr(e, 'role')), 8)
    if (!cell?.parentElement) return null
    const grid = climb(cell, (e) => e.tagName === 'TABLE' || /^(table|grid|treegrid)$/.test(attr(e, 'role')))
    return { cell, grid, at: [...cell.parentElement.children].indexOf(cell) }
  }
  function report(level, rule, el, text, why) {
    const element = named(el)
    // 两百行里同一列的同一个毛病只说一次：名字和说明里的数字、编号不算不同，“选择 张三”“选择 李四”也不算
    const col = element.includes('label=') && column(el)
    const place = col ? `${named(col.grid ?? col.cell)} ${el.tagName} 第${'一'.repeat(col.at + 1)}列 ${'一'.repeat([...parentOf(el).children].indexOf(el))}` : element.replace(/(?<!nth-child\(\d*)\d+/g, '0')
    const key = [level, rule, place, rule === 'words' ? why : why.replace(/“[^”]*”|[\x21-\x7e]+/g, '0')].join('|')
    const seen = found.get(key)
    if (seen) seen.count += 1
    else found.set(key, { level, rule, width, element, text: short(text.trim() || (isField(el) ? labelOf(el) : '')), why, count: 1 })
    return found.get(key)
  }
  const stop = (...rest) => report('stop', ...rest)
  const note = (...rest) => report('note', ...rest)

  // ---- 先把整页走一遍，样式和位置只读一次 ----
  const alpha = (color) => { const m = /(?:rgba?\([^)]*?[,/]\s*|\/\s*)([\d.]+%?)\)$/.exec(color); return color === 'transparent' ? 0 : m && (color.includes('/') || color.startsWith('rgba')) ? parseFloat(m[1]) / (m[1].endsWith('%') ? 100 : 1) : 1 }
  const cross = (a, b) => ({ l: Math.max(a.l, b.l), t: Math.max(a.t, b.t), r: Math.min(a.r, b.r), b: Math.min(a.b, b.b) })
  const box = (r) => ({ l: r.left, t: r.top, r: r.right, b: r.bottom })
  const big = (r, min = 1.5) => r.r - r.l > min && r.b - r.t > min
  const WHOLE = { l: -FAR, t: -FAR, r: FAR, b: FAR }
  const info = new Map() // 元素 → 读到的东西
  const items = [] // 看得见的字，一段一条
  const away = [] // 在能滚的框里、现在滚在外面的字：只查写得对不对，跟滚没滚到没关系
  const SKIP = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'HEAD', 'IFRAME', 'OBJECT', 'CANVAS', 'VIDEO', 'NEXTJS-PORTAL', 'OPTION', 'DATALIST'])
  const rootHidden = [root, document.body].some((el) => /hidden|clip/.test(getComputedStyle(el).overflowX))

  /** 挪到页面外面藏起来的，不算看得见；fixed 的不跟着滚，出了窗口就看不到。 */
  const onPage = (r, fixed) => fixed ? r.r > 0 && r.b > 0 && r.l < innerWidth && r.t < innerHeight
    : r.r + scrollX > 0 && r.b + scrollY > 0 && !(rootHidden && r.l >= root.clientWidth)

  /** 滚一滚里面那个框就看得到：没被 overflow: hidden 切掉，也不是挪到框的左边、上面藏起来的。 */
  const reach = (r, area) => !!area.start && big(cross(r, area.cut)) && r.r > area.start.l && r.b > area.start.t

  /** 上面传下来的：clip 是现在露出来的范围；cut 只算 overflow: hidden，能滚的不算切掉；start 是外面那个能滚的框里，内容从哪里开始。
   *  绝对定位只听最近那个定位祖先的，fixed 谁的都不听。 */
  function visit(el, up) {
    if (SKIP.has(el.tagName)) return
    const style = getComputedStyle(el)
    if (style.display === 'none') return
    const contents = style.display === 'contents'
    if (!contents && el.checkVisibility && !el.checkVisibility()) return // 收起来的 <details> 之类
    const rect = box(el.getBoundingClientRect())
    const placed = style.position !== 'static', fixed = style.position === 'fixed'
    const from = fixed ? up.fixedArea : style.position === 'absolute' ? up.placedArea : up.area
    const me = {
      el, style, rect, parent: up.me, depth: up.me ? up.me.depth + 1 : 0, order: info.size,
      opacity: up.opacity * parseFloat(style.opacity),
      mute: up.mute || attr(el, 'aria-hidden') === 'true' || el.inert === true, // 不给人读的，或者被弹窗盖住、点不到的
      code: up.code || /^(CODE|PRE|KBD|SAMP)$/.test(el.tagName),
      svg: up.svg || el.tagName.toLowerCase() === 'svg',
      turned: up.turned || /^matrix\((?!1, 0, 0, 1|[\d.]+, 0, 0, [\d.]+)/.test(style.transform) || style.rotate !== 'none',
      fixed: fixed || up.fixed, clip: from.clip, cut: from.cut,
    }
    const gone = /inset\((50|100)%/.test(style.clipPath) || /rect\(0(px)?,? 0(px)?,? 0(px)?,? 0(px)?\)|rect\(1px,? 1px,? 1px,? 1px\)/.test(style.clip)
    if (gone || me.opacity < 0.05) me.mute = true
    info.set(el, me)
    me.shown = !contents && style.visibility === 'visible' && !me.mute && big(rect) && big(cross(rect, me.clip), 0.5) && onPage(rect, me.fixed)

    let area = from
    if (!contents && style.display !== 'inline' && el !== document.body && el !== root && (style.overflowX !== 'visible' || style.overflowY !== 'visible')) {
      const inner = { l: rect.l + el.clientLeft, t: rect.t + el.clientTop, r: rect.r - el.clientLeft, b: rect.b - el.clientTop }
      const cut = { ...area.cut }
      const hides = (v) => v === 'hidden' || v === 'clip'
      if (style.overflowX === 'visible') { inner.l = -FAR; inner.r = FAR } else if (!hides(style.overflowX)) Object.assign(cut, { l: -FAR, r: FAR, byX: null })
      else if (inner.r <= cut.r) Object.assign(cut, { l: Math.max(cut.l, inner.l), r: inner.r, byX: el })
      if (style.overflowY === 'visible') { inner.t = -FAR; inner.b = FAR } else if (!hides(style.overflowY)) Object.assign(cut, { t: -FAR, b: FAR, byY: null })
      else if (inner.b <= cut.b) Object.assign(cut, { t: Math.max(cut.t, inner.t), b: inner.b, byY: el })
      let { start } = area
      if (/auto|scroll/.test(style.overflowX + style.overflowY)) { // 收成一条缝的、自己就看不到的框，滚也没用；从右往左排的，往左滚
        const rolls = big(inner, 8) && (me.shown || (!me.mute && reach(rect, area)))
        start = rolls ? { l: style.direction === 'rtl' ? -FAR : inner.l - el.scrollLeft, t: inner.t - el.scrollTop } : null
      }
      area = { clip: cross(area.clip, inner), cut, start }
    }
    const holds = style.transform !== 'none' || style.filter !== 'none' || /paint|layout|strict|content/.test(style.contain)
    const down = {
      me, area, opacity: me.opacity, mute: me.mute, code: me.code, svg: me.svg, turned: me.turned, fixed: me.fixed,
      placedArea: placed || holds ? area : up.placedArea, fixedArea: holds ? area : up.fixedArea,
    }
    if (el.tagName === 'SELECT' || el.tagName === 'INPUT' || el.tagName === 'TEXTAREA') return control(me, from)
    let run = []
    const flush = () => { if (run.length) text(me, run, area); run = [] }
    for (const child of el.shadowRoot ? [...el.shadowRoot.childNodes, ...el.childNodes] : el.childNodes) {
      if (child.nodeType === 3) run.push(child) // 挨着的几段是框架拆开的，其实是一句
      else if (child.nodeType === 1) {
        flush()
        // 收起来的 <details> 只看得见标题；有的网站给它做动画，浏览器会说里面看得见
        if (el.tagName !== 'DETAILS' || el.open || child.tagName === 'SUMMARY') visit(child, down)
      }
    }
    flush()
  }

  /** 输入框里的字是用户填的，不看；看的是选中的那一项、按钮上的字和灰色提示。 */
  function control(me, area) {
    const { el } = me, far = !me.shown && !me.mute && me.style.visibility === 'visible' && big(me.rect) && reach(me.rect, area)
    if (!me.shown && !far) return
    const button = el.tagName === 'INPUT' && /^(button|submit|reset)$/.test(el.type)
    const value = el.tagName === 'SELECT' ? el.selectedOptions[0]?.label ?? '' : button ? el.value : el.value ? '' : el.placeholder
    if (value.trim()) (far ? away : items).push({ me, el, text: value, control: true, rects: [me.rect], seen: [me.rect], size: parseFloat(me.style.fontSize) })
  }

  function text(me, nodes, area) {
    const value = nodes.map((n) => n.data).join('')
    if (!value.trim() || me.mute || me.style.visibility !== 'visible' || !(parseFloat(me.style.fontSize) >= 1)) return
    const range = document.createRange()
    range.setStart(nodes[0], 0)
    range.setEnd(nodes.at(-1), nodes.at(-1).length)
    const rects = [...range.getClientRects()].map(box).filter((r) => big(r, 0.5))
    const seen = rects.map((r) => cross(r, area.clip)).filter((r) => big(r) && onPage(r, me.fixed))
    if (!(alpha(me.style.color) * me.opacity > 0.3)) return
    if (seen.length) items.push({ me, el: me.el, nodes, text: value, rects, seen, cut: area.cut, size: parseFloat(me.style.fontSize) })
    else if (rects.some((r) => reach(r, area))) away.push({ me, el: me.el, text: value })
  }

  const start = { clip: WHOLE, cut: { ...WHOLE, byX: null, byY: null } }
  visit(document.body, { me: null, area: start, placedArea: start, fixedArea: start, opacity: 1, mute: false })
  const all = [...info.values()]
  const shown = all.filter((m) => m.shown)

  // ---- 认东西 ----
  const role = (el) => attr(el, 'role')
  const bordered = (m) => ['Top', 'Right', 'Bottom', 'Left'].every((s) => parseFloat(m.style[`border${s}Width`]) >= 1 && m.style[`border${s}Style`] !== 'none' && alpha(m.style[`border${s}Color`]) > 0.1)
  const painted = (m) => alpha(m.style.backgroundColor) > 0.1 || m.style.backgroundImage !== 'none'
  /** 是按钮，或者长得就是按钮的链接。 */
  const isButton = (m) => {
    const { el } = m
    if (el.tagName === 'BUTTON' || /^(button|tab)$/.test(role(el)) || (el.tagName === 'INPUT' && /^(button|submit|reset|image)$/.test(el.type))) return true
    return el.tagName === 'A' && el.hasAttribute('href') && m.style.display !== 'inline' && (bordered(m) || painted(m)) && m.rect.b - m.rect.t < 64
  }
  const buttons = new Set(shown.filter(isButton).map((m) => m.el))
  const climb = (el, test, max = 99) => { for (let n = 0; el && n <= max; el = parentOf(el), n++) if (test(el)) return el; return null }
  const inside = (el, box_) => climb(el, (e) => e === box_) !== null
  const flat = (t) => t.replace(/\s+/g, '')
  const blockOf = (el) => climb(el, (e) => !/^(inline|contents)$/.test(info.get(e)?.style.display ?? 'inline'))?.textContent ?? ''
  const isDialog = (el) => el.tagName === 'DIALOG' || /^(dialog|alertdialog)$/.test(role(el))
  const dialogs = shown.filter((m) => isDialog(m.el))
  const modals = dialogs.filter((m) => attr(m.el, 'aria-modal') === 'true' || (m.el.tagName === 'DIALOG' && m.el.matches(':modal')) || role(m.el) === 'alertdialog')
  let focus = document.activeElement
  while (focus?.shadowRoot?.activeElement) focus = focus.shadowRoot.activeElement
  const top = modals.find((m) => focus && inside(focus, m.el) && !modals.some((n) => n !== m && inside(n.el, m.el))) ?? modals.at(-1)

  // ---- overflow ----
  if (!rootHidden && root.scrollWidth > root.clientWidth + 1) {
    const edge = root.clientWidth + 1
    const wide = (r, clip) => Math.min(r.r, clip.r) + scrollX > edge
    // 第一个伸出去、而它外面那层没有伸出去的，就是撑破页面的；没有这样的元素，就是哪段字
    const culprit = all.find((m) => m.style.display !== 'inline' && !m.fixed && big(m.rect, 0) && wide(m.rect, m.clip) && !(m.parent && m.parent.el !== document.body && wide(m.parent.rect, m.parent.clip)))
    const words_ = items.find((i) => i.seen.some((r) => r.r + scrollX > edge))
    const el = culprit?.el ?? words_?.el ?? document.body
    stop('overflow', el, words_ && inside(words_.el, el) ? words_.text : '', `整页能左右滚：内容宽 ${root.scrollWidth}px，窗口只有 ${root.clientWidth}px`)
  }

  // ---- 一段字、一段字地看 ----
  const HAN = /\p{Script=Han}/gu
  const count = (t, re) => (t.match(re) ?? []).length
  const joined = items.map((i) => i.text).join(' ')
  const chinese = /^zh/i.test(root.lang) || count(joined, HAN) > 20 && count(joined, HAN) > count(joined, /[A-Za-z]/g) / 4
  const lines = (rects) => { // 上下错开一半以上才算另一行：同一行里大小字的位置也会差几个像素
    const rows = []
    for (const r of [...rects].sort((a, b) => a.t - b.t)) {
      const row = rows.find((q) => Math.min(q.b, r.b) - Math.max(q.t, r.t) > Math.min(q.b - q.t, r.b - r.t) / 2)
      if (row) row.b = Math.max(row.b, r.b)
      else rows.push({ t: r.t, b: r.b })
    }
    return rows.length
  }
  const letters = (t) => [...t.replace(/\s/g, '')].length
  const weight = (t) => count(t, HAN) + (letters(t) - count(t, HAN)) / 2 // 两个字母算一个字
  const flow = (m) => m.style.writingMode === 'horizontal-tb'
  const breaks = (i) => /\n/.test(i.text.trim()) && /pre|break-spaces/.test(i.me.style.whiteSpace)

  const STATES = 'pending|approved|rejected|submitted|cancelled|canceled|completed|processing|shipped|delivered|fulfilled|archived|inactive|expired|unpaid|refunded'
  const PART = `(?:${STATES}|review|reviewed|status|state|paid|draft|active|deleted|failed|success|error|in|out|of|not|no|waiting|wait|closed|open|opened|created|updated|stock|partially|partial|ready|to|for|approval|payment|delivery|started|done|new|on|hold|progress|returned|received|awaiting|enabled|disabled|manager|admin|user|leave|sick|annual|request|order)`
  const RAW_SNAKE = new RegExp(`(?<![\\w./-])${PART}(?:_${PART})+(?![\\w./-])`)
  const TAILS = /\.(com|cn|net|org|io|dev|app|gov|edu|top|co|me|info|local|internal|test|example|html?|js|ts|css|json|xml|ya?ml|md|txt|log|pdf|docx?|xlsx?|pptx?|csv|zip|gz|tar|png|jpe?g|svg|gif|webp|mp4|sql|py|java|go|sh|exe|dmg)$/i
  const bare = (t) => t.replace(/[\x21-\x7e]*[/@\\][\x21-\x7e]*/g, ' ') // 网址、邮箱、路径里的长串不算
  const near = (t, at, size) => t.slice(Math.max(0, at - 1), at + size + 1)

  function rawText(i) {
    const t = i.text, plain = bare(t), whole = t.trim()
    // 夹在长句子里的，多半是有人在讲它。看整段，不只看这一截
    const brief = (hit) => { const rest = blockOf(i.el).replace(hit, ''); return weight(rest) <= 12 || (weight(rest) <= 60 && !/[，。；！？]/.test(rest)) }
    const id = /(?<![\w-])[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?![\w-])/i.exec(plain)
      ?? /(?<![\w-])0[0-7][0-9A-HJKMNP-TV-Z]{24}(?![\w-])/.exec(plain) // ULID
      ?? /(?<![\w-])(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{24}(?![\w-])/.exec(plain) // Mongo
      ?? /(?<![\w-])c(?=(?:[a-z]*\d){3})[a-z0-9]{24}(?![\w-])/.exec(plain) // cuid
    if (id && /\d/.test(id[0])) stop('raw-id', i.el, t, `露出内部编号 ${id[0]}：显示它的名字或业务编号`)
    else if (/^#?(?=\d*[a-f])(?=[a-f]*\d)[0-9a-f]{8}(…|\.{3})?$/.test(whole)) note('raw-id', i.el, t, '像是截短了的内部编号，看一眼')
    else if (/(?<![\w-])[a-z]{2,8}_(?=[A-Za-z]*\d)(?=\d*[A-Za-z])[A-Za-z0-9]{12,}(?![\w-])/.test(plain)) note('raw-id', i.el, t, '像是内部编号，看一眼是不是该给人看')
    if (/\[object \w+\]/.test(t)) stop('raw-id', i.el, t, '把整个对象当字显示了')
    if (/Invalid Date/.test(t)) stop('raw-id', i.el, t, '时间没读出来，显示成了 Invalid Date')
    const none = /(?<!\w)(NaN)(?!\w)|(?<![\w.'"/-])(undefined|null)(?![\w'"/-]|\.\w)|(undefined|null)(?=([\/-])(\3)(?!\w))/.exec(t)
    if (none && !(count(t.replace(/undefined|null|NaN/g, ''), /[A-Za-z]{2,}/g) >= 3 && !count(near(t, none.index, none[0].length), HAN))) { // 英文句子里讲 null 的不算
      ;(brief(none[0]) && !/[|'"`]/.test(t) ? stop : note)('raw-id', i.el, t, `值是空的，直接显示成了 ${none[0]}`)
    }

    if (/\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(t) || /\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(\.\d+|\s?[+-]\d{2}(:?\d{2})?(?!\d)|Z)/.test(t) || /(Mon|Tue|Wed|Thu|Fri|Sat|Sun) [A-Z][a-z]{2} \d{2} \d{4} \d{2}:\d{2}/.test(t)) stop('raw-time', i.el, t, '时间没有格式化')
    else if (/^1[5-9]\d{8}(\d{3})?$/.test(whole) && !i.el.closest?.('a')) note('raw-time', i.el, t, '像是没格式化的时间戳，看一眼')
    else if (chinese && /\d{1,2}\/\d{1,2}\/\d{4}, \d{1,2}:\d{2}:\d{2} [AP]M/.test(t)) note('raw-time', i.el, t, '是浏览器默认的英文写法，看一眼')

    const big_ = /(?<![\w./-])[A-Z]{2,}(?:_[A-Z]{2,})+(?![\w/-]|\.\w)/.exec(plain)
    if (big_) (brief(big_[0]) ? stop : note)('raw-enum', i.el, t, `露出代码里的写法 ${big_[0]}`)
    else if (chinese && new RegExp(`^(${STATES})$`.toUpperCase()).test(whole)) stop('raw-enum', i.el, t, `露出代码里的写法 ${whole}`)
    else if (RAW_SNAKE.test(plain)) stop('raw-enum', i.el, t, `露出代码里的写法 ${RAW_SNAKE.exec(plain)[0]}`)
    else {
      const key = /(?<![\w./@-])[a-z][A-Za-z]*(?:\.[a-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)*){2,}(?![\w/@-]|\.\w)/.exec(plain)
      const one = /^[a-z][A-Za-z]*(\.[a-z][A-Za-z]+)$|^[a-z]+(_[a-z]+)+$|^[a-z]+([A-Z][a-z]+)+$/.test(whole)
        && whole.split(/[._]|(?=[A-Z])/).some((p) => new RegExp(`^${PART}$`, 'i').test(p)) // 人的账号也常写成 zhang_san
      if (key && !TAILS.test(key[0]) && !/^(www|com|org|cn|net|io)\./.test(key[0])) (brief(key[0]) ? stop : note)('raw-enum', i.el, t, `露出没翻译的键 ${key[0]}`)
      else if (one && !TAILS.test(whole)) note('raw-enum', i.el, t, '像是代码里的写法，看一眼')
      else if (chinese && new RegExp(`^(${STATES})$`, 'i').test(whole)) note('raw-enum', i.el, t, '中文页面里单独一个英文状态，看一眼')
    }

    const draft = /lorem ipsum|dolor sit amet|(?<![\w-])(TODO|TBD|FIXME)(?![\w-])|占位(文字|符|内容|文本)|示例(文字|文本)|这里是(标题|内容|描述|说明|正文)|此处(填写|放|写)/i.exec(t)
    const said = draft && /\p{Script=Han}/u.test(draft[0]) && !brief(draft[0]) // 长句子里讲占位符的
    if (draft && (!/^(todo|tbd|fixme)$/i.test(draft[0]) || draft[0] === draft[0].toUpperCase())) (said ? note : stop)('placeholder', i.el, t, `没写完的占位字“${draft[0]}”`)
    else if (/(^|[^\w*])[Xx]{3,}($|[^\w*])/.test(t) && !/\d[\s-]*[Xx]{3,}|[Xx]{3,}[\s-]*\d/.test(t)) stop('placeholder', i.el, t, '没写完的占位字“XXX”')
    else if (/待补充|敬请期待|coming soon|\{\{\s*[\w.]+\s*\}\}|\$\{[\w.]+\}/i.test(t)) note('placeholder', i.el, t, '像是没写完，看一眼')
  }

  // 项目定的日期、金额写法：编成正则，整个对上才算
  const quote = (t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const dateRule = (f) => new RegExp('^' + f.split(/(YYYY|YY|MM|DD|HH|hh|mm|ss|M|D|H|h)/).map((p) => ({ YYYY: '\\d{4}', YY: '\\d{2}', M: '[1-9]\\d?', D: '[1-9]\\d?', H: '\\d{1,2}', h: '\\d{1,2}' })[p] ?? (/^(MM|DD|HH|hh|mm|ss)$/.test(p) ? '\\d{2}' : quote(p))).join('') + '$')
  const moneyRule = (f) => {
    const m = /[#0][#0,]*(\.0+)?/.exec(f)
    if (!m) return null
    const whole = m[0].includes(',') ? '\\d{1,3}(,\\d{3})*' : '\\d+'
    return new RegExp(`^-?${quote(f.slice(0, m.index))}-?${whole}${m[1] ? `\\.\\d{${m[1].length - 1}}` : ''}${quote(f.slice(m.index + m[0].length))}$`)
  }
  const dates = (formats.date ?? []).map(dateRule), clock = (formats.date ?? []).some((f) => /H|h/.test(f))
  const moneys = (formats.money ?? []).map(moneyRule).filter(Boolean)
  const DATE = /(?<![\w./-])(?:(\d{4})([-/.年])(\d{1,2})(?:\2|月)(\d{1,2})日?|(\d{1,2})\/(\d{1,2})\/\d{4})(?!\d|[-/]\d|\.\w)(?:( ?\d{1,2}:\d{2}(?::\d{2})?)(?![\d:]))?/g
  const MONEY = /(?<![\w.])[-+−]?(?:[¥￥$€£]|CNY ?|RMB ?)\s?-?\d[\d,]*(?:\.\d+)?(?!\d)|(?<![\w.,¥￥$-])-?\d[\d,]*(?:\.\d+)?\s?元(?![旦素件宵月])/g

  function written(i) {
    const t = i.text
    if (dates.length && !/\d{4}-\d{2}-\d{2}T\d/.test(t)) for (const m of t.matchAll(DATE)) {
      const day = m[7] ? m[0].slice(0, -m[7].length) : m[0]
      const month = Number(m[3] ?? m[5]), date = Number(m[4] ?? m[6])
      if ((m[3] && month > 12) || date > 31 || !month || !date) continue
      if (dates.some((re) => re.test(m[0]) || (!clock && re.test(day)))) continue
      // 长句子里的可能是用户自己写的；带点的可能是版本号
      const sure = letters(t) - letters(m[0]) <= 12 && m[2] !== '.'
      ;(sure ? stop : note)('date-format', i.el, t, `日期写成 ${m[0]}，项目定的是 ${formats.date.join('、')}`)
    }
    if (moneys.length) for (const m of t.matchAll(MONEY)) {
      const value = m[0].trim()
      if (moneys.some((re) => re.test(value.replace(/^[+−]/, '')))) continue
      const rest = t.slice(0, m.index) + t.slice(m.index + m[0].length)
      const sure = letters(rest) <= (/元$/.test(value) ? 0 : 8) && !/^\s*(万|亿|千|k|K|M|起|以|内|-|–|~|～|至|到)/.test(t.slice(m.index + m[0].length)) && !/(满|超过|低于|高于|不超|最多|至少|[-–~～至到])\s*$/.test(t.slice(0, m.index)) && !/￥/.test(value)
        && formats.money.some((f) => /元$/.test(value) || f.includes(/[¥$€£]|CNY|RMB/.exec(value)?.[0])) // 别的币种，可能本来就要
      ;(sure ? stop : note)('money-format', i.el, t, `金额写成 ${value}，项目定的是 ${formats.money.join('、')}`)
    }
  }

  const bans = words.filter((w) => w?.no).map((w) => ({ ...w, re: new RegExp(/^[\x20-\x7e]+$/.test(w.no) ? `(?<![A-Za-z0-9_])${quote(w.no)}(?![A-Za-z0-9_])` : quote(w.no)) }))
  /** 只看字写得对不对的那几条。 */
  function wording(i) {
    if (!i.me.code) { rawText(i); written(i) }
    for (const w of bans) if (w.re.test(w.use ? i.text.split(w.use).join(' ') : i.text)) stop('words', i.el, i.text, `用了禁用词“${w.no}”${w.use ? `，改成“${w.use}”` : ''}`)
  }
  const inButton = new Map()
  const squeezed = new Set() // one-char-lines 报过的那段字、那个按钮
  for (const i of items) {
    const { me } = i
    const real = /[\p{L}\p{N}]/u.test(i.text)
    const small = i.size < 10.9 ? 11 : i.size < 11.9 ? 12 : 0
    if (small && real) {
      const minor = me.svg || climb(i.el, (e) => /^(SUP|SUB|RT)$/.test(e.tagName), 2)
      ;(small === 11 && !minor ? stop : note)('tiny-text', i.el, i.text, `字只有 ${+i.size.toFixed(1)}px，至少 ${small}px`)
    }
    wording(i)
    const button = climb(i.el, (e) => buttons.has(e))
    if (button) inButton.set(button, [...(inButton.get(button) ?? []), i])
    if (i.control || me.svg) continue
    clipped(i, button)
    const n = lines(i.rects), size = letters(i.text)
    // 段落里两个字的链接正好赶上折行，不算挤
    const alone = n >= 3 || flat(blockOf(i.el)) === flat(i.text)
    if (n >= 2 && flow(me) && !me.turned && !breaks(i) && ((n >= 3 && size / n <= 2) || (size === n && alone))) {
      squeezed.add(i.el)
      stop('one-char-lines', i.el, i.text, `${size} 个字挤成了 ${n} 行：给它留够宽度，或者不许折行`)
    }
    else if (weight(bare(i.text)) > 80 && !button && /^(P|DIV|SPAN|SMALL|LABEL)$/.test(i.el.tagName) && !climb(i.el, (e) => e.tagName === 'ARTICLE')) note('long-text', i.el, i.text, `一段说明有 ${Math.round(weight(bare(i.text)))} 个字，超过 80`)
  }
  for (const i of away) wording(i)
  for (const [button, own_] of inButton) {
    const parts = own_.filter((i) => !i.control && !i.me.svg)
    const words_ = parts.map((i) => i.text.trim()).join('')
    const size = weight(words_)
    // 上下排着几块字的是卡片，不是一句话折了行
    if (parts.length !== 1 || breaks(parts[0]) || !flow(parts[0].me) || lines(parts[0].rects) < 2) continue
    if (letters(words_) === lines(parts[0].rects) || (lines(parts[0].rects) >= 3 && letters(words_) / lines(parts[0].rects) <= 2)) continue // 上面已经报过
    squeezed.add(button)
    ;(size <= 12 ? stop : note)('one-char-lines', button, words_, '按钮的字折行了')
  }

  // ---- line-start、short-wrap：只提醒 ----
  /** 表格里同一列只说一次，表头和格子算一起。 */
  const perColumn = new Map()
  function once(rule, el, text, why) {
    const col = column(el)
    if (!col?.grid) return note(rule, el, text, why)
    if (!perColumn.has(col.grid)) perColumn.set(col.grid, new Map())
    const cols = perColumn.get(col.grid), key = rule + col.at
    if (cols.has(key)) cols.get(key).count += 1
    else cols.set(key, note(rule, col.cell, text, why))
  }
  const middle = (r) => (r.t + r.b) / 2
  const spot = document.createRange()
  /** 一段字里第 at 个字的位置。 */
  const place = (i, at) => {
    for (const n of i.nodes) {
      if (at < n.length) { spot.setStart(n, at); spot.setEnd(n, at + 1); const r = spot.getClientRects(); return r.length ? box(r[r.length - 1]) : null }
      at -= n.length
    }
    return null
  }
  // 同一块里的几段字放在一起看：<b>复印纸</b>、文件夹 是一句话
  const blocks = new Map()
  for (const i of items) {
    if (i.control || i.me.svg || i.me.code || i.me.turned || !flow(i.me)) continue
    const el = climb(i.el, (e) => !/^(inline|contents)$/.test(info.get(e)?.style.display ?? 'inline')) ?? document.body
    blocks.set(el, [...(blocks.get(el) ?? []), i])
  }
  const inlineTo = (el, box_) => { for (; el && el !== box_; el = parentOf(el)) if (!/^(inline|contents)/.test(info.get(el)?.style.display ?? '')) return false; return !!el }
  const isBreak = (i) => i.nodes[0].previousSibling?.nodeName === 'BR'
  const order = new Map(items.map((i, n) => [i, n]))
  const starts = new Set()
  for (const [el, own_] of blocks) for (const i of own_) {
    if (squeezed.has(i.el) || starts.has(el)) continue
    const many = i.rects.length > 1 && lines(i.rects) > 1
    const marks = [...i.text.matchAll(/[、，。；：！？）」』”’》】〉]/g)].filter((m) => !(m[0] === '’' && /^\w/.test(i.text.slice(m.index + 1)))).slice(0, 20) // it’s 里的不是标点
    for (const m of marks) {
      const lead = i.text.slice(0, m.index)
      if (lead.trim() ? !many : isBreak(i)) continue
      const from = lead.trim() ? i : items[order.get(i) - 1] // 这段字的头一个，就和前一段的最后一个字比
      if (!from?.nodes || (from !== i && !inlineTo(from.el, el))) continue
      const before = from === i ? lead : from.text, gap = before.slice(before.trimEnd().length)
      if (/\n/.test(gap) && /pre|break-spaces/.test(i.me.style.whiteSpace)) continue
      const r = place(i, m.index), p = r && place(from, before.trimEnd().length - 1)
      if (!p || middle(r) <= p.b || !i.seen.some((q) => middle(r) > q.t && middle(r) < q.b)) continue
      const { wordBreak, overflowWrap, lineBreak } = i.me.style
      const by = wordBreak === 'break-all' ? 'word-break: break-all 弄的，中文不用写它' : lineBreak === 'anywhere' ? 'line-break: anywhere 弄的，去掉它' : overflowWrap === 'anywhere' ? '多半是 overflow-wrap: anywhere 弄的，换成 break-word' : '看一下 word-break、overflow-wrap 和这一块的宽度'
      once('line-start', el, el.textContent, `有一行开头是标点“${short(i.text.slice(m.index), 8)}”：${by}`)
      starts.add(el)
      break
    }
  }

  const SHORT = 6
  const WHEN = /\d{4}([-/.])\d{1,2}\1\d{1,2}|(?:\d{4}\s?年\s?)?\d{1,2}\s?月\s?\d{1,2}\s?日|\d{4}\s?年\s?\d{1,2}\s?月|\d{1,2}:\d{2}(?::\d{2})?/g // 一个日期或时间，中间不该断
  for (const [el, own_] of blocks) {
    const whole = own_.map((i) => i.text).join('')
    if (letters(whole) > SHORT && letters(whole.replace(WHEN, '')) > SHORT) continue // 日期、时间再长也算短词
    if (letters(whole) < 2 || !/[\p{Script=Han}\d]/u.test(whole) || starts.has(el) || own_.some((i) => squeezed.has(i.el) || breaks(i))) continue
    if (lines(own_.flatMap((i) => i.rects)) < 2 || el.querySelector('br')) continue
    const m = info.get(el), button = climb(el, (e) => buttons.has(e), 4)
    if (button && squeezed.has(button)) continue
    const tag = m && painted(m) && parseFloat(m.style.borderTopLeftRadius) > 0 && m.rect.b - m.rect.t < 80
    const kind = button ?? climb(el, (e) => /^(TD|TH|LABEL)$/.test(e.tagName) || /^(cell|gridcell|columnheader|rowheader)$/.test(role(e)), 4) ?? (tag ? el : null)
    if (!kind) continue
    // 一个字一个字找断在哪：断在顿号、斜杠后面，或者“张三 李四”两个词中间，是正常折行
    const rows = [''], cuts = [] // cuts：每一行从第几个字开始
    let last = null, before = 0
    for (const i of own_) {
      for (let at = 0; at < i.text.length; at++) {
        if (!i.text[at].trim()) { rows[rows.length - 1] += ' '; continue }
        const r = place(i, at)
        if (!r) continue
        if (last && middle(r) > last.b) { rows.push(''); cuts.push(before + at) }
        rows[rows.length - 1] += i.text[at]
        last = r
      }
      before += i.text.length
    }
    const when = [...whole.matchAll(WHEN)].some((m) => cuts.some((at) => at > m.index && at < m.index + m[0].length))
    const bad = when || letters(whole) <= SHORT && rows.slice(1).some((next, n) => !/[、，；,;/·|]\s*$/.test(rows[n]) && !(/(^|\s)\p{Script=Han}{2,}\s+$/u.test(rows[n]) && /^\p{Script=Han}{2,}(\s|$)/u.test(next)))
    if (bad) once('short-wrap', kind, whole, `${letters(whole)} 个字折成了 ${rows.length} 行“${rows.map((t) => t.trim()).join(' / ')}”：留够宽度，或者写 white-space: nowrap`)
  }

  // ---- scrolled-actions：框能滚没关系，动作不滚就看不见才说 ----
  const present = (m) => m.style.visibility === 'visible' && !m.mute && big(m.rect)
  const scrollers = new Map() // 能左右滚的框 → 不滚就看不见的动作
  for (const m of all) {
    const { el, style } = m
    if (!/auto|scroll/.test(style.overflowX) || style.direction === 'rtl' || el === document.body || el === root || m.code || !present(m)) continue
    if (el.scrollWidth <= el.clientWidth + 1 || !onPage(m.rect, m.fixed) || Math.min(m.rect.r, m.clip.r) - Math.max(m.rect.l, m.clip.l) < 2 || (top && !inside(el, top.el))) continue
    if (style.scrollSnapType !== 'none' || /carousel|轮播/i.test(attr(el, 'aria-roledescription')) || el.querySelector(':scope > pre, :scope > code')) continue
    scrollers.set(el, { m, out: [], strip: null, cards: new Map() })
  }
  const isAction = (m) => isButton(m) || isField(m.el) || (m.el.tagName === 'A' && m.el.hasAttribute('href'))
  const textOf = (el) => (el.innerText ?? el.textContent ?? '').replace(/\s+/g, ' ').trim()
  if (scrollers.size) for (const m of all) {
    if (!isAction(m) || !present(m)) continue
    let pinned = false, frame = null, outer = false
    for (let e = m; e; e = e.parent) {
      if (e !== m && scrollers.has(e.el)) { frame = scrollers.get(e.el); break }
      if (e !== m && isAction(e)) outer = true // 套在别的动作里的，算外面那个
      if (e.style.position === 'fixed') break
      if (e.style.position === 'sticky' && (e.style.left !== 'auto' || e.style.right !== 'auto')) pinned = true // 钉在边上的操作列一直看得见
    }
    if (!frame || outer || climb(m.el, (e) => e.tagName === 'TH' || role(e) === 'columnheader')) continue // 表头上的排序跟着那一列走
    const { el, rect } = frame.m, left = rect.l + el.clientLeft, edge = left + el.clientWidth + 2
    const shift = (r) => r + (pinned ? 0 : el.scrollLeft)
    if (shift(m.rect.r) <= edge) { frame.near = true; continue }
    if (m.rect.r - m.rect.l > el.clientWidth * 0.6 && shift(m.rect.l) < edge - 40) continue // 整行都能点的，左边已经看得见
    frame.out.push(m)
  }
  for (const [el, { m, out, near: some }] of scrollers) {
    if (!out.length) continue
    const called = (a) => short(isField(a.el) ? labelOf(a.el) || attr(a.el, 'placeholder') : textOf(a.el) || attr(a.el, 'aria-label') || attr(a.el, 'title') || a.el.value || a.el.querySelector('img[alt]')?.alt || '', 12)
    // 标签条、筛选条：框里除了动作没别的字，露出来的几个已经说明后面还有。写着“删除、导出”的一排按钮不是标签条
    const DO = /^(新建|新增|添加|编辑|修改|删除|停用|启用|导出|导入|打印|下载|保存|提交|撤回|批准|驳回|作废)/
    const strip = role(el) === 'tablist' || el.querySelector(':scope [role=tablist]') && !el.querySelector('table')
      || (some && !el.querySelector('table, [role=row], [role=toolbar]') && role(el) !== 'toolbar' && !out.some((a) => DO.test(called(a)))
        && items.every((i) => !inside(i.el, el) || climb(i.el, (e) => info.get(e) && isAction(info.get(e)))))
    if (strip) continue
    // 看板、一排卡片：动作在自己的卡片里，卡片滚进来就一起看见
    const inCard = (a) => {
      if (column(a.el)) return false
      const view = m.rect.l + el.clientLeft + el.clientWidth
      let card = null
      for (let e = a.parent; e && e.el !== el; e = e.parent) if (e.rect.r - e.rect.l <= el.clientWidth && e.rect.r >= a.rect.r - 1 && e.rect.r + el.scrollLeft > view + 2) card = e
      return card && weight(textOf(card.el)) - [...card.el.querySelectorAll('a[href], button, [role=button]')].reduce((n, b) => n + weight(textOf(b)), 0) > SHORT
    }
    const left = out.filter((a) => !inCard(a))
    if (!left.length) continue
    // 同一列、同一个位置上每行都不一样的（人名、单号），用表头叫它
    const slots = new Map(), taken = new Map()
    for (const a of left) {
      const col = column(a.el), nth = col ? taken.get(col.cell) ?? 0 : 0, key = col ? `${col.at}.${nth}` : ''
      if (col) taken.set(col.cell, nth + 1)
      if (!slots.has(key)) slots.set(key, [])
      slots.get(key).push({ a, col, name: called(a) })
    }
    const names = new Set()
    for (const [key, list] of slots) {
      const kinds = new Set(list.map((x) => x.name))
      const top_ = key && kinds.size >= 3 && kinds.size > list.length / 2 && list[0].col.grid?.querySelector('tr, [role=row]')?.children[list[0].col.at]
      const head = top_ ? textOf(top_) : ''
      if (head) names.add(`${short(head, 12)}（这一列）`)
      else for (const x of list) names.add(x.name || (isField(x.a.el) ? '没名字的输入框' : '没名字的按钮'))
    }
    const list = [...names], listed = list.slice(0, 5).join('、') + (list.length > 5 ? '等' : '')
    note('scrolled-actions', el, listed, `要往右滚才看得见 ${list.length} 种动作（共 ${left.length} 个）：${listed}。把它们挪到看得见的地方，或者把操作列钉在右边`)
  }

  // ---- unseen：里面自己滚的框，图里只有露出来的那一段。最多说两个，藏得多的先说 ----
  const rest = (m) => { const more = [m.el.scrollHeight - m.el.clientHeight, m.el.scrollWidth - m.el.clientWidth], over = [m.style.overflowY, m.style.overflowX]; return Math.max(...more.map((n, at) => (/auto|scroll/.test(over[at]) ? n : 0))) }
  const rolling = shown.filter((m) => (m.el !== document.body || getComputedStyle(root).overflowY !== 'visible') && !/^(TEXTAREA|SELECT)$/.test(m.el.tagName) && (!top || inside(m.el, top.el)) && rest(m) > 8)
  for (const m of rolling.sort((a, b) => rest(b) - rest(a)).slice(0, 2)) note('unseen', m.el, '', '自己滚，图里只有露出来的那一段；滚在外面的只查了字写得对不对。要查就在测试里滚到那里，断言看到它，再调一次')

  // ---- clipped ----
  function clipped(i, button) {
    const { cut, rects, el } = i
    const over = (r) => r.r > cut.r + 2 || r.l < cut.l - 2
    const under = (r) => (r.t + r.b) / 2 > cut.b || (r.t + r.b) / 2 < cut.t
    const side = rects.some(over), down = rects.some(under)
    if ((!side && !down) || rects.every((r) => under(r) || r.l >= cut.r || r.r <= cut.l)) return // 一点都看不见的是收起来了
    const by = side ? cut.byX : cut.byY
    const kind = button ?? climb(el, (e) => /^(H[1-6]|TH|TD|LABEL|LEGEND)$/.test(e.tagName) || /^(heading|columnheader|cell|gridcell)$/.test(role(e)), 6)
    const m = info.get(el)
    const badge = !kind && letters(i.text) <= 12 && m.rect.b - m.rect.t <= 32 && painted(m) && parseFloat(m.style.borderTopLeftRadius) > 0
    const target = kind ?? el
    const full = flat(i.text)
    const known = climb(el, (e) => flat(attr(e, 'title')).includes(full) || e.hasAttribute?.('data-tooltip') || e.hasAttribute?.('aria-describedby') || e.hasAttribute?.('data-state'), 5)
      || [...el.children].some((e) => flat(attr(e, 'title')).includes(full))
    if (known) return
    const why = `字被截掉了，又没有 title 能看到全文`
    const cell = /^TD$/.test(target.tagName) || /cell$/.test(role(target))
    // 切掉它的是它自己这一小块，才是截字；外面的大框切掉半边，可能是轮播，只提醒
    const mine = by && (inside(by, target) || flat(by.textContent ?? '') === flat(target.textContent ?? ''))
    const opens = climb(el, (e) => (e.tagName === 'A' && e.hasAttribute('href') && e !== button) || role(e) === 'combobox' || flat(attr(e, 'aria-label')).includes(full) || e.hasAttribute?.('aria-haspopup'), 6)
    ;((kind || badge) && !cell && mine && !opens ? stop : note)('clipped', target, i.text, mine ? why : '被外面的框切掉一截，看一眼')
  }

  // ---- touch ----
  if (phone) for (const m of shown) {
    const { el, style } = m, tag = el.tagName, r = role(el)
    const field = tag === 'SELECT' || tag === 'TEXTAREA' || (tag === 'INPUT' && !/^(hidden|range|button|submit|reset|image)$/.test(el.type)) || /^(combobox|textbox|searchbox|spinbutton)$/.test(r)
    const tick = (tag === 'INPUT' && /^(checkbox|radio)$/.test(el.type)) || /^(checkbox|radio|switch)$/.test(r)
    const icon = tag === 'A' && el.hasAttribute('href') && !flat(el.innerText ?? '') && !m.svg && m.rect.r - m.rect.l <= 64 // 再宽的是标志图
    const button = buttons.has(el) || r === 'menuitem'
    const link = tag === 'A' && el.hasAttribute('href') && !icon && !button && style.display !== 'inline' && climb(el, (e) => e.tagName === 'NAV', 6)
    if (!field && !tick && !icon && !button && !link) continue
    if (style.display === 'inline' && !field && !icon && !tick && [...parentOf(el).childNodes].some((n) => n.nodeType === 3 && n.data.trim().length > 1)) continue // 夹在一句话里的
    const typed = field && !tick
    const areas = [m.rect]
    for (const label of el.labels ?? []) if (info.get(label)?.shown) {
      const q = info.get(label).rect, gap = Math.max(q.l - m.rect.r, m.rect.l - q.r, q.t - m.rect.b, m.rect.t - q.b)
      areas.push(q)
      if (gap <= 12) areas.push({ l: Math.min(q.l, m.rect.l), t: Math.min(q.t, m.rect.t), r: Math.max(q.r, m.rect.r), b: Math.max(q.b, m.rect.b) })
    }
    if (tick || !field) { const label = climb(el, (e) => e.tagName === 'LABEL', 4); if (label && info.get(label)) areas.push(info.get(label).rect) }
    if (!typed) for (let e = m.parent, n = 0; n < 2 && e?.style.cursor === 'pointer' && e.el.querySelectorAll('button, a, input, select, [role]').length === 1; e = e.parent, n++) areas.push(e.rect) // 外面一层也是手形，点它一样
    for (const which of ['::before', '::after']) { // 用伪元素把点得到的地方撑大，是常见做法
      const p = getComputedStyle(el, which)
      if (p.content === 'none' || p.position !== 'absolute' || p.pointerEvents === 'none' || /hidden|clip/.test(style.overflow)) continue
      areas.push({ l: 0, t: 0, r: Math.max(m.rect.r - m.rect.l, parseFloat(p.width) || 0), b: Math.max(m.rect.b - m.rect.t, parseFloat(p.height) || 0) })
    }
    const least = (q) => Math.min(q.r - q.l, q.b - q.t)
    const best = Math.max(...areas.map(least)), self = least(m.rect)
    const size = (q) => `${Math.round(q.r - q.l)}×${Math.round(q.b - q.t)}`
    const seen = typed ? self : best
    if (seen >= 43.5) continue
    // 真正的框画在外面一层，或者外面套着够大的 label：点那里多半也行，但说不准
    const frame = typed && !bordered(m) && !painted(m) && climb(parentOf(el), (e) => { const q = info.get(e); return q && (bordered(q) || painted(q)) && least(q.rect) >= 39.5 }, 2)
    const what = field || tick ? labelOf(el) || attr(el, 'placeholder') || attr(el, 'name') : el.value ? el.value : el.innerText?.trim() || attr(el, 'aria-label') || attr(el, 'placeholder') || attr(el, 'name')
    const why = `点得到的地方只有 ${size(typed ? m.rect : areas.find((q) => least(q) === best))}，手机上至少 40×40`
    if (seen >= 39.5) note('touch', el, what, `点得到的地方 ${size(typed ? m.rect : areas.find((q) => least(q) === best))}，最好到 44×44`)
    else (frame || link || (typed && best >= 39.5) ? note : stop)('touch', el, what, why)
  }

  // ---- overlap ----
  const chain = (m) => { const out = []; for (; m; m = m.parent) out.push(m); return out.reverse() }
  const solid = (m) => alpha(m.style.backgroundColor) * m.opacity >= 0.5 || m.style.backgroundImage !== 'none' || (m.style.backdropFilter ?? 'none') !== 'none'
  const covers = (m, r) => m.rect.l <= r.l + 1 && m.rect.t <= r.t + 1 && m.rect.r >= r.r - 1 && m.rect.b >= r.b - 1
  /** 两段字哪个画在上面：从分岔的地方往下，先比定位和 z-index，再比先后。 */
  function above(a, b) {
    const ca = chain(a.me), cb = chain(b.me)
    let n = 0
    while (ca[n] && ca[n] === cb[n]) n += 1
    const level = (rest) => { const p = rest.find((m) => m.style.position !== 'static' || m.style.zIndex !== 'auto' || m.style.transform !== 'none' || m.opacity < (m.parent?.opacity ?? 1)); return p ? parseInt(p.style.zIndex) || 0 : -0.5 }
    const ra = ca.slice(n), rb = cb.slice(n), za = level(ra), zb = level(rb)
    const first = za === zb ? a.me.order > b.me.order : za > zb
    return first ? [a, b, ra] : [b, a, rb]
  }
  function hiddenBelow(up, low, branch, at) {
    if (branch.some((m) => solid(m) && covers(m, at))) return true
    const x = (at.l + at.r) / 2, y = (at.t + at.b) / 2
    if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) return false
    for (const el of document.elementsFromPoint(x, y)) { // 中间还隔着别的不透明的东西
      if (el === low.el) return false
      const m = info.get(el)
      if (m && !inside(low.el, el) && solid(m)) return true
    }
    return false
  }
  const glyphs = []
  for (const i of items) {
    if (i.control || i.me.svg || i.me.turned || (top && !inside(i.el, top.el)) || climb(i.el, (e) => /^(SUP|SUB|RT|RUBY)$/.test(e.tagName), 2)) continue
    for (const r of i.seen) { // 行高会互相压着，字不会：只取字真正占的那一截
      const mid = (r.t + r.b) / 2, half = Math.min(r.b - r.t, i.size * 0.8) / 2
      glyphs.push({ i, l: r.l, r: r.r, t: mid - half, b: mid + half })
    }
  }
  glyphs.sort((a, b) => a.t - b.t)
  const told = new Set()
  glyphs.forEach((a, n) => {
    for (let k = n + 1; k < glyphs.length && glyphs[k].t < a.b - 2; k++) {
      const b = glyphs[k], at = cross(a, b)
      if (a.i === b.i || a.i.el === b.i.el || at.r - at.l < 4 || at.b - at.t < 3) continue
      const [up, low, branch] = above(a.i, b.i)
      if (told.has(low) || hiddenBelow(up, low, branch, at)) continue
      told.add(low)
      stop('overlap', up.el, up.text, `和“${short(low.text, 20)}”（${named(low.el)}）叠在一起`)
    }
  })

  // ---- broken-image ----
  for (const m of all) {
    const { el } = m
    if (el.tagName !== 'IMG' || m.mute || m.style.visibility !== 'visible' || !attr(el, 'src') && !attr(el, 'srcset')) continue
    if ((el.width === 1 && el.height === 1) || !el.complete || (el.loading === 'lazy' && !el.currentSrc)) continue
    if (el.naturalWidth === 0) (/svg/.test(el.currentSrc) ? note : stop)('broken-image', el, el.alt || el.currentSrc.split('?')[0].slice(-60), '图片没加载出来')
  }

  // ---- dialog-focus、first-screen ----
  if (top) {
    // 弹窗里的下拉列表常常画在弹窗外面，焦点在那里也对
    const at = focus && (inside(focus, top.el) || climb(focus, (e) => /^(listbox|menu|tree|grid|dialog|alertdialog)$/.test(role(e)) || e.matches?.(':popover-open')))
    if (!at) stop('dialog-focus', top.el, attr(top.el, 'aria-label') || top.el.innerText || '', `弹窗开着，焦点在 ${focus ? named(focus) : '别处'}，键盘操作的人进不来`)
  } else if (!dialogs.length) {
    const marked = [...document.querySelectorAll('[data-main]')], mains = marked.map((el) => info.get(el)).filter((m) => m && big(m.rect) && m.style.visibility === 'visible')
    const depth = (m) => {
      let y = m.rect.t
      for (let e = m; e && !e.fixed; e = e.parent) if (e.parent && e.el !== m.el) y += e.el === document.body || e.el === root ? 0 : e.el.scrollTop
      return y + (m.fixed ? 0 : scrollY)
    }
    if (!marked.length) note('first-screen', document.body, '', '没有标出主内容：给它加上 data-main')
    else if (!mains.length) note('first-screen', marked[0], '', '标了 data-main 的主内容看不见')
    else if ((config?.ends ?? [390, 1280]).includes(width)) {
      const best = mains.reduce((a, b) => (depth(b) < depth(a) ? b : a))
      if (depth(best) > innerHeight - 40) stop('first-screen', best.el, best.el.innerText ?? '', `主内容从 ${Math.round(depth(best))}px 才开始，第一屏只有 ${innerHeight}px`)
    }
  }

  // ---- 只提醒的 ----
  const actions = (box_) => shown.filter((m) => buttons.has(m.el) && inside(m.el, box_))
  const heads = shown.filter((m) => (m.el.tagName === 'HEADER' || role(m.el) === 'banner') && !climb(m.el, (e) => isDialog(e)))
  const title = shown.find((m) => m.el.tagName === 'H1')
  if (title && !climb(title.el, (e) => e.tagName === 'HEADER') && title.parent && !/^(MAIN|BODY)$/.test(title.parent.el.tagName)) heads.push(title.parent)
  for (const h of heads) { const n = actions(h.el).length; if (n > 4) note('many-actions', h.el, '', `页头有 ${n} 个按钮，超过 4 个`) }
  const perRow = new Map()
  for (const m of shown) if (buttons.has(m.el) || (m.el.tagName === 'A' && m.el.hasAttribute('href'))) {
    const row = climb(m.el, (e) => e.tagName === 'TR' || role(e) === 'row')
    if (!row) continue
    const cell = climb(m.el, (e) => /^T[DH]$/.test(e.tagName) || /cell$/.test(role(e)))
    if (buttons.has(m.el) || (cell && cell === [...row.children].at(-1))) perRow.set(row, (perRow.get(row) ?? 0) + 1)
  }
  for (const [row, n] of perRow) if (n > 2) note('many-actions', row, row.innerText, `一行有 ${n} 个动作，超过 2 个`)
  for (const m of shown) {
    const { el } = m, tag = el.tagName
    if (role(el) === 'search' || tag === 'SEARCH' || /筛选|过滤|filter/i.test(attr(el, 'aria-label') + ' ' + (typeof el.className === 'string' ? el.className : '') + ' ' + el.id)) {
      const n = shown.filter((c) => /^(INPUT|SELECT)$/.test(c.el.tagName) && !/^(button|submit|reset|radio|checkbox)$/.test(c.el.type) && inside(c.el, el)).length
      if (n > 6 && !climb(parentOf(el), (e) => role(e) === 'search')) note('many-filters', el, '', `筛选有 ${n} 个，超过 6 个`)
    }
    if (buttons.has(el) && (el.disabled || attr(el, 'aria-disabled') === 'true')) {
      const said = attr(el, 'title') || attr(el, 'aria-busy') === 'true' || attr(el, 'aria-describedby').split(/\s+/).some((id) => id && document.getElementById(id)?.textContent.trim())
        || /[上下前后]一页|首页|末页|[<>‹›«»←→]|prev|next|…|\.\.\.|中$|^已/i.test((el.innerText ?? '').trim() + attr(el, 'aria-label'))
        || climb(parentOf(el), (e) => attr(e, 'title') || [...e.children].some((c) => /^(note|status|alert)$/.test(role(c)) && c.textContent.trim()), 1)
      if (!said) note('disabled', el, el.innerText || attr(el, 'aria-label'), '按不了，又没说为什么：旁边写一句，或者用 aria-describedby 指过去')
    }
  }
  if (phone) for (const m of dialogs) if ((m.rect.r - m.rect.l) / innerWidth > 0.85) note('wide-dialog', m.el, attr(m.el, 'aria-label'), `弹窗占了屏幕宽的 ${Math.round((m.rect.r - m.rect.l) / innerWidth * 100)}%，超过 85%`)
  const entries = new Map()
  for (const m of shown) if (m.el.tagName === 'A' && m.el.hasAttribute('href')) {
    const nav = climb(m.el, (e) => e.tagName === 'NAV' || role(e) === 'navigation')
    if (!nav || /面包屑|breadcrumb|分页|翻页|pagination/i.test(attr(nav, 'aria-label'))) continue
    const key = m.el.href.split('#')[0] + '|' + flat(m.el.innerText ?? '')
    if (flat(m.el.innerText ?? '') && entries.has(key)) note('twice-in-nav', m.el, m.el.innerText, '同一个入口在导航里出现了两次')
    entries.set(key, m.el)
  }

  const out = { stop: [], note: [] }
  for (const { level, ...one } of found.values()) out[level].push(one)
  return out
}
