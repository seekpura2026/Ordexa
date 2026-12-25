import type { Page } from '@playwright/test'
import { checkState, expect, test } from '../support/page'

// 滚到才浮现的一段：看不清的灰字，和一张滚到才下载的坏图
const page1 = (more = '') => `<!doctype html><html lang="zh-CN"><head><title>作品</title><meta name="viewport" content="width=device-width"><style>
  html { scroll-behavior: smooth } section { min-height: 900px } .late { opacity: 0; transition: opacity .2s } .late.on { opacity: 1 }</style></head><body>
  <main data-main><h1>作品展示</h1><section><p>第一屏</p></section><section><p>第二屏</p></section>
  <section class="late"><p id="pale" style="color:#ccc;background:#fff">滚到才看得见的字</p><img id="late" data-src="/no.png" alt="作品" width="300" height="200"></section></main>${more}
  <script>new IntersectionObserver((rows, me) => rows.forEach((row) => { if (row.isIntersecting) { row.target.classList.add('on'); const i = document.getElementById('late'); i.src = i.dataset.src; window.seen = (window.seen || 0) + 1; me.disconnect() } })).observe(document.querySelector('.late'))
  addEventListener('scroll', () => { window.far = Math.max(window.far || 0, scrollY) })</script></body></html>`
const open = async (page: Page, body: string) => {
  await page.route('http://toy.test/**', (route) => (route.request().url().endsWith('.png') ? route.fulfill({ status: 404 }) : route.fulfill({ contentType: 'text/html; charset=utf-8', body })))
  await page.goto('http://toy.test/')
}

test('滚到才浮现的内容：截得到，里面的毛病也查得到，查完回到原处', async ({ page }, testInfo) => {
  await open(page, page1())
  await page.evaluate(() => scrollTo({ top: 120, behavior: 'instant' }))
  const error = await checkState(page, testInfo, '默认').catch((e: Error) => e.message)
  expect(error).toContain('[axe]')
  expect(error).toContain('#pale')
  expect(error).toContain('[broken-image]')
  expect(error).toContain('404 /no.png')
  expect(await page.evaluate(() => scrollY)).toBe(120)
})

const rules = (testInfo: { attachments: { name: string; body?: Buffer }[] }) => JSON.parse(String(testInfo.attachments.filter((a) => a.name === 'rules').at(-1)!.body))
const said = (testInfo: Parameters<typeof rules>[0]) => Object.values(rules(testInfo).widths).map((one: any) => one.note.filter((f: any) => f.rule === 'unseen').map((f: any) => `${f.text}：${f.why}`))

// 每个样子里都有一段滚到才浮现的字，写着 undefined
const LATE = '<section class="late"><p id="late">申领人：undefined</p></section>', MAIN = `<main data-main><h1>作品展示</h1><section><p>第一屏</p></section><section><p>第二屏</p></section>${LATE}</main>`
const page2 = ({ css = '', body = MAIN, once = true, root = 'null', more = '' }) => `<!doctype html><html lang="zh-CN"><head><title>作品</title><meta name="viewport" content="width=device-width"><style>
  body{margin:0} section{min-height:900px} .late{opacity:0;transition:opacity .2s,transform .2s} .late.on{opacity:1!important;transform:none!important} ul{list-style:none;padding:0;margin:0} [role=menuitem]{min-height:44px} ${css}</style></head><body>${body}
  <script>const eye=new IntersectionObserver((rows, me) => rows.forEach((row) => { ${once ? "if (row.isIntersecting) row.target.classList.add('on')" : "row.target.classList.toggle('on', row.isIntersecting)"} }), { root: ${root} }); document.querySelectorAll('.late').forEach((el) => eye.observe(el)); ${more}</script></body></html>`
