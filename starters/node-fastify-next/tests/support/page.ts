import { existsSync, readdirSync, readFileSync } from 'node:fs'
import path from 'node:path'
import { stripVTControlCharacters } from 'node:util'
import { expect, test as base, type Page, type TestInfo } from '@playwright/test'
import { expectNoA11yViolations } from './axe'

// 页面测试用这里的 test 和 expect：从打开页面起就记着控制台报错和失败的请求。
// 走到一个状态、断言看到了它，就调用 checkState，一次扫 axe、在几种尺寸各查一遍规则、各截一张图。

const WEB = '390,768,1280'

/** 查哪几种尺寸：工具给的 ORDEXA_SIZES；直接跑测试时没有它，自己从 package/surfaces.json 取这一层的面写的；
 *  没有这个文件，才用 playwright.config.ts 里 metadata.sizes 那份，那里也没写就是网页的三种。 */
export function sizesOf(testInfo: TestInfo): string[] {
  const root = rootOf(testInfo), own = String(testInfo.config.metadata.sizes ?? WEB)
  return (process.env.ORDEXA_SIZES || said(root, testInfo) || own).split(',').map((text) => text.trim())
}

function said(root: string, testInfo: TestInfo) {
  type Face = { first?: string; walk?: string; sizes?: (number | string)[] }
  const read_ = (name: string) => JSON.parse(read(path.join(root, 'package', name)) || 'null') as unknown
  const faces = read_('surfaces.json') as Face[] | null
  if (!faces) return ''
  const layers = (read_('commands.json') as { test?: Record<string, { kind?: string; files?: string[] }> } | null)?.test ?? {}
  const file = path.relative(root, testInfo.file).split(path.sep).join('/')
  const here = Object.keys(layers).filter((name) => layers[name]!.kind === 'playwright' && layers[name]!.files?.some((glob) => like(glob).test(file)))
  const face = faces.find((one) => here.includes(one.walk ?? '')) ?? faces.find((one) => here.includes(one.first ?? ''))
  return face && (face.sizes?.join(',') || WEB)
}

/** commands.json 里 files 的写法：** 跨目录，* 不跨，{a,b} 任选。 */
const like = (glob: string): RegExp => new RegExp(`^${glob.replace(/\*\*\/|\*\*|\*|\?|\{[^}]*\}|[.+^$()|[\]\\]/g, (one) => (one === '**/' ? '(?:.*/)?' : one === '**' ? '.*' : one === '*' ? '[^/]*' : one === '?' ? '[^/]' : one.startsWith('{') ? `(?:${one.slice(1, -1).split(',').map((part) => like(part).source.slice(1, -1)).join('|')})` : `\\${one}`))}$`)

/** 390 或 900x640；放大到 200% 在后面加 @2，页面能用的宽和高就各剩一半。name 是附件里的名字：390、900@2。 */
function sizeOf(text: string) {
  const [, width, height, zoom = '1'] = /^(\d+)(?:x(\d+))?(?:@(\d(?:\.\d+)?))?$/.exec(text) ?? []
  if (!Number(width)) throw new Error(`尺寸 ${text} 看不懂，写成 390、900x640 或 900x640@2`)
  const wide = Number(width), usual: Record<number, number> = { 320: 568, 375: 667, 390: 844, 430: 932, 768: 1024, 1280: 800 }
  const tall = Number(height) || (usual[wide] ?? Math.round(wide * (wide < 600 ? 2.1 : 0.7)))
  return { name: Number(zoom) === 1 ? String(wide) : `${wide}@${zoom}`, zoomed: Number(zoom) !== 1, view: { width: Math.floor(wide / Number(zoom)), height: Math.floor(tall / Number(zoom)) } }
}

/** 项目根目录：放在 weapp/ 这样的子目录里时，包在上一层。 */
function rootOf(testInfo: TestInfo) {
  let root = testInfo.config.configFile ? path.dirname(testInfo.config.configFile) : process.cwd()
  while (!existsSync(path.join(root, 'package/tool')) && root !== path.dirname(root)) root = path.dirname(root)
  return root
}

type Finding = { rule: string; width?: number | string; element: string; text: string; why: string; count: number }
type Result = { stop: Finding[]; note: Finding[] }
type Failed = { what: string; url: string; duringAxe: boolean }
type Log = { console: Failed[]; requests: Failed[]; inAxe: boolean; judged: number }
type Except = { rule: string; page?: string; state?: string; why?: string; by?: string; until?: string }
type Rules = { words?: { no: string; use?: string }[]; formats?: { date?: string[]; money?: string[] }; except?: Except[] }

const logs = new WeakMap<Page, Log>()

