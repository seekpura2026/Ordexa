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
  const faces = JSON.parse(read(path.join(root, 'package/surfaces.json')) || 'null') as Face[] | null
  if (!faces) return ''
  const { test: layers = {} } = JSON.parse(read(path.join(root, 'package/commands.json')) || '{}') as { test?: Record<string, { kind?: string; files?: string[] }> }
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
type Log = { console: Failed[]; requests: Failed[]; inAxe: boolean; judged: number; at: string }
type Except = { rule: string; page?: string; state?: string; why?: string; by?: string; until?: string }
type Options = { role?: string; fails?: string[]; reopen?: () => Promise<unknown> }
type Rules = { words?: { no: string; use?: string }[]; formats?: { date?: string[]; money?: string[] }; except?: Except[] }

const logs = new WeakMap<Page, Log>()

/** 记下这个页面的控制台报错、页面异常和失败的请求。自己开的第二个页面，打开网址之前先调用它。 */
export function watch(page: Page): Page {
  if (logs.has(page)) return page
  const log: Log = { console: [], requests: [], inAxe: false, judged: 0, at: '' }
  logs.set(page, log)
  page.on('console', (message) => { if (message.type() === 'error' && !message.text().startsWith('[Report Only]')) log.console.push({ what: message.text(), url: message.location().url, duringAxe: log.inAxe }) })
  page.on('pageerror', (error) => log.console.push({ what: String(error), url: '', duringAxe: log.inAxe }))
  page.on('response', (response) => { if (response.status() >= 400) log.requests.push({ what: String(response.status()), url: response.url(), duringAxe: log.inAxe }) })
  page.on('requestfailed', (request) => {
    const why = request.failure()?.errorText ?? ''
    // 换页时没下完的请求会被浏览器取消，不是坏了
    if (!why.includes('ERR_ABORTED')) log.requests.push({ what: `断了（${why.replace('net::', '')}）`, url: request.url(), duringAxe: log.inAxe })
  })
  return page
}

export const test = base.extend({ page: async ({ page }, use) => { await use(watch(page)) } })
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
  do await new Promise((resolve) => setTimeout(resolve, 30))
  while (Date.now() < until && (Date.now() - last < 90 || moving()))
  watcher.disconnect()
})

type Layer = { el: Element; box: Element; element: string; text: string; shown: () => boolean; same: () => boolean }

/** 现在开着的弹层：弹窗、菜单、下拉、气泡，浮在页面上面的那种。只看，不碰。
 *  占满窗口一整边的是导航、提示条，不算；导航、页头、侧栏里的菜单多半一直在那儿（antd 的 Menu 就是 role=menu），也不算，从里面弹出来的小菜单宁可漏掉；放在 aria-live 里的是过几秒自己收起来的提示，也不算。 */
