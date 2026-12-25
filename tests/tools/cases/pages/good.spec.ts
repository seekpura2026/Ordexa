import { readFileSync } from 'node:fs'
import path from 'node:path'
import type { Page } from '@playwright/test'
import { checkState, expect, test } from '../support/page'

// 复查时被误拦过的正当页面，在 good/ 里：一条都不许拦。每条测试只有平常的 20 秒，查的时间由 checkState 自己加。
test.describe.configure({ timeout: 20_000 })
const open = async (page: Page, name: string) => {
  await page.route('http://toy.test/**', (route) => {
    const url = new URL(route.request().url()), from = Number(url.searchParams.get('from')), total = Number(url.searchParams.get('total'))
    if (url.pathname === '/api/list') return route.fulfill({ json: Array.from({ length: Math.min(20, total - from) }, (_, n) => ({ no: `SQ-${1000 + from + n}`, who: '王芳', what: '复印纸', n: 1 })) })
    return route.fulfill({ contentType: 'text/html; charset=utf-8', body: readFileSync(path.join(import.meta.dirname, 'good', url.pathname), 'utf8') })
  })
  await page.setViewportSize({ width: 1280, height: 720 })
  await page.goto(`http://toy.test/${name}`)
}
const told = (testInfo: { attachments: { name: string; body?: Buffer }[] }) => Object.values(JSON.parse(String(testInfo.attachments.filter((a) => a.name === 'rules').at(-1)!.body)).widths).map((one: any) => one.note.filter((f: any) => /unseen|closed/.test(f.rule)).map((f: any) => `${f.element}：${f.why}`))

test('固定在左边、窄屏自己收起来的导航：不是弹层，每种宽度都滚到底', async ({ page }, testInfo) => {
  await open(page, 'sidebar.html')
  await checkState(page, testInfo, '默认')
  expect(told(testInfo)).toEqual([[], [], []])
})

test('弹窗里开着的下拉：查完还开着', async ({ page }, testInfo) => {
  await open(page, 'drawersel.html')
  await page.getByRole('combobox').click()
  await checkState(page, testInfo, '选送到哪')
  await page.getByRole('option', { name: '三楼' }).click()
  await expect(page.getByRole('combobox')).toHaveText('三楼')
})

test('叠在一格里、滚到哪段显哪段：不说字叠在一起，说没查到', async ({ page }, testInfo) => {
  await open(page, 'stack.html?still')
  await checkState(page, testInfo, '默认')
  expect(told(testInfo)[2]).toEqual([expect.stringContaining('滚走又收起来了，没查（这样的有 6 处）')])
})

test('跟着滚动一点点变实的字：不说看不清', async ({ page }, testInfo) => {
  await open(page, 'scrub.html')
  await checkState(page, testInfo, '默认')
  expect(told(testInfo)[0]).toEqual([expect.stringContaining('滚走又收起来了，没查')])
})

for (const [name, url] of [['400 行的表', 'hover.html?n=400'], ['200 张滚到才加载的卡片', 'cards.html']] as const) test(`${name}：查得完`, async ({ page }, testInfo) => {
  await open(page, url)
  const from = Date.now()
  await checkState(page, testInfo, '默认')
  console.log(name, Date.now() - from)
  expect(Date.now() - from).toBeLessThan(40_000) // 空闲时 15 秒以内，测试是几份一起跑的
})

test('只看不动手：不加样式和属性，不拉高窗口，不滚里面的框，正在改的一格还在', async ({ page }, testInfo) => {
  await open(page, 'edit.html')
  await page.evaluate(() => { document.getElementById('box')!.scrollTop = 5200 })
  await page.getByRole('button', { name: /^第 105 种/ }).click()
  await page.getByLabel('第 105 种点到').fill('27')
  const state = () => page.evaluate(() => [document.getElementById('box')!.scrollTop, scrollY, innerWidth, innerHeight, (document.activeElement as HTMLInputElement).name, document.querySelector('input')!.value, document.styleSheets.length + document.adoptedStyleSheets.length])
  const before = await state()
  await page.evaluate(() => {
    const all = (globalThis as any).touched = [] as string[]
    // 这一页自己会增减行，别的都不该变
    new MutationObserver((rows) => { for (const row of rows) if (row.type === 'attributes' || (row.target as Element).id !== 'list') all.push(`${row.type} ${row.attributeName} ${(row.target as Element).tagName}`) }).observe(document, { subtree: true, childList: true, attributes: true })
    document.getElementById('box')!.addEventListener('scroll', () => all.push('滚了里面的框'))
    addEventListener('resize', () => { if (innerHeight > 1024) all.push(`拉高到 ${innerHeight}`) })
  })
  await checkState(page, testInfo, '正在改')
  expect(await page.evaluate(() => (globalThis as any).touched)).toEqual([])
  expect(await state()).toEqual(before)
  await page.getByLabel('第 105 种点到').press('Enter')
  await expect(page.getByRole('status')).toHaveText('第 105 种改成 27')
})

test('窄的时候藏过一下的输入框，查完焦点还给它', async ({ page }, testInfo) => {
  await page.route('http://toy.test/**', (route) => route.fulfill({ contentType: 'text/html; charset=utf-8', body: '<!doctype html><html lang="zh-CN"><head><title>页</title><meta name="viewport" content="width=device-width"><style>input{min-height:44px;font-size:16px}@media(max-width:600px){label{display:none}}</style></head><body><main data-main><h1>申领</h1><label>名称<input name="q"></label></main></body></html>' }))
  await page.goto('http://toy.test/')
  await page.getByLabel('名称').fill('笔')
  await checkState(page, testInfo, '筛选过')
  await expect(page.getByLabel('名称')).toBeFocused()
})