/** 记下这个页面的控制台报错、页面异常和失败的请求。自己开的第二个页面，打开网址之前先调用它。 */
export function watch(page: Page): Page {
  if (logs.has(page)) return page
  const log: Log = { console: [], requests: [], inAxe: false, judged: 0 }
  logs.set(page, log)
  page.on('console', (message) => {
    if (message.type() === 'error' && !message.text().startsWith('[Report Only]')) log.console.push({ what: message.text(), url: message.location().url, duringAxe: log.inAxe })
  })
  page.on('pageerror', (error) => log.console.push({ what: String(error), url: '', duringAxe: log.inAxe }))
  page.on('response', (response) => {
    if (response.status() >= 400) log.requests.push({ what: String(response.status()), url: response.url(), duringAxe: log.inAxe })
  })
  page.on('requestfailed', (request) => {
    const why = request.failure()?.errorText ?? ''
    // 换页时没下完的请求会被浏览器取消，不是坏了
    if (!why.includes('ERR_ABORTED')) log.requests.push({ what: `断了（${why.replace('net::', '')}）`, url: request.url(), duringAxe: log.inAxe })
  })
  return page
}

export const test = base.extend({
  page: async ({ page }, use) => { await use(watch(page)) },
})
export { expect }

const read = (file: string) => (existsSync(file) ? readFileSync(file, 'utf8') : '')
const pathOf = (url: string) => { try { return new URL(url).pathname } catch { return url } }
/** route 里带 # 的，# 前后都要对：/admin/#/login 不是 /#/login。直接打开的文件，前面是这台机器的路径，不比。 */
const frontOf = (url: string) => (url.startsWith('file:') ? '/' : pathOf(url).replace(/\/index\.html$/, '/'))
const hashOf = (url: string) => { const text = url.split('#')[1]?.split('?')[0] ?? ''; return text.startsWith('/') ? text : `/${text}` }

function routeOf(route: string) {
  const parts = route.split('?')[0]!.split('/').filter(Boolean)
  const pattern = parts.map((part) => /^\[\[\.\.\..+\]\]$/.test(part) ? '(?:/.*)?' : /^\[\.\.\..+\]$/.test(part) ? '/.+' : /^(\[.+\]|:.+|\{.+\})$/.test(part) ? '/[^/]+' : '/' + part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('')
  return { loose: parts.filter((part) => /^[[:{]/.test(part)).length, pattern: new RegExp(`^${pattern}/?$`) }
}

/** 网址是哪一页：照 package/design/pages/P-xx.md 表头里的 route 对，[id]、:id 都认；写死的比带参数的优先。 */
function pageId(root: string, url: string) {
  const folder = path.join(root, 'package/design/pages')
  const pages = (existsSync(folder) ? readdirSync(folder) : []).filter((name) => name.endsWith('.md')).map((name) => {
    const text = read(path.join(folder, name))
    const field = (key: string) => new RegExp(`^${key}:\\s*(.*?)\\s*$`, 'm').exec(text)?.[1] ?? ''
    const [front = '', after] = field('route').split('#'), [one, two] = [routeOf(front), routeOf(after ?? '')]
    const fits = after === undefined ? one.pattern.test(pathOf(url)) : one.pattern.test(frontOf(url)) && two.pattern.test(hashOf(url))
    return { id: field('id'), fits: fits && !!field('route'), hash: after !== undefined, loose: one.loose + two.loose }
  })
  return pages.filter((one) => one.fits).sort((a, b) => Number(b.hash) - Number(a.hash) || a.loose - b.loose)[0]?.id
}

/** 等换过宽度的页面停下来：没有动画在跑，也不再改内容。最多等 1 秒，一直在动的页面照样查。 */
const settle = (page: Page) => page.evaluate(async () => {
  const until = Date.now() + 1000
  let last = Date.now()
  const watcher = new MutationObserver(() => { last = Date.now() })
  watcher.observe(document, { subtree: true, childList: true, attributes: true, characterData: true })
  const moving = () => document.getAnimations().some((a) => a.playState === 'running' && Number.isFinite(Number(a.effect?.getComputedTiming().endTime)))
  await document.fonts.ready
  // 机器忙时画面来得慢：等它真的画过两次，靠“滚到了没有”浮现的才来得及动
  await Promise.race([new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))), new Promise((resolve) => setTimeout(resolve, 500))])
  do await new Promise((resolve) => setTimeout(resolve, 30))
  while (Date.now() < until && (Date.now() - last < 90 || moving()))
  watcher.disconnect()
})

/** 现在开着的弹层：弹窗、菜单、下拉、气泡，浮在页面上面的那种。一直在那儿的导航菜单不算。
 *  first：记下来，换宽度以后拿它比，返回后来自己关掉的那几个。 */
