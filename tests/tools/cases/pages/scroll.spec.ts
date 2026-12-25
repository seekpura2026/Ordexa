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

test('弹窗开着时不滚；很长的页最多滚 40 屏', async ({ page }, testInfo) => {
  await open(page, page1('<div role="dialog" aria-label="确认" style="position:fixed;top:0;left:0;background:#fff;color:#000"><p>确认吗</p></div>'))
  await checkState(page, testInfo, '默认').catch(() => undefined)
  expect(await page.evaluate(() => (window as any).seen)).toBeUndefined()
  await open(page, page1('<div style="height:90000px"></div>'))
  await checkState(page, testInfo, '默认').catch(() => undefined)
  const [far, tall] = await page.evaluate(() => [(window as any).far, innerHeight])
  expect(far).toBeGreaterThan(20_000)
  expect(far).toBeLessThanOrEqual(39 * Math.max(tall, 1024) + 1)
})