const layers = (page: Page) => page.evaluateHandle(() => {
  const out: Layer[] = [], inside = ':is(main, article, dialog, [role=dialog]) *' // 正文、弹窗里自己的 header 不是页头，菜单照样算弹层
  const BARS = `nav, [role=navigation], :is(header, [role=banner], aside, [role=complementary]):not(${inside})`
  const chain = (el: Element | null): Element[] => (el && el !== document.body ? [el, ...chain(el.parentElement)] : [])
  const marks = (el: Element) => chain(el).map((at) => (at.cloneNode() as Element).outerHTML + at.matches(':popover-open')).join('')
  const edge = (r: DOMRect) => (r.height > innerHeight * 0.8 && (r.left <= 1 || r.right >= innerWidth - 1)) || (r.width > innerWidth * 0.9 && (r.top <= 1 || r.bottom >= innerHeight - 1))
  const add = (el: Element, box?: Element) => {
    const shown = () => el.isConnected && el.checkVisibility({ visibilityProperty: true, opacityProperty: true })
    if (!box || !shown() || el.closest('[aria-live=polite], [aria-live=assertive], [role=status], [role=alert], [role=log]') || out.some((one) => box.contains(one.el))) return
    const id = el.id && !/\d|:|«|_r_/.test(el.id) ? `#${el.id}` : '', role = el.getAttribute('role'), was = marks(el)
    const said = el.getAttribute('aria-label') || document.getElementById(el.getAttribute('aria-labelledby') ?? '')?.textContent || (el as HTMLElement).innerText || ''
    out.push({ el, box, element: el.tagName.toLowerCase() + (id || (role ? `[role=${role}]` : '')), text: said.replace(/\s+/g, ' ').trim().slice(0, 20), shown, same: () => el.isConnected && marks(el) === was })
  }
  for (const el of document.querySelectorAll(':modal, :popover-open:not([popover=manual]), [aria-modal=true]')) add(el, el)
  for (const el of document.querySelectorAll('dialog, [role=dialog], [role=alertdialog], [role=menu], [role=listbox], .ant-select-dropdown, .ant-picker-dropdown, .ant-dropdown, .ant-popover')) {
    if (el.matches('[role=menu]') && el.closest(BARS)) continue
    const box = chain(el).find((at) => /absolute|fixed/.test(getComputedStyle(at).position))
    if (box && !edge(box.getBoundingClientRect())) add(el, box)
  }
  return out
})
type Layers = Awaited<ReturnType<typeof layers>>

/** 原来开着、现在没了的弹层；换个地方重画了一个的不算。styled：谁也没去关它，是这种宽度的样式把它藏起来了。 */
const gone = (page: Page, first: Layers, now: Layers) => page.evaluate(([old, open]) => {
  const fresh = open!.filter((one) => !old!.some((was) => was.el === one.el)).length
  return old!.filter((one) => !one.shown()).slice(fresh).map((one) => ({ element: one.element, text: one.text, styled: one.same() }))
}, [first, now])

/** 原来的宽度看得见的字，一块一块记着。换一种宽度就叫一次 seen，还看得见的划掉；left 说剩下的：哪种宽度都没再看见，就是没查。
 *  弹层里的由 closed 说；过几秒自己收起来的提示不算。 */
const shownNow = (page: Page, first: Layers) => page.evaluateHandle((open) => {
  const shown = (el: Element) => el.isConnected && el.checkVisibility({ visibilityProperty: true, opacityProperty: true }), flat = (text: string) => text.replace(/\s+/g, ' ').trim()
  const rest = new Map<Element, string>()
  for (const el of document.querySelectorAll('body *')) {
    const text = flat([...el.childNodes].map((node) => (node.nodeType === 3 ? node.textContent : '')).join(''))
    if (text && shown(el) && !open.some((one) => one.box.contains(el)) && !el.closest('[aria-live=polite], [aria-live=assertive], [role=status], [role=alert], [role=log]')) rest.set(el, text)
  }
  return {
    seen: () => { const here = flat(document.body.innerText); for (const [el, text] of rest) if (shown(el) || here.includes(text)) rest.delete(el) },
    left: (): Finding[] => (rest.size ? [{ rule: 'unseen', element: '页面', text: [...rest.values()][0]!.slice(0, 40), why: `原来看得见的这块，换了宽度就没了，没查${rest.size > 1 ? `（这样的有 ${rest.size} 处）` : ''}`, count: 1 }] : []),
  }
}, first)

/** 把整页从头滚到底，再回到原来的地方：滚到才浮现的内容、滚到才下载的图，这样才看得见、查得到。最多 40 屏。
 *  弹层开着时不滚，滚了它们会收起来。返回一个函数：叫它，说整页里有什么没查到。里面自己滚的框由 page_rules.js 说。 */