const layers = (page: Page, first = false) => page.evaluate((first_) => {
  const kept = globalThis as unknown as { ordexaLayers?: Layer[]; ordexaNow?: Layer[] }
  const shown = (el: Element) => el.isConnected && el.checkVisibility({ visibilityProperty: true, opacityProperty: true })
  const said = (el: Element) => (el.getAttribute('aria-label') || document.getElementById(el.getAttribute('aria-labelledby') ?? '')?.textContent || (el as HTMLElement).innerText || '').replace(/\s+/g, ' ').trim().slice(0, 20)
  const float = (el: Element) => { for (let at: Element | null = el; at && at !== document.body; at = at.parentElement) if (at.matches(':modal, :popover-open') || /absolute|fixed/.test(getComputedStyle(at).position)) return at; return null }
  const now: Layer[] = []
  const add = (el: Element | null, blocks: (box: Element) => boolean, more: Partial<Layer> = {}) => {
    const box = el && shown(el) ? float(el) : null
    if (!el || !box || (more.trigger && box.contains(more.trigger)) || now.some((one) => one.box === box || one.box.contains(box) && one.modal)) return
    const label = said(el) || said(box), id = el.id && !/\d|:|«|_r_/.test(el.id) ? `#${el.id}` : '', role = el.getAttribute('role')
    now.push({ el, box, modal: false, ...more, blocks: blocks(box), label, name: el.tagName.toLowerCase() + (id || (role ? `[role=${role}]` : '')) })
  }
  for (const el of document.querySelectorAll('dialog:modal, [aria-modal=true]')) if (shown(el)) add(el, () => true, { modal: true })
  for (const trigger of document.querySelectorAll('[aria-expanded=true][aria-controls]')) for (const id of trigger.getAttribute('aria-controls')!.split(/\s+/)) add(document.getElementById(id), () => true, { trigger, triggerName: said(trigger) })
  for (const el of document.querySelectorAll('[popover]:popover-open:not([popover=manual]), .ant-select-dropdown, .ant-picker-dropdown, .ant-dropdown, .ant-popover')) add(el, () => true)
  for (const el of document.querySelectorAll('[role=menu], [role=listbox]')) {
    // 占满一边、旁边还有别的东西的，是一直在那儿的导航
    const box = shown(el) && float(el), size = box ? box.getBoundingClientRect() : null
    if (box && size!.height < innerHeight * 0.9 && size!.width < innerWidth * 0.9 && (box as HTMLElement).innerText.trim().length <= (el as HTMLElement).innerText.trim().length + 2) add(el, () => true)
  }
  // 提示条过几秒自己收起来，有的组件库也给它 role=dialog：放在 aria-live 里的不算弹层
  for (const el of document.querySelectorAll('dialog[open], [role=dialog], [role=alertdialog]')) if (!el.closest('[aria-live=polite], [aria-live=assertive], [role=status], [role=alert], [role=log]')) add(el, () => false)
  kept.ordexaNow = now
  if (first_) kept.ordexaLayers = now
  const old = kept.ordexaLayers ?? []
  return old.filter((one) => !shown(one.el) && !now.some((other) => !old.includes(other) && !old.some((o) => o.box === other.box))).map((one) => {
    const button = !one.trigger || shown(one.trigger) || [...document.querySelectorAll('[aria-expanded]')].some((el) => shown(el) && said(el) === one.triggerName)
    return { element: one.name, text: one.label, button }
  })
  type Layer = { el: Element; box: Element; modal: boolean; blocks: boolean; name: string; label: string; trigger?: Element; triggerName?: string }
}, first)

/** 里面自己滚、又够大的那几块：外壳占满窗口、main 自己滚的后台，长弹窗里滚的那一段。弹窗开着时只看弹窗里的。 */
const inner = (page: Page) => page.evaluate(() => {
  const kept = globalThis as unknown as { ordexaNow?: { modal: boolean; blocks: boolean; box: Element }[]; ordexaParts?: Element[] }
  const layers = kept.ordexaNow ?? [], modal = layers.filter((one) => one.modal), busy = layers.some((one) => one.blocks)
  const body = getComputedStyle(document.documentElement).overflowY === 'visible' ? [] : [document.body]
  kept.ordexaParts = [...body, ...document.querySelectorAll('body *')].filter((el) => el.scrollHeight > el.clientHeight + 1 && el.clientHeight >= innerHeight * 0.4 && el.tagName !== 'TEXTAREA' && /auto|scroll/.test(getComputedStyle(el).overflowY)
    && el.checkVisibility({ visibilityProperty: true }) && (!busy || modal.some((one) => one.box.contains(el)))).slice(0, 4)
  return Math.max(0, ...kept.ordexaParts.map((el) => el.scrollHeight - el.clientHeight)) // 还有多高没露出来
})

/** 从头滚到底，再回到原来的地方：滚到才浮现的内容、滚到才下载的图，这样才看得见、查得到。一块最多 40 屏。
 *  弹窗、菜单开着时不滚后面的页面，滚了它们会收起来，说一句没滚。滚走又收起来的，由 pin 定在看得见的样子。 */
