import type { Page } from '@playwright/test'
import { checkState, expect, test } from '../support/page'

const open = async (page: Page, url: string, status: number, body: string) => {
  await page.route('http://toy.test/**', (route) => route.fulfill({ status, contentType: 'text/html; charset=utf-8', body: `<!doctype html><html lang="zh-CN"><head><title>页</title><meta name="viewport" content="width=device-width"></head><body><main data-main><h1>没有这件作品</h1>${body}</main></body></html>` }))
  await page.goto(url)
}
const rules = (testInfo: { attachments: { name: string; body?: Buffer }[] }) => JSON.parse(String(testInfo.attachments.filter((a) => a.name === 'rules').at(-1)!.body))

test('本来就该是 404 的页：声明过就过，照样扫 axe、查规则、截图；没声明的照旧拦', async ({ page }, testInfo) => {
  await open(page, 'http://toy.test/works/no-such', 404, '<p>回到首页看看别的</p>')
  await expect(checkState(page, testInfo, '不存在')).rejects.toThrow(/没有正常打开.*fails 里写 '404 \/works\/no-such'/)
  await checkState(page, testInfo, '不存在', { fails: ['404 /works/no-such'] })
  expect(rules(testInfo)).toMatchObject({ stop: [], note: [], requests: [] }) // 同一页再看一次，请求没有重发，也不说“没有发生”
  expect(testInfo.attachments.slice(-7).map((a) => a.name)).toEqual(expect.arrayContaining(['axe', 'page', 'rules', 'shot-390', 'shot-1280']))
  await open(page, 'http://toy.test/works/no-such', 404, '<img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=">')
  await expect(checkState(page, testInfo, '不存在', { fails: ['404 /works/no-such'] })).rejects.toThrow(/image-alt/)
  await expect(checkState(page, testInfo, '不存在', { fails: ['404 /works/other'] })).rejects.toThrow(/没有正常打开/)
})

test('页面在 # 后面换：认得是哪一页', async ({ page }, testInfo) => {
  await open(page, 'http://toy.test/#/settings?tab=1', 200, '<p>一切正常</p>')
  await checkState(page, testInfo, '默认')
  expect(rules(testInfo).page).toBe('P-09')
  await open(page, 'http://toy.test/orders/new#top', 200, '<p>一切正常</p>')
  await checkState(page, testInfo, '默认')
  expect(rules(testInfo).page).toBe('P-08')
})
