import type { Page } from '@playwright/test'
import { checkState, expect, test, watch } from '../support/page'

const html = (body: string, style = '') => `<!doctype html><html lang="zh-CN"><head><title>页</title><meta name="viewport" content="width=device-width"><style>button,input,select{min-height:44px;min-width:44px;font-size:16px}${style}</style></head><body><main data-main><h1>办公用品申领</h1>${body}</main></body></html>`
const site = (page: Page, body: string, style = '') => page.route('http://toy.test/**', (route) => {
  const { pathname } = new URL(route.request().url())
  if (pathname === '/api/requests') return route.fulfill({ status: 409, json: { error: 'out_of_stock' } })
  if (pathname.startsWith('/api/items/')) return route.fulfill({ status: 500, json: {} })
  if (pathname === '/api/cut') return route.abort('connectionreset')
  if (pathname === '/api/left') return // 一直不回，换页时会被取消
  return route.fulfill({ contentType: 'text/html; charset=utf-8', body: html(body, style) })
})
const rules = (testInfo: { attachments: { name: string; body?: Buffer }[] }) => JSON.parse(String(testInfo.attachments.filter((a) => a.name === 'rules').at(-1)!.body))

test('没问题的状态：附件齐，窗口和滚动都还原', async ({ page }, testInfo) => {
  await site(page, '<p>一切正常</p><div style="height:3000px"></div><p>底部</p>')
  await page.setViewportSize({ width: 1000, height: 700 })
  await page.goto('http://toy.test/orders/42?from=list')
  await page.evaluate(() => scrollTo(0, 900))
  await checkState(page, testInfo, '默认', { role: '主管' })
  expect(page.viewportSize()).toEqual({ width: 1000, height: 700 })
  expect(await page.evaluate(() => scrollY)).toBe(900)
  expect(testInfo.attachments.map((a) => a.name).sort()).toEqual(['axe', 'axe', 'page', 'page', 'rules', 'shot-1280', 'shot-390', 'shot-768'])
  // 三张图的宽度：JPEG 里 SOF 那一段写着
  const wide = (jpeg: Buffer) => { let at = 2; while (jpeg[at + 1]! < 0xc0 || jpeg[at + 1]! > 0xc2) at += 2 + jpeg.readUInt16BE(at + 2); return jpeg.readUInt16BE(at + 7) }
  for (const width of [390, 768, 1280]) expect(wide(testInfo.attachments.find((a) => a.name === `shot-${width}`)!.body!)).toBe(width)
  for (const shot of testInfo.attachments.filter((a) => a.name.startsWith('shot'))) expect([shot.contentType, shot.body![0], shot.body![1]]).toEqual(['image/jpeg', 0xff, 0xd8])
  expect(rules(testInfo)).toMatchObject({ state: '默认', role: '主管', url: 'http://toy.test/orders/42?from=list', page: 'P-07', stop: [], console: [], requests: [], widths: { 390: { stop: [] }, 768: { stop: [] }, 1280: { stop: [] } } })
})

test('没被记着的页面，直接说怎么改；watch 之后就行', async ({ context }, testInfo) => {
  const other = await context.newPage()
  await site(other, '<p>第二个人看到的</p>')
  await other.goto('http://toy.test/')
  await expect(checkState(other, testInfo, '默认')).rejects.toThrow(/import \{ test, expect, checkState \}.*watch\(page\)/)
  watch(other)
  await other.reload()
  await checkState(other, testInfo, '默认')
})

test('失败的请求和控制台报错', async ({ page }, testInfo) => {
  await site(page, `<button onclick="fetch('/api/requests',{method:'POST'})">提交</button><button onclick="fetch('/api/items/7?x=1');fetch('/api/cut').catch(()=>{});console.error('坏了');setTimeout(()=>{throw new Error('没人接')})">出错</button><button onclick="fetch('/api/left').catch(()=>{});location.reload()">重来</button>`)
  await page.goto('http://toy.test/')
  await Promise.all([page.waitForEvent('load'), page.getByRole('button', { name: '重来' }).click()])
  await checkState(page, testInfo, '换页时取消的不算')
  const submit = () => Promise.all([page.waitForResponse('**/api/requests'), page.getByRole('button', { name: '提交' }).click()])
  await submit()
  await checkState(page, testInfo, '库存不足', { fails: ['409 /api/requests'] })
  await submit()
  await expect(checkState(page, testInfo, '没声明')).rejects.toThrow(/\[requests\] \/api\/requests：请求失败 409；本来就该失败的，写进 fails: \['409 \/api\/requests'\]/)
  await Promise.all([page.waitForResponse('**/api/items/*'), page.waitForEvent('pageerror'), page.getByRole('button', { name: '出错' }).click()])
  const error = await checkState(page, testInfo, '出错', { fails: ['500 /api/items/*'] }).catch((e: Error) => e.message)
  expect(error).toContain('“出错”有 3 处要改')
  expect(error).toContain('[requests] /api/cut：请求失败 断了（ERR_CONNECTION_RESET）')
  expect(error).toContain('控制台“坏了”')
  expect(error).toContain('没人接')
  await checkState(page, testInfo, '报过的不再报', { fails: ['409 /api/requests'] })
  expect(rules(testInfo).note[0].why).toContain('没有发生')
})