const sweep = (page: Page) => page.evaluate(async () => {
  const kept = globalThis as unknown as { ordexaNow?: { blocks: boolean; name: string; label: string }[]; ordexaSeen?: Seen; ordexaParts?: Element[] }
  type Look = { at: Element; opacity: string; transform: string; translate: string; scale: string; filter: string }
  type Seen = { looks: Map<Element, Look[]>; gone: Map<Element, string> }
  const seen: Seen = kept.ordexaSeen = { looks: new Map(), gone: new Map() }
  const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))
  const shown = (el: Element) => el.checkVisibility({ visibilityProperty: true, opacityProperty: true })
  const bit = (el: Element) => !/^(SCRIPT|STYLE|TEMPLATE|NOSCRIPT)$/.test(el.tagName) && (/^(IMG|svg|VIDEO|CANVAS|INPUT|SELECT|TEXTAREA)$/.test(el.tagName) || [...el.childNodes].some((node) => node.nodeType === 3 && node.textContent!.trim()))
  const bits = (root: Element) => [root, ...root.querySelectorAll('*')].filter(bit)
  const near = (el: Element) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.bottom > 0 && r.right > 0 && r.top < innerHeight && r.left < innerWidth }
  const all = bits(document.body), hidden = new Set<Element>(), veils = new Map<Element, Element[]>()
  const chain = (el: Element) => { const out: Element[] = []; for (let at: Element | null = el; at && at !== document.body; at = at.parentElement) out.push(at); return out }
  /** 把现在看不见的记进来，连同是哪几层把它藏起来的。返回新记了几个。 */
  const note = () => all.filter((el) => !hidden.has(el) && el.isConnected && !shown(el)).map((el) => {
    hidden.add(el)
    veils.set(el, chain(el).filter((at) => { const s = getComputedStyle(at); return Number(s.opacity) === 0 || s.visibility !== 'visible' }))
  }).length
  const look = (at: Element): Look => { const { opacity, transform, translate, scale, filter } = getComputedStyle(at); return { at, opacity, transform, translate, scale, filter } }
  const drawn = () => Promise.race([new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))), wait(500)])
  const moving = () => document.getAnimations().some((a) => a.playState === 'running' && Number.isFinite(Number(a.effect?.getComputedTiming().endTime)))
  /** 正在淡出的，等它淡完。 */
  const still = async () => {
    await drawn()
    const until = Date.now() + 1000
    do await wait(50)
    while (Date.now() < until && moving())
    return true
  }
  const waited = new Map<Element, number>()
  const visit = async () => {
    await drawn()
    await wait(50)
    // 就在眼前、还藏着的，可能正要浮现：等它一会儿，一样东西最多等三次
    const about = [...hidden].filter((el) => !seen.looks.has(el) && el.isConnected && (waited.get(el) ?? 0) < 3 && near(el))
    for (const el of about) waited.set(el, (waited.get(el) ?? 0) + 1)
    for (const until = Date.now() + 300; Date.now() < until && about.some((el) => !shown(el));) await wait(30)
    const fresh = [...hidden].filter((el) => !seen.looks.has(el) && el.isConnected && shown(el) && near(el))
    if (!fresh.length) return
    const read = () => fresh.map((el) => veils.get(el)!.map(look))
    const until = Date.now() + 1500
    let last = read()
    for (let same = 0; same < 2 && Date.now() < until;) { await drawn(); await wait(30); const next = read(); same = !moving() && next.every((row, i) => row.every((one, j) => Object.keys(one).every((key) => one[key as 'at'] === last[i]![j]![key as 'at']))) ? same + 1 : 0; last = next }
    fresh.forEach((el, i) => { if (shown(el)) seen.looks.set(el, last[i]!) })
  }
  const watcher = new MutationObserver((rows) => { for (const row of rows) for (const node of row.addedNodes) if (node instanceof Element) for (const el of bits(node)) if (el.isConnected && shown(el) && el.textContent!.trim()) seen.gone.set(el, el.textContent!.trim()) })
  watcher.observe(document.body, { subtree: true, childList: true })
  const long = document.documentElement.scrollHeight > innerHeight + 1, busy = kept.ordexaNow?.find((one) => one.blocks)
  note()
  // 扫完再看：开头还看得见、扫完没了的，是它收起来晚了一步，再扫一遍
  for (let round = 0; round === 0 || (round < 2 && await still() && note()); round += 1) for (const part of [...(long && !busy ? [document.documentElement] : []), ...(kept.ordexaParts ?? [])]) {
    const whole = part === document.documentElement, [x, y] = whole ? [scrollX, scrollY] : [part.scrollLeft, part.scrollTop]
    const go = (left: number, top: number) => (whole ? window : part).scrollTo({ left, top, behavior: 'instant' })
    const step = whole ? innerHeight : part.clientHeight
    for (let screen = 0; screen < 40 && screen * step < part.scrollHeight; screen += 1) { go(0, screen * step); await visit() }
    go(x!, y!)
  }
  await still()
  const until = Date.now() + 1000
  while (Date.now() < until && [...document.images].some((image) => !image.complete)) await wait(30)
  watcher.disconnect()
  return long && busy ? [{ element: busy.name, text: busy.label, why: '它开着，这一页没滚到底：后面滚到才出现的没查。要查就关着它再查一次' }] : []
})

