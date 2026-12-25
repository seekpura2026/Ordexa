import { existsSync, readdirSync, readFileSync } from 'node:fs'
import path from 'node:path'
import { stripVTControlCharacters } from 'node:util'
import { expect, test as base, type Page, type TestInfo } from '@playwright/test'
import { expectNoA11yViolations } from './axe'

// 页面测试用这里的 test 和 expect：从打开页面起就记着控制台报错和失败的请求。
// 走到一个状态、断言看到了它，就调用 checkState，一次扫 axe、在几种尺寸各查一遍规则、各截一张图。

/** 查哪几种尺寸：ORDEXA_SIZES，工具照 package/surfaces.json 给；没给就用 playwright.config.ts 里写的，那里也没写就是网页的三种。
 *  写成 390 或 900x640，用逗号隔开；放大到 200% 在后面加 @2，页面能用的宽和高就各剩一半。name 是附件里的名字：390、900@2。 */
const SIZES = (process.env.ORDEXA_SIZES || '390,768,1280').split(',').map((text) => {
  const [, width, height, zoom = '1'] = /^(\d+)(?:x(\d+))?(?:@(\d(?:\.\d+)?))?$/.exec(text.trim()) ?? []
  if (!Number(width)) throw new Error(`ORDEXA_SIZES 里的 ${text} 看不懂，写成 390、900x640 或 900x640@2`)
  const wide = Number(width), usual: Record<number, number> = { 320: 568, 375: 667, 390: 844, 430: 932, 768: 1024, 1280: 800 }
  const tall = Number(height) || (usual[wide] ?? Math.round(wide * (wide < 600 ? 2.1 : 0.7)))
  return { name: Number(zoom) === 1 ? String(wide) : `${wide}@${zoom}`, zoomed: Number(zoom) !== 1, view: { width: Math.floor(wide / Number(zoom)), height: Math.floor(tall / Number(zoom)) } }
})
const narrow = SIZES.reduce((a, b) => (b.view.width < a.view.width ? b : a))
const plain = SIZES.filter((size) => !size.zoomed).map((size) => size.view.width) // 主内容在不在第一屏，只在最窄和最宽的看

type Finding = { rule: string; width?: number | string; element: string; text: string; why: string; count: number }
type Result = { stop: Finding[]; note: Finding[] }
type Failed = { what: string; url: string; duringAxe: boolean }
type Log = { console: Failed[]; requests: Failed[]; inAxe: boolean }
type Except = { rule: string; page?: string; state?: string; why?: string; by?: string; until?: string }
type Rules = { words?: { no: string; use?: string }[]; formats?: { date?: string[]; money?: string[] }; except?: Except[] }

const logs = new WeakMap<Page, Log>()