const sweep = (page: Page, open: Layers) => page.evaluateHandle(async ([layer]) => {
  const say = (element: string, text: string, why: string): Finding[] => [{ rule: 'unseen', element, text, why, count: 1 }]
  if (document.documentElement.scrollHeight <= innerHeight + 1) return () => []
  if (layer) return () => say(layer.element, layer.text, '它开着，这一页没滚到底：后面滚到才出现的没查。要查就关着它再查一次')
  const seen = new Map<Element, string>(), [x, y] = [scrollX, scrollY]
  const shown = (el: Element) => el.checkVisibility({ visibilityProperty: true, opacityProperty: true }), flat = (text: string) => text.replace(/\s+/g, ' ').trim()
  const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))
  const go = async (left: number, top: number) => { // 每屏停到画过一次。我们的观察器排在页面自己的后面：它回话了，靠“滚到了没有”浮现的就都动了
    scrollTo({ left, top, behavior: 'instant' })
    await Promise.race([new Promise((done) => { const eye = new IntersectionObserver(() => { eye.disconnect(); done(0) }); eye.observe(document.documentElement) }), wait(500)])
    await wait(0)
  }
  for (let screen = 0; screen < 40 && screen * innerHeight < document.documentElement.scrollHeight; screen += 1) {
    await go(0, screen * innerHeight)
    if ((screen + 1) * innerHeight >= document.documentElement.scrollHeight) await wait(120) // 到底了：滚到底才接着加载的，给它一点时间
    const rising = document.getAnimations().map((one) => (one.effect as KeyframeEffect | null)?.target) // 正在浮现的，刚开头还是透明的；浮现得慢的，下一屏时再看它一眼
    for (const el of document.querySelectorAll('body *')) {
      const r = el.getBoundingClientRect(), here = r.bottom > -innerHeight && r.top < innerHeight && r.width > 0 && !seen.has(el)
      const text = here ? flat([...el.childNodes].map((node) => (node.nodeType === 3 ? node.textContent : '')).join('')) : ''
      if (text && (shown(el) || rising.some((at) => at?.contains(el)))) seen.set(el, text)
    }
  }
  for (const until = Date.now() + 1000; Date.now() < until && [...document.images].some((image) => !image.complete);) await wait(30)
  await go(x, y)
  return () => {
    const here = flat(document.body.innerText)
    const lost = [...new Set([...seen].filter(([el, text]) => (el.isConnected ? !shown(el) : !here.includes(text))).map(([, text]) => text))]
    return lost.length ? say('页面', lost[0]!.slice(0, 40), `滚走又收起来了，没查${lost.length > 1 ? `（这样的有 ${lost.length} 处）` : ''}；要查就在测试里滚到那里、断言看到它，再调一次`) : []
  }
}, open)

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
  const got = await page.evaluate(() => ({ entry: performance.getEntriesByType('navigation')[0]?.toJSON() as { responseStatus?: number; name: string } | undefined, opened: performance.timeOrigin }))
  const fresh = log.judged !== got.opened
  log.judged = got.opened
  return { status: got.entry && pathOf(got.entry.name) === pathOf(page.url()) ? got.entry.responseStatus ?? 0 : 0, fresh }
}

/** '409 /api/requests'：状态码和路径，不看问号后面；路径里的 * 代表一段。断掉的请求写 '断了 /api/x'。 */
function declared(fails: string[], one: Failed) {
  return fails.find((item) => {
    const [status = '', where = ''] = item.trim().split(/\s+/)
    const pattern = where.split('*').map((part) => part.replace(/[.+?^${}()|[\]\\]/g, '\\$&')).join('[^/]+')
    return one.what.startsWith(status) && status !== '' && new RegExp(`^${pattern}$`).test(pathOf(one.url))
  })
}

/** 负责人批过的例外：没到期的，从 stop 挪到 note；到期了、写得不全的，不算数，并说一句。 */
function forgive(result: Result, excepts: Except[], id: string | undefined, state: string): Result {
  const mine = excepts.filter((one) => (!one.page || one.page === id) && (!one.state || one.state === state))
  const d = new Date(), today = [d.getFullYear(), d.getMonth() + 1, d.getDate()].map((n) => String(n).padStart(2, '0')).join('-')
  const good = (one: Except) => /^\d{4}-\d{2}-\d{2}$/.test(one.until ?? '') && !!one.by && today < one.until!
  const stop: Finding[] = [], note = [...result.note]
  for (const finding of result.stop) {
    const rows = mine.filter((one) => one.rule === finding.rule), ok = rows.find(good)
    const why = ok ? `例外到 ${ok.until}，${ok.by}` : rows.map((one) => (one.by && one.until ? `例外 ${one.until} 到期了，重新拦` : '例外没写 by 或 until，不算数')).join('；')
    ;(ok ? note : stop).push(why ? { ...finding, why: `${finding.why}（${why}）` } : finding)
  }
  return { stop, note }
}