/** 滚到时看见过、滚走又收起来的，定在看见时的样子，查完由 unpin 拿掉。定不住的说一句：轮换的、固定在窗口上的、已经从页面上拿掉的。 */
const pin = (page: Page) => page.evaluate(() => {
  type Look = { at: Element; opacity: string; transform: string; translate: string; scale: string; filter: string }
  const kept = globalThis as unknown as { ordexaSeen: { looks: Map<Element, Look[]>; gone: Map<Element, string> }; ordexaSheet?: CSSStyleSheet }
  const shown = (el: Element) => el.checkVisibility({ visibilityProperty: true, opacityProperty: true })
  const over = (a: DOMRect, b: DOMRect) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 4 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 4
  const rules: string[] = [], lost: string[] = [], all = new Set<Element>()
  const looks = [...kept.ordexaSeen.looks] // 现在还看得见的也定住：机器忙时，它可能晚一会儿才收起来
  const text = (el: Element) => (el.getAttribute('aria-label') || el.getAttribute('alt') || el.textContent || el.tagName).replace(/\s+/g, ' ').trim()
  for (const [el, rows] of looks) {
    const loose = !el.isConnected || !el.checkVisibility() || rows.some(({ at }) => {
      const { position } = getComputedStyle(at), box = at.getBoundingClientRect()
      return /absolute|fixed|sticky/.test(position) || [...(at.parentElement?.children ?? [])].some((other) => other !== at && shown(other) && over(box, other.getBoundingClientRect()))
    })
    if (loose) { if (el.isConnected && shown(el)) continue; if (el.isConnected) lost.push(text(el)); else kept.ordexaSeen.gone.set(el, text(el)); continue }
    for (const { at, ...style } of rows) {
      if (all.has(at)) continue
      all.add(at)
      at.setAttribute('data-ordexa-seen', String(all.size))
      rules.push(`[data-ordexa-seen="${all.size}"]{visibility:visible!important;transition:none!important;${Object.entries(style).map(([key, value]) => `${key}:${value}!important`).join(';')}}`)
    }
  }
  if (rules.length) {
    kept.ordexaSheet = new CSSStyleSheet()
    kept.ordexaSheet.replaceSync(rules.join('\n'))
    document.adoptedStyleSheets = [...document.adoptedStyleSheets, kept.ordexaSheet]
  }
  lost.push(...looks.filter(([el]) => el.isConnected && !shown(el)).map(([el]) => text(el)))
  const here = document.body.innerText.replace(/\s+/g, ' ')
  lost.push(...[...kept.ordexaSeen.gone].filter(([el, was]) => !el.isConnected && was && !here.includes(was.replace(/\s+/g, ' '))).map(([, was]) => was))
  const rest = [...new Set(lost.filter(Boolean))]
  return rest.length ? [{ element: '页面', text: rest[0]!.slice(0, 40), why: `滚到才出现，滚走又没了，没有查到${rest.length > 1 ? `（这样的有 ${rest.length} 处）` : ''}：要查就在测试里滚到那里，断言看到了它` }] : []
})
const unpin = (page: Page) => page.evaluate(() => {
  const kept = globalThis as unknown as { ordexaSheet?: CSSStyleSheet }
  document.adoptedStyleSheets = document.adoptedStyleSheets.filter((one) => one !== kept.ordexaSheet)
  for (const el of document.querySelectorAll('[data-ordexa-seen]')) el.removeAttribute('data-ordexa-seen')
})

/** 看得见的输入框里现在填着什么。密码也只在内存里比，不写进附件。 */
const filled = (page: Page) => page.evaluate(() => {
  const out: { name: string; kind: string; value: string }[] = []
  for (const el of document.querySelectorAll<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>('input, select, textarea')) {
    if (/^(hidden|button|submit|reset|image|file)$/.test(el.type) || !el.checkVisibility({ visibilityProperty: true })) continue
    const tick = el.type === 'checkbox' || el.type === 'radio'
    const label = (el.getAttribute('aria-label') ?? el.labels?.[0]?.textContent ?? el.getAttribute('placeholder') ?? '').trim()
    const name = [el.name || label || el.id, tick ? el.value : ''].filter(Boolean).join('=')
    if (name) out.push({ name, kind: tick ? 'tick' : el.tagName === 'SELECT' ? 'select' : 'text', value: tick ? String((el as HTMLInputElement).checked) : el.value })
  }
  return out
})