/** 记下这个页面的控制台报错、页面异常和失败的请求。自己开的第二个页面，打开网址之前先调用它。 */
export function watch(page: Page): Page {
  if (logs.has(page)) return page
  const log: Log = { console: [], requests: [], inAxe: false }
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
/** 网址里 # 后面的那一段：route 写成 /#/settings 的，拿它对。 */
const hashOf = (url: string) => { const text = url.split('#')[1]?.split('?')[0] ?? ''; return text.startsWith('/') ? text : `/${text}` }

/** 网址是哪一页：照 package/design/pages/P-xx.md 表头里的 route 对，[id]、:id 都认；写死的比带参数的优先。 */
function pageId(root: string, url: string) {
  const folder = path.join(root, 'package/design/pages')
  const pages = (existsSync(folder) ? readdirSync(folder) : []).filter((name) => name.endsWith('.md')).map((name) => {
    const text = read(path.join(folder, name))
    const field = (key: string) => new RegExp(`^${key}:\\s*(.*?)\\s*$`, 'm').exec(text)?.[1] ?? ''
    const hash = field('route').includes('#')
    const parts = field('route').split('#').at(hash ? 1 : 0)!.split('?')[0]!.split('/').filter(Boolean)
    const pattern = parts.map((part) => /^\[\[\.\.\..+\]\]$/.test(part) ? '(?:/.*)?' : /^\[\.\.\..+\]$/.test(part) ? '/.+' : /^(\[.+\]|:.+|\{.+\})$/.test(part) ? '/[^/]+' : '/' + part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('')
    return { id: field('id'), route: field('route'), hash, loose: parts.filter((part) => /^[[:{]/.test(part)).length, pattern: new RegExp(`^${pattern}/?$`) }
  })
  return pages.filter((one) => one.route && one.pattern.test(one.hash ? hashOf(url) : pathOf(url))).sort((a, b) => Number(b.hash) - Number(a.hash) || a.loose - b.loose)[0]?.id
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

/** 从头滚到底，再回到原来的地方：滚到才浮现的内容、滚到才下载的图，这样才看得见、查得到。最多 40 屏。
 *  弹窗、菜单开着时不滚，滚了它们会收起来。 */
const sweep = (page: Page) => page.evaluate(async () => {
  const open = [...document.querySelectorAll('dialog[open], [role=dialog], [role=alertdialog], [role=menu], [role=listbox], [popover]')].some((el) => el.checkVisibility({ visibilityProperty: true }))
  if (open || document.documentElement.scrollHeight <= innerHeight + 1) return
  const [x, y] = [scrollX, scrollY]
  const go = (left: number, top: number) => { scrollTo({ left, top, behavior: 'instant' }); return new Promise((resolve) => setTimeout(resolve, 60)) }
  for (let screen = 0; screen < 40 && screen * innerHeight < document.documentElement.scrollHeight; screen += 1) await go(0, screen * innerHeight)
  const until = Date.now() + 1000
  while (Date.now() < until && [...document.images].some((image) => !image.complete)) await new Promise((resolve) => setTimeout(resolve, 30))
  await go(x, y)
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

/** 打开这一页时服务器回的状态码。 */
const statusOf = (page: Page) => page.evaluate(() => (performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming | undefined)?.responseStatus ?? 0)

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
 * role：现在是谁在看。fails：这个状态本来就该失败的请求，例如 ['409 /api/requests']；本来就是 404、403 的页，写页面自己的 ['404 /works/no-such']。
 * 附件：rules（每种尺寸各查到什么）和 shot-390 这样的截图，一种尺寸一张。查完把窗口宽度还原。
 */
export async function checkState(page: Page, testInfo: TestInfo, state: string, { role = '', fails = [] }: { role?: string; fails?: string[] } = {}) {
  const log = logs.get(page)
  if (!log) throw new Error(`“${state}”：这个页面没有被记着，控制台报错和失败的请求会漏掉。测试文件里改成 import { test, expect, checkState } from '../support/page'；自己开的第二个页面，打开网址之前先调用 watch(page)`)
  if (testInfo.timeout) testInfo.setTimeout(testInfo.timeout + 25_000) // 每查一个状态要几秒，不占测试自己的时间

  let root = testInfo.config.configFile ? path.dirname(testInfo.config.configFile) : process.cwd()
  while (!existsSync(path.join(root, 'package/tool')) && root !== path.dirname(root)) root = path.dirname(root) // 放在 weapp/ 这样的子目录里时，包在上一层
  const source = read(path.join(root, 'package/tool/page_rules.js'))
  if (!source) throw new Error('找不到 package/tool/page_rules.js：它随包一起来，把 package/ 放回项目根目录')
  let rules: Rules = {}
  try { rules = JSON.parse(read(path.join(root, 'package/design/rules.json')) || '{}') as Rules } catch (error) { throw new Error(`package/design/rules.json 读不出来：${(error as Error).message}`) }
  const { words = [], formats = {}, except = [] } = rules
  const id = pageId(root, page.url())
  const check = (width: number) => page.evaluate(`(${source}\n)(${JSON.stringify({ width, words, formats, ends: plain.length ? [Math.min(...plain), Math.max(...plain)] : [] })})`) as Promise<Result>

  const usual = page.viewportSize() ?? (await page.evaluate(() => ({ width: innerWidth, height: innerHeight })))
  const scroll = await page.evaluate(() => [scrollX, scrollY] as const)
  const widths: Record<string, Result> = {}
  const whole: Result = { stop: [], note: [] }
  const broken: unknown[] = [] // axe 不过也接着查完，一次全说出来
  const scan = async () => {
    log.inAxe = true
    try { await expectNoA11yViolations(page, testInfo, state, { expected: !!ownFail }) } catch (error) { broken.push(error) }
    log.inAxe = false
  }

  const status = await statusOf(page)
  const ownFail = status >= 400 ? declared(fails, { what: String(status), url: page.url(), duringAxe: false }) : undefined // 本来就该是 404 的页
  await settle(page)
  await sweep(page)
  await settle(page)
  const before = await filled(page)
  // 焦点只在原来的宽度算数：我们来回换宽度，可能会把它弄丢
  const focusLost = (await check(usual.width)).stop.some((one) => one.rule === 'dialog-focus')
  try {
    await scan()
    for (const size of SIZES) {
      await page.setViewportSize(size.view)
      await settle(page)
      await sweep(page)
      await settle(page)
      const result = await check(size.view.width)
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
    await page.setViewportSize(usual)
    await settle(page)
    await page.evaluate(([x, y]) => scrollTo(x, y), scroll)
  }
  const back = lost(before, await filled(page), String(usual.width))
  if (!Object.values(widths).some((one) => one.stop.some((f) => f.rule === 'lost-input'))) whole.stop.push(...back)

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

/** 整页都截进去，太长的只截上面一段；弹窗开着时只截窗口。 */
async function shot(page: Page, width: number) {
  const height = await page.evaluate(() => (document.querySelector('dialog[open], [role=dialog], [role=alertdialog]')?.checkVisibility() ? 0 : document.documentElement.scrollHeight))
  const full = height > page.viewportSize()!.height ? { fullPage: true, clip: { x: 0, y: 0, width, height: Math.min(height, 4000) } } : {}
  return page.screenshot({ type: 'jpeg', quality: 70, scale: 'css', ...full })
}