/** 一条一行；同一个元素在几种宽度下的同一个毛病合成一行。 */
function tell(findings: Finding[]) {
  const rows = new Map<string, Finding & { widths: (number | string)[] }>()
  for (const one of findings) {
    const key = [one.rule, one.element, one.width ? '' : one.text, one.why.replace(/\d+/g, '0')].join('|')
    if (!rows.has(key)) rows.set(key, { ...one, widths: [] })
    if (one.width) rows.get(key)!.widths.push(one.width)
  }
  return [...rows.values()].map((one) => `- [${one.rule}]${one.widths.length ? ` ${one.widths.join('、')} 宽` : ''} ${one.element}${one.text ? `“${one.text}”` : ''}：${one.why}${one.count > 1 ? `（同样的有 ${one.count} 处）` : ''}`)
}

/**
 * 走到一个状态、断言看到了它，就在原地调用。state 和 acceptance.json 里这条行为的 states 一字不差。
 * role：现在是谁在看。fails：这个状态本来就该失败的请求，例如 ['409 /api/requests']；本来就是 404、403 的页，写页面自己的 ['404 /works/no-such']；“服务出错”那个状态本来就回 500 的一样写，它会记一条提醒，请评审看这一页。
 * reopen：有的弹层窗口一变宽窄就自己关，关了就调用它再打开；查完、窗口还原以后又关了，也再打开一次。
 * 附件：rules（每种尺寸各查到什么）和 shot-390 这样的截图，一种尺寸一张。查完把窗口宽度还原。
 */
export async function checkState(page: Page, testInfo: TestInfo, state: string, options: Options = {}): Promise<void> {
  const log = logs.get(page)
  if (!log) throw new Error(`“${state}”：这个页面没有被记着，控制台报错和失败的请求会漏掉。测试文件里改成 import { test, expect, checkState } from '../support/page'；自己开的第二个页面，打开网址之前先调用 watch(page)`)
  const sizes = sizesOf(testInfo).map(sizeOf), limit = 15_000 * (sizes.length + 1) // 平常几秒就查完；给够，不占测试自己的时间
  const work = inspect(page, testInfo, state, log, sizes, options)
  if (!testInfo.timeout) return work
  testInfo.setTimeout(testInfo.timeout + limit)
  let timer: NodeJS.Timeout | undefined
  const late = new Promise<never>((_, reject) => { timer = setTimeout(() => reject(new Error(`“${state}”：是 checkState 自己没查完，不是测试写错。给它的 ${limit / 1000} 秒用完了，停在${log.at}（一共 ${sizes.length} 种尺寸）。多半是这一页太大，把数据放少一点再查`)), limit) })
  work.catch(() => undefined) // 超时以后它才失败的，不用再说
  return Promise.race([work, late]).finally(() => clearTimeout(timer))
}