/** 换宽度之前填过的，现在同名的框还在，却都不是那个值了，就是丢了。整个框不在了，可能是收进了抽屉，不算。 */
function lost(before: Awaited<ReturnType<typeof filled>>, now: typeof before, width: string): Finding[] {
  return before.filter((one) => one.value && one.value !== 'false').flatMap((one) => {
    const same = now.filter((other) => other.name === one.name && other.kind === one.kind)
    const gone = same.length > 0 && same.every((other) => (one.kind === 'text' ? other.value === '' : other.value !== one.value))
    return gone ? [{ rule: 'lost-input', width, element: one.name, text: '', why: '换了宽度，填过的内容没了：手机和桌面要用同一份数据', count: 1 }] : []
  })
}

/** 自定义导航栏的页面，哪些被胶囊、刘海挡住。小程序的浏览器替身才有 preview；别的页面没有它，不查。 */
const covered = (page: Page, width: number) => page.evaluate((w) => (globalThis as unknown as { preview?: { covered?(width: number): Finding[] } }).preview?.covered?.(w) ?? [], width)

/** 现在这一页打开时服务器回的状态码。前端换到了别的网址的，不是这一页的，算 0；fresh 是这次打开以后第一次问。 */
async function statusOf(page: Page, log: Log) {
  const got = await page.evaluate(() => {
    const entry = performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming | undefined
    return { status: entry?.responseStatus ?? 0, url: entry?.name ?? '', opened: performance.timeOrigin }
  })
  const fresh = log.judged !== got.opened
  log.judged = got.opened
  return { status: pathOf(got.url) === pathOf(page.url()) ? got.status : 0, fresh }
}

/** '409 /api/requests'：状态码和路径，不看问号后面；路径里的 * 代表一段。断掉的请求写 '断了 /api/x'。 */
function declared(fails: string[], one: Failed) {
  return fails.find((item) => {
    const [status = '', where = ''] = item.trim().split(/\s+/)
    const pattern = where.split('*').map((part) => part.replace(/[.+?^${}()|[\]\\]/g, '\\$&')).join('[^/]+')
    return one.what.startsWith(status) && status !== '' && new RegExp(`^${pattern}$`).test(pathOf(one.url))
  })
}

const today = () => { const d = new Date(); return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map((n) => String(n).padStart(2, '0')).join('-') }

/** 负责人批过的例外：没到期的，从 stop 挪到 note；到期了、写得不全的，不算数，并说一句。 */
function forgive(result: Result, excepts: Except[], id: string | undefined, state: string): Result {
  const mine = excepts.filter((one) => (!one.page || one.page === id) && (!one.state || one.state === state))
  const good = (one: Except) => /^\d{4}-\d{2}-\d{2}$/.test(one.until ?? '') && !!one.by && today() < one.until!
  const stop: Finding[] = [], note = [...result.note]
  for (const finding of result.stop) {
    const rows = mine.filter((one) => one.rule === finding.rule), ok = rows.find(good)
    if (ok) note.push({ ...finding, why: `${finding.why}（例外到 ${ok.until}，${ok.by}）` })
    else {
      const why = rows.map((one) => (one.by && one.until ? `例外 ${one.until} 到期了，重新拦` : '例外没写 by 或 until，不算数')).join('；')
      stop.push(why ? { ...finding, why: `${finding.why}（${why}）` } : finding)
    }
  }
  return { stop, note }
}

/** 一条一行；同一个元素在几种宽度下的同一个毛病合成一行。 */
function tell(findings: Finding[]) {
  const rows = new Map<string, Finding & { widths: (number | string)[] }>()
  for (const one of findings) {
    const key = [one.rule, one.element, one.width ? '' : one.text, one.why.replace(/\d+/g, '0')].join('|')
    const seen = rows.get(key)
    if (seen) seen.widths.push(...(one.width ? [one.width] : []))
    else rows.set(key, { ...one, widths: one.width ? [one.width] : [] })
  }
  return [...rows.values()].map((one) => `- [${one.rule}]${one.widths.length ? ` ${one.widths.join('、')} 宽` : ''} ${one.element}${one.text ? `“${one.text}”` : ''}：${one.why}${one.count > 1 ? `（同样的有 ${one.count} 处）` : ''}`)
}

/**
 * 走到一个状态、断言看到了它，就在原地调用。state 和 acceptance.json 里这条行为的 states 一字不差。
 * role：现在是谁在看。fails：这个状态本来就该失败的请求，例如 ['409 /api/requests']；本来就是 404、403 的页，写页面自己的 ['404 /works/no-such']；“服务出错”那个状态本来就回 500 的一样写，它会记一条提醒，请评审看这一页。
 * reopen：有的弹层窗口一变宽窄就自己关，关了就调用它再打开。
 * 附件：rules（每种尺寸各查到什么）和 shot-390 这样的截图，一种尺寸一张。查完把窗口宽度还原。
 */