test('页面有严格的 CSP 也照样查', async ({ page }, testInfo) => {
  const csp = "default-src 'self'; script-src 'self' 'nonce-x' 'strict-dynamic'; style-src 'self'; object-src 'none'; base-uri 'none'; require-trusted-types-for 'script'"
  await page.route('http://toy.test/', (route) => route.fulfill({ contentType: 'text/html; charset=utf-8', headers: { 'content-security-policy': csp }, body: '<!doctype html><html lang="zh-CN"><title>页</title><main data-main><h1>申领</h1><p>NaN 支</p></main></html>' }))
  await page.goto('http://toy.test/')
  const error = await checkState(page, testInfo, '默认').catch((e: Error) => e.message)
  expect(error).toContain('“默认”有 1 处要改：\n- [raw-id]')
})

test('换了宽度，填过的内容没了', async ({ page }, testInfo) => {
  const form = '<form aria-label="申领"><label>数量<input name="quantity"></label><label>备注<input name="memo"></label></form>'
  await site(page, `<div id="box">${form}</div><script>addEventListener('resize',()=>{const small=innerWidth<600;if(small!==box.small){const memo=box.querySelector('[name=memo]').value;box.small=small;box.innerHTML=${JSON.stringify(form)};box.querySelector('[name=memo]').value=memo}})</script>`)
  await page.goto('http://toy.test/')
  await page.getByLabel('数量').fill('3')
  await page.getByLabel('备注').fill('急用')
  const error = await checkState(page, testInfo, '填到一半').catch((e: Error) => e.message)
  expect(error).toContain('- [lost-input] 390、768、1280 宽 quantity：换了宽度，填过的内容没了')
  expect(error).not.toContain('memo')
})

test('收进抽屉的输入框不算丢', async ({ page }, testInfo) => {
  await site(page, '<div class="f"><label>名称<input name="q"></label></div>', '@media(max-width:600px){.f{display:none}}')
  await page.goto('http://toy.test/')
  await page.getByLabel('名称').fill('笔')
  await checkState(page, testInfo, '筛选过')
})

test('同一个毛病三种宽度合成一行，手机上才有的按钮 axe 也扫得到', async ({ page }, testInfo) => {
  await site(page, '<p id="p">后端在 2026/12/24 处理</p><button id="menu"></button>', '#menu{display:none}@media(max-width:600px){#menu{display:block}}')
  await page.goto('http://toy.test/')
  const error = (await checkState(page, testInfo, '默认').catch((e: Error) => e.message))!
  expect(error).toContain('“默认”有 3 处要改：')
  expect(error).toContain('- [words] 390、768、1280 宽 p#p“后端在 2026/12/24 处理”：用了禁用词“后端”，改成“系统”')
  expect(error).toContain('- [date-format] 390、768、1280 宽 p#p')
  expect(error).toMatch(/- \[axe\] .*button-name: #menu/)
})

test('负责人批过的例外：按页面、状态、到期日', async ({ page }, testInfo) => {
  await site(page, '<button id="s" style="min-height:30px;height:30px">减</button><p id="t" style="font-size:10px">小字</p><p id="u">undefined</p>')
  await page.goto('http://toy.test/orders/42')
  let error = (await checkState(page, testInfo, '默认').catch((e: Error) => e.message))!
  expect(error).not.toContain('[touch]')
  expect(rules(testInfo).widths[390].note).toContainEqual(expect.objectContaining({ rule: 'touch', why: expect.stringContaining('例外到 2999-01-31，负责人 12-24') }))
  expect(error).toContain('例外 2020-01-31 到期了，重新拦')
  expect(error).toContain('例外没写 by 或 until，不算数')
  error = (await checkState(page, testInfo, '别的状态').catch((e: Error) => e.message))!
  expect(error).toContain('[touch] 390 宽 button#s“减”')
  await page.goto('http://toy.test/orders/new')
  error = (await checkState(page, testInfo, '默认').catch((e: Error) => e.message))!
  expect(rules(testInfo).page).toBe('P-08')
  expect(error).toContain('[touch]')
  expect(error).not.toContain('到期了')
})

test('弹窗的焦点只在原来的宽度算数', async ({ page }, testInfo) => {
  await site(page, `<div role="dialog" aria-modal="true" aria-label="确认" id="d" style="position:fixed;inset:10%;background:#fff"><button>好</button></div><script>document.querySelector('#d button').focus();addEventListener('resize',()=>document.activeElement.blur())</script>`)
  await page.goto('http://toy.test/')
  await checkState(page, testInfo, '确认')
  expect(rules(testInfo).widths[390].note[0].why).toContain('换宽度之后才这样')
  await page.evaluate(() => (document.activeElement as HTMLElement).blur())
  await expect(checkState(page, testInfo, '确认')).rejects.toThrow('[dialog-focus]')
})