const SHELL = { css: 'body{height:100vh;overflow:hidden} main{height:100vh;overflow-y:auto}', body: MAIN.replace('<main ', '<main tabindex="0" '), root: "document.querySelector('main')" }
const LATE_SEEN: Record<string, string> = {
  '滚走又收回去': page2({ once: false, css: '.late{transform:translateY(60px)}' }),
  '框架写在 style 上的': page2({ more: "eye.disconnect(); const late=document.querySelector('.late'); late.style.opacity='0'; new IntersectionObserver((rows)=>rows.forEach((row)=>{late.style.opacity=row.isIntersecting?'1':'0'})).observe(late)" }),
  '一直开着的导航菜单': page2({ body: `<nav aria-label="主导航"><ul role="menu"><li role="none"><a role="menuitem" href="#a" style="display:inline-block;padding:12px">订单</a></li></ul></nav>${MAIN}` }),
  '固定在左边的菜单，有一组展开着': page2({ body: `<nav aria-label="主导航" style="position:fixed;top:0;left:0;bottom:0;width:90px;background:#fff"><ul role="menu"><li role="menuitem" aria-expanded="true" aria-haspopup="true" aria-controls="sub" tabindex="0">订单</li><li role="none"><ul role="menu" id="sub"><li role="menuitem" tabindex="0">全部</li></ul></li></ul></nav><div style="padding-left:100px">${MAIN}</div>` }),
  '一直开着的单选列表': page2({ body: `<nav aria-label="分类"><div role="listbox" aria-label="分类" tabindex="0"><div role="option" aria-selected="true" style="min-height:44px">全部</div></div></nav>${MAIN}` }),
  '底部一直有提示条': page2({ body: `${MAIN}<div role="dialog" aria-label="说明" style="position:fixed;bottom:0;left:0;background:#fff;padding:8px">这里只记登录</div>` }),
  '外壳不滚，main 自己滚': page2(SHELL),
  '外壳不滚，滚走又收回去': page2({ ...SHELL, once: false }),
  'html 不滚，body 自己滚': page2({ css: 'html,body{height:100%} html{overflow:hidden} body{overflow:auto}', once: false, root: 'document.body', more: 'document.body.tabIndex=0' }),
}
for (const [name, body] of Object.entries(LATE_SEEN)) test(`滚到才浮现的，查得到也截得到：${name}`, async ({ page }, testInfo) => {
  await open(page, body)
  const error = await checkState(page, testInfo, '默认').catch((e: Error) => e.message)
  expect(error).toContain('“默认”有 1 处要改：\n- [raw-id] 390、768、1280 宽')
  expect(error).toContain('申领人：undefined')
  expect(said(testInfo)).toEqual([[], [], []])
  // 图里看得见：那一段涂成红的，再截一次
  await open(page, body.replace('</style>', '.late{background:#f00}</style>'))
  await checkState(page, testInfo, '默认').catch(() => undefined)
  const shot = testInfo.attachments.filter((a) => a.name === 'shot-390').at(-1)!.body!.toString('base64')
  const red = await page.evaluate(async (data) => {
    const image = new Image(); image.src = `data:image/jpeg;base64,${data}`; await image.decode()
    const paper = new OffscreenCanvas(image.width, image.height).getContext('2d')!; paper.drawImage(image, 0, 0)
    const { data: dots } = paper.getImageData(0, 0, image.width, image.height); let n = 0
    for (let i = 0; i < dots.length; i += 4) if (dots[i]! > 200 && dots[i + 1]! < 60) n += 1
    return n / image.width
  }, shot)
  expect(red).toBeGreaterThan(300)
  expect(await page.evaluate(() => [document.querySelectorAll('[data-ordexa-seen]').length, document.adoptedStyleSheets.length])).toEqual([0, 0])
})

test('实在没查到的，说一句：回到顶部的按钮、滚过就拿掉的行、叠在一起轮换的图', async ({ page }, testInfo) => {
  await open(page, page2({ once: false, body: `${MAIN.replace('undefined', '王芳')}<button class="top" style="position:fixed;right:0;bottom:0;visibility:hidden;min-width:44px;min-height:44px;font-size:16px">回到顶部</button>`, more: "const b=document.querySelector('.top');addEventListener('scroll',()=>{b.style.visibility=scrollY>500?'visible':'hidden'})" }))
  await checkState(page, testInfo, '默认')
  expect(said(testInfo)[0]).toEqual([expect.stringContaining('回到顶部：滚到才出现')])
  await open(page, page2({ body: MAIN.replace('undefined', '王芳'), more: "const s=document.querySelectorAll('section')[1];let p;addEventListener('scroll',()=>{if(scrollY>500&&!p){p=document.createElement('p');p.textContent='第 20 行';s.append(p)}else if(scrollY<=500&&p){p.remove();p=null}})" }))
  await checkState(page, testInfo, '默认')
  expect(said(testInfo)[0]).toEqual([expect.stringContaining('第 20 行：滚到才出现')])
})

test('弹窗开着时不滚，说一句没滚；很长的页最多滚 40 屏', async ({ page }, testInfo) => {
  await open(page, page1('<div role="dialog" aria-modal="true" aria-label="确认" style="position:fixed;top:0;left:0;background:#fff;color:#000"><p>确认吗</p></div>'))
  await checkState(page, testInfo, '默认').catch(() => undefined)
  expect(await page.evaluate(() => (window as any).seen)).toBeUndefined()
  expect(said(testInfo)[0]).toEqual([expect.stringContaining('确认：它开着，这一页没滚到底')])
  await open(page, page1('<div style="height:90000px"></div>'))
  await checkState(page, testInfo, '默认').catch(() => undefined)
  const [far, tall] = await page.evaluate(() => [(window as any).far, innerHeight])
  expect(far).toBeGreaterThan(20_000)
  expect(far).toBeLessThanOrEqual(39 * Math.max(tall, 1024) + 1)
})

// 换了宽度就重新排版、重新等着浮现的一段（按宽度重挂的组件都这样）：只在开头滚一次就看不到
const AGAIN = `<!doctype html><html lang="zh-CN"><head><title>作品</title><meta name="viewport" content="width=device-width"><style>
  section { min-height: 900px } .late { opacity: 0 } .late.on { opacity: 1 }</style></head><body>
  <main data-main><h1>作品展示</h1><section><p>第一屏</p></section><section><p>第二屏</p></section><section class="late"><p>滚到才看得见的字</p><img id="late" alt="作品" width="300" height="200"></section></main>
  <script>const late = document.querySelector('.late'), i = document.getElementById('late'); let first = innerWidth
  new IntersectionObserver((rows) => rows.forEach((row) => { if (row.isIntersecting) { late.classList.add('on'); if (innerWidth !== first) i.src = '/no.png' } })).observe(late)
  addEventListener('resize', () => { late.classList.remove('on') })</script></body></html>`
test('每换一种宽度都从头滚到底：别的宽度里滚到才下载的坏图也查得到', async ({ page }, testInfo) => {
  await open(page, AGAIN)
  const error = await checkState(page, testInfo, '默认').catch((e: Error) => e.message)
  expect(error).toContain('/no.png')
})