export async function checkState(page: Page, testInfo: TestInfo, state: string, { role = '', fails = [], reopen }: { role?: string; fails?: string[]; reopen?: () => Promise<unknown> } = {}) {
  const log = logs.get(page)
  if (!log) throw new Error(`“${state}”：这个页面没有被记着，控制台报错和失败的请求会漏掉。测试文件里改成 import { test, expect, checkState } from '../support/page'；自己开的第二个页面，打开网址之前先调用 watch(page)`)
  if (testInfo.timeout) testInfo.setTimeout(testInfo.timeout + 25_000) // 每查一个状态要几秒，不占测试自己的时间

  const root = rootOf(testInfo), sizes = sizesOf(testInfo).map(sizeOf)
  const narrow = sizes.reduce((a, b) => (b.view.width < a.view.width ? b : a))
  const plain = sizes.filter((size) => !size.zoomed).map((size) => size.view.width) // 主内容在不在第一屏，只在最窄和最宽的看，放大过的不算
  const source = read(path.join(root, 'package/tool/page_rules.js'))
  if (!source) throw new Error('找不到 package/tool/page_rules.js：它随包一起来，把 package/ 放回项目根目录')
  let rules: Rules = {}
  try { rules = JSON.parse(read(path.join(root, 'package/design/rules.json')) || '{}') as Rules } catch (error) { throw new Error(`package/design/rules.json 读不出来：${(error as Error).message}`) }
  const { words = [], formats = {}, except = [] } = rules
  const id = pageId(root, page.url())
  const check = (width: number, zoomed = false, ends = zoomed || !plain.length ? [] : [Math.min(...plain), Math.max(...plain)]) => page.evaluate(`(${source}\n)(${JSON.stringify({ width, zoomed, words, formats, ends })})`) as Promise<Result>

  const usual = page.viewportSize() ?? (await page.evaluate(() => ({ width: innerWidth, height: innerHeight })))
  const scroll = await page.evaluate(() => [scrollX, scrollY] as const)
  const widths: Record<string, Result> = {}
  const whole: Result = { stop: [], note: [] }
  const broken: unknown[] = [] // axe 不过也接着查完，一次全说出来
  const scan = async () => {
    log.inAxe = true
    try { await expectNoA11yViolations(page, testInfo, state, { status: status.fresh ? status.status : 0, expected: !!ownFail }) } catch (error) { broken.push(error) }
    log.inAxe = false
  }

  /** 里面自己滚的页面，把窗口拉高到里面全露出来：查得到，也截得到。没有这样的就不动。 */
  const stretch = async (view: { width: number; height: number }) => {
    let height = view.height
    for (let turn = 0; turn < 3; turn += 1) {
      const more = await inner(page)
      if (!more || height >= 12_000) break
      height = Math.min(12_000, height + more)
      await page.setViewportSize({ width: view.width, height })
      await settle(page)
    }
    if (height > view.height && (await inner(page))) unseen.push({ element: '页面', text: '', why: `里面自己滚的那一块太长，只查了前 ${height} 高` })
    return height > view.height
  }

  const status = await statusOf(page, log) // 同一次打开看第二遍，它要么声明过，要么原地变好了，不再问
  const ownFail = status.status >= 400 ? declared(fails, { what: String(status.status), url: page.url(), duringAxe: false }) : undefined // 本来就该是 404、500 的页
  const unseen: Omit<Finding, 'rule' | 'count'>[] = []
  const look = async () => {
    await settle(page)
    await layers(page)
    await inner(page)
    unseen.splice(0, Infinity, ...(await sweep(page)))
    await settle(page)
    unseen.push(...(await pin(page)))
  }
  await settle(page)
  await layers(page, true)
  await look()
  const before = await filled(page)
  // 焦点只在原来的宽度算数：我们来回换宽度，可能会把它弄丢
  const focusLost = (await check(usual.width)).stop.some((one) => one.rule === 'dialog-focus')
  let told_: string[] = [] // 已经说过关了的弹层，后面几种宽度不再说
  try {
    await scan()
    for (const size of sizes) {
      await unpin(page)
      await page.setViewportSize(size.view)
      await look()
      if (reopen && (await layers(page)).length) {
        await unpin(page)
        await reopen()
        await look()
      }
      const closed = await layers(page)
      const result = await check(size.view.width, size.zoomed)
      const deep = await stretch(size.view)
      if (deep) { // 里面自己滚的：窗口拉高到全露出来，再查一遍，合在一起
        const more = await check(size.view.width, size.zoomed, [])
        const had = (rows: Finding[]) => (one: Finding) => !rows.some((row) => row.rule === one.rule && row.element === one.element && row.text === one.text)
        result.stop.push(...more.stop.filter(had(result.stop)))
        result.note.push(...more.note.filter(had(result.note)))
      }
      result.note.push(...unseen.map((one) => ({ ...one, rule: 'unseen', count: 1 })))
      for (const { button, ...one } of closed.filter((row) => !told_.includes(row.element + row.text))) {
        if (button) result.stop.push({ rule: 'closed', ...one, why: '换到这种宽度，开着的它自己关了，这种和后面几种宽度查的都是关着的页面。让它换了宽度还开着；是组件库自己这样的，给 checkState 传 reopen，写怎么再打开它', count: 1 })
        else result.note.push({ rule: 'closed', ...one, why: '这种宽度没有它，连打开它的按钮也没有，查的是关着的页面', count: 1 })
      }
      told_ = closed.map((row) => row.element + row.text)
      for (const one of [...result.stop, ...result.note]) one.width = size.name
      if (!focusLost) {
        result.note.push(...result.stop.filter((one) => one.rule === 'dialog-focus').map((one) => ({ ...one, why: `${one.why}（换宽度之后才这样）` })))
        result.stop = result.stop.filter((one) => one.rule !== 'dialog-focus')
      }
      result.stop.push(...lost(before, await filled(page), size.name))
      result.stop.push(...(await covered(page, size.view.width)).map((one) => ({ ...one, width: size.name })))
      widths[size.name] = forgive(result, except, id, state)
      if (size === narrow && usual.width !== size.view.width) await scan() // 最窄时才出现的菜单按钮，只有这时扫得到
      await testInfo.attach(`shot-${size.name}`, { body: await shot(page, size.view.width), contentType: 'image/jpeg' })
    }
  } finally {
    await unpin(page)
    await page.setViewportSize(usual)
    await settle(page)
    await page.evaluate(([x, y]) => scrollTo(x, y), scroll)
  }
  const back = lost(before, await filled(page), String(usual.width))
  if (!Object.values(widths).some((one) => one.stop.some((f) => f.rule === 'lost-input'))) whole.stop.push(...back)

  if (ownFail && status.status >= 500) whole.note.push({ rule: 'server-error', element: pathOf(page.url()), text: '', why: `按 ${status.status} 扫的：看截图，要是设计里的出错页，不是框架自带的那张`, count: 1 })
  // 从上一次 checkState 到现在记下的
  const requests = log.requests.splice(0).filter((one) => pathOf(one.url) !== '/favicon.ico')
  const errors = log.console.splice(0).filter((one) => !(one.what.startsWith('Failed to load resource') && (requests.some((r) => r.url === one.url) || pathOf(one.url) === '/favicon.ico')))
  const used = new Set([ownFail, ...requests.map((one) => declared(fails, one))])
  const failed = requests.filter((one) => !declared(fails, one))
  // axe 自己会去取外站的样式表，它引起的报错不算页面的
  for (const one of failed) (one.duringAxe ? whole.note : whole.stop).push({ rule: 'requests', element: pathOf(one.url), text: '', why: `请求失败 ${one.what}；本来就该失败的，写进 fails: ['${one.what.slice(0, one.what.startsWith('断') ? 2 : 3)} ${pathOf(one.url)}']`, count: 1 })
  for (const one of errors) (one.duringAxe ? whole.note : whole.stop).push({ rule: 'console', element: '控制台', text: one.what.replace(/net::/g, '').split('\n')[0]!.slice(0, 200), why: '控制台报错', count: 1 })
  for (const one of fails) if (!used.has(one)) whole.note.push({ rule: 'requests', element: one, text: '', why: '写在 fails 里，可是没有发生', count: 1 })
  const rest = forgive(whole, except, id, state)
  const cleaned = (rows: Failed[]) => rows.map((one) => ({ what: one.what, url: one.url }))
  const body = { state, role, url: page.url(), page: id ?? null, widths, stop: rest.stop, note: rest.note, console: cleaned(errors), requests: cleaned(failed) }
  await testInfo.attach('rules', { body: JSON.stringify(body), contentType: 'application/json' })

  const told = tell([...Object.values(widths).flatMap((one) => one.stop), ...rest.stop])
  const axe = [...new Set(broken.map(axeLine))]
  expect([...axe, ...told].length, [`“${state}”有 ${axe.length + told.length} 处要改：`, ...axe, ...told].join('\n')).toBe(0)
}

/** expectNoA11yViolations 的失败信息收成一行：第一行说的话，加上违规各是什么、在哪。 */
function axeLine(error: unknown) {
  const text = stripVTControlCharacters(String((error as Error).message ?? error))
  const found = [...text.matchAll(/^\+\s+"(.*)",$/gm)].map((match) => match[1])
  return `- [axe] ${text.split('\n')[0]}${found.length ? `：${found.join('；')}` : ''}`
}

/** 整页都截进去，太长的只截上面一段；弹窗、菜单开着时只截窗口。 */
async function shot(page: Page, width: number) {
  const height = await page.evaluate(() => ((globalThis as unknown as { ordexaNow?: { blocks: boolean }[] }).ordexaNow?.some((one) => one.blocks) ? 0 : document.documentElement.scrollHeight))
  const window = page.viewportSize()!.height
  const full = height > window || window > 4000 ? { fullPage: height > window, clip: { x: 0, y: 0, width, height: Math.min(Math.max(height, window), 4000) } } : {}
  return page.screenshot({ type: 'jpeg', quality: 70, scale: 'css', ...full })
}