async function inspect(page: Page, testInfo: TestInfo, state: string, log: Log, sizes: ReturnType<typeof sizeOf>[], { role = '', fails = [], reopen }: Options) {
  log.at = '原来的宽度'
  const root = rootOf(testInfo), id = pageId(root, page.url())
  const narrow = sizes.reduce((a, b) => (b.view.width < a.view.width ? b : a))
  const plain = sizes.filter((size) => !size.zoomed).map((size) => size.view.width) // 主内容在不在第一屏，只在最窄和最宽的看，放大过的不算
  const source = read(path.join(root, 'package/tool/page_rules.js'))
  if (!source) throw new Error('找不到 package/tool/page_rules.js：它随包一起来，把 package/ 放回项目根目录')
  let rules: Rules = {}
  try { rules = JSON.parse(read(path.join(root, 'package/design/rules.json')) || '{}') as Rules } catch (error) { throw new Error(`package/design/rules.json 读不出来：${(error as Error).message}`) }
  const { words = [], formats = {}, except = [] } = rules
  const check = (width: number, zoomed = false, ends = zoomed || !plain.length ? [] : [Math.min(...plain), Math.max(...plain)]) => page.evaluate(`(${source}\n)(${JSON.stringify({ width, zoomed, words, formats, ends })})`) as Promise<Result>

  const usual = page.viewportSize() ?? (await page.evaluate(() => ({ width: innerWidth, height: innerHeight })))
  const was = await page.evaluateHandle(() => { let at = document.activeElement; while (at?.shadowRoot?.activeElement) at = at.shadowRoot.activeElement; return { at, left: scrollX, top: scrollY } })
  const widths: Record<string, Result> = {}, whole: Result = { stop: [], note: [] }
  const broken: unknown[] = []
  const scan = async () => { // axe 不过也接着查完，一次全说出来
    await settle(page) // 自己轮换的字正淡到一半时去扫，会说看不清
    log.inAxe = true
    try { await expectNoA11yViolations(page, testInfo, state, { status: status.fresh ? status.status : 0, expected: !!ownFail }) } catch (error) { broken.push(error) }
    log.inAxe = false
  }

  const status = await statusOf(page, log) // 同一次打开看第二遍，它要么声明过，要么原地变好了，不再问
  const ownFail = status.status >= 400 ? declared(fails, { what: String(status.status), url: page.url(), duringAxe: false }) : undefined // 本来就该是 404、500 的页
  const look = async () => {
    await settle(page)
    const unseen = await sweep(page, await layers(page))
    await settle(page)
    const open = await layers(page)
    return { open, closed: await gone(page, first, open), unseen }
  }
  await settle(page)
  const first = await layers(page), before = await filled(page)
  const kept = await shownNow(page, first), start = (await check(usual.width)).stop
  // 焦点只在原来的宽度算数：我们来回换宽度，可能会把它弄丢
  const focusLost = start.some((one) => one.rule === 'dialog-focus')
  let told_: string[] = [] // 已经说过关了的弹层，后面几种宽度不再说
  try {
    if (sizes.every((size) => size.view.width !== usual.width)) { await look(); await scan() } // 有一种和现在一样宽，就等查到它再扫，不另滚一遍
    for (const size of sizes) {
      log.at = `${size.name} 宽`
      await page.setViewportSize(size.view)
      let now = await look()
      if (reopen && now.closed.some((one) => !one.styled)) { await reopen(); now = await look() }
      const { open, closed, unseen } = now, result = await check(size.view.width, size.zoomed)
      await kept.evaluate((all) => all.seen())
      result.note.push(...(await unseen.evaluate((say) => say())))
      for (const { styled, ...one } of closed.filter((row) => !told_.includes(row.element + row.text))) {
        if (styled) result.note.push({ rule: 'closed', ...one, why: '这种宽度的样式把它藏起来了，查的是关着的页面', count: 1 })
        else result.stop.push({ rule: 'closed', ...one, why: '换到这种宽度，开着的它自己关了，这种和后面几种宽度查的都是关着的页面。让它换了宽度还开着；是组件库自己这样的，给 checkState 传 reopen，写怎么再打开它', count: 1 })
      }
      told_ = closed.map((row) => row.element + row.text)
      for (const one of [...result.stop, ...result.note]) one.width = size.name
      if (!focusLost) {
        result.note.push(...result.stop.filter((one) => one.rule === 'dialog-focus').map((one) => ({ ...one, why: `${one.why}（换宽度之后才这样）` })))
        result.stop = result.stop.filter((one) => one.rule !== 'dialog-focus')
      }
      result.stop.push(...lost(before, await filled(page), size.name), ...(await covered(page, size.view.width)).map((one) => ({ ...one, width: size.name })))
      widths[size.name] = forgive(result, except, id, state)
      if (size === narrow || size.view.width === usual.width) await scan() // 最窄时才出现的菜单按钮，只有这时扫得到
      await testInfo.attach(`shot-${size.name}`, { body: await shot(page, size.view.width, open), contentType: 'image/jpeg' })
    }
  } finally {
    log.at = '还原窗口'
    await page.setViewportSize(usual)
    await settle(page)
    // 窗口变窄时藏过一下的输入框会丢掉焦点：没有别的东西接过去，就还给它
    await was.evaluate(({ at, left, top }) => {
      if (at instanceof HTMLElement && at.isConnected && document.activeElement === document.body) at.focus({ preventScroll: true })
      scrollTo({ left, top, behavior: 'instant' })
    })
  }
  if (reopen && (await gone(page, first, await layers(page))).some((one) => !one.styled)) await reopen()
  // 字写得对不对跟宽度没关系：原来的宽度查出来、后来哪种宽度都没再看见的，照样算。排版的不算，那种宽度不一定要查
  const again = new Set(Object.values(widths).flatMap((one) => [...one.stop, ...one.note]).map((one) => one.rule + one.text))
  whole.stop.push(...start.filter((one) => /^(raw-.*|placeholder|words|(date|money)-format)$/.test(one.rule) && !again.has(one.rule + one.text)).map((one) => ({ ...one, why: `${one.why}（换了宽度就看不到它了）` })))
  whole.note.push(...(await kept.evaluate((all) => all.left())))
  const back = lost(before, await filled(page), String(usual.width)) // 还原以后再比一次
  if (!Object.values(widths).some((one) => one.stop.some((f) => f.rule === 'lost-input'))) whole.stop.push(...back)
  if (ownFail && status.status >= 500) whole.note.push({ rule: 'server-error', element: pathOf(page.url()), text: '', why: `按 ${status.status} 扫的：看截图，要是设计里的出错页，不是框架自带的那张`, count: 1 })
  // 从上一次 checkState 到现在记下的
  const requests = log.requests.splice(0).filter((one) => pathOf(one.url) !== '/favicon.ico')
  const errors = log.console.splice(0).filter((one) => !(one.what.startsWith('Failed to load resource') && (requests.some((r) => r.url === one.url) || pathOf(one.url) === '/favicon.ico')))
  const used = new Set([ownFail, ...requests.map((one) => declared(fails, one))]), failed = requests.filter((one) => !declared(fails, one))
  // axe 自己会去取外站的样式表，它引起的报错不算页面的
  for (const one of failed) (one.duringAxe ? whole.note : whole.stop).push({ rule: 'requests', element: pathOf(one.url), text: '', why: `请求失败 ${one.what}；本来就该失败的，写进 fails: ['${one.what.slice(0, one.what.startsWith('断') ? 2 : 3)} ${pathOf(one.url)}']`, count: 1 })
  for (const one of errors) (one.duringAxe ? whole.note : whole.stop).push({ rule: 'console', element: '控制台', text: one.what.replace(/net::/g, '').split('\n')[0]!.slice(0, 200), why: '控制台报错', count: 1 })
  for (const one of fails) if (!used.has(one)) whole.note.push({ rule: 'requests', element: one, text: '', why: '写在 fails 里，可是没有发生', count: 1 })
  const rest = forgive(whole, except, id, state)
  const cleaned = (rows: Failed[]) => rows.map(({ what, url }) => ({ what, url }))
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

/** 整页都截进去，太长的只截上面一段；弹层开着时只截窗口。 */
async function shot(page: Page, width: number, open: Layers) {
  const height = await open.evaluate((all) => (all.length ? 0 : document.documentElement.scrollHeight))
  const full = height > page.viewportSize()!.height ? { fullPage: true, clip: { x: 0, y: 0, width, height: Math.min(height, 4000) } } : {}
  return page.screenshot({ type: 'jpeg', quality: 70, scale: 'css', caret: 'initial', ...full })
}
