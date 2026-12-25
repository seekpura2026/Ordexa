import { writeFileSync } from 'node:fs'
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
  await open(page, 'http://toy.test/works/no-such', 404, '')
  await expect(checkState(page, testInfo, '不存在', { fails: ['404 /works/other'] })).rejects.toThrow(/没有正常打开/)
})

test('服务自己出错的页：没写的拦；写了的过，记一条提醒请评审看', async ({ page }, testInfo) => {
  await open(page, 'http://toy.test/boom', 500, '<p>服务出错了，过一会儿再试</p>')
  await checkState(page, testInfo, '出错', { fails: ['500 /boom'] })
  expect(rules(testInfo)).toMatchObject({ stop: [], note: [{ rule: 'server-error', element: '/boom', why: expect.stringContaining('按 500 扫的') }] })
  await page.reload()
  await expect(checkState(page, testInfo, '出错')).rejects.toThrow(/没有正常打开.*fails 里写 '500 \/boom'/)
})

test('换到别的页、原地变好了：打开时的 404、403 不再算数，不用再声明', async ({ page }, testInfo) => {
  const pages = () => testInfo.attachments.filter((a) => a.name === 'page').map((a) => JSON.parse(String(a.body)).status)
  await open(page, 'http://toy.test/works/no-such', 404, '<button style="min-height:44px;min-width:44px;font-size:16px" onclick="history.pushState(null,\'\',\'/\');document.querySelector(\'h1\').textContent=\'首页\'">回到首页</button>')
  await checkState(page, testInfo, '不存在', { fails: ['404 /works/no-such'] })
  await page.getByRole('button', { name: '回到首页' }).click()
  await checkState(page, testInfo, '首页')
  expect(pages()).toEqual([404, 404, 0, 0])
  await open(page, 'http://toy.test/admin', 403, '<button style="min-height:44px;min-width:44px;font-size:16px" onclick="document.querySelector(\'h1\').textContent=\'后面\'">登录</button>')
  await checkState(page, testInfo, '没登录', { fails: ['403 /admin'] })
  await page.getByRole('button', { name: '登录' }).click()
  await checkState(page, testInfo, '登录了')
  expect(rules(testInfo)).toMatchObject({ stop: [], note: [] })
  await page.reload()
  await expect(checkState(page, testInfo, '重新打开')).rejects.toThrow(/没有正常打开/)
})

test('页面在 # 后面换：认得是哪一页', async ({ page }, testInfo) => {
  await open(page, 'http://toy.test/#/settings?tab=1', 200, '<p>一切正常</p>')
  await checkState(page, testInfo, '默认')
  expect(rules(testInfo).page).toBe('P-09')
  await open(page, 'http://toy.test/orders/new#top', 200, '<p>一切正常</p>')
  await checkState(page, testInfo, '默认')
  expect(rules(testInfo).page).toBe('P-08')
  for (const [url, id] of [['/admin/#/login', 'P-10'], ['/admin/index.html#/login', 'P-10'], ['/#/login', null], ['/admin/#/settings', null]] as const) {
    await open(page, `http://toy.test${url}`, 200, '<p>一切正常</p>')
    await checkState(page, testInfo, '默认')
    expect(rules(testInfo).page, url).toBe(id) // # 前后都要对
  }
  // 静态托管、直接打开的文件：# 前面多了 index.html，还是同一页
  await open(page, 'http://toy.test/index.html#/settings', 200, '<p>一切正常</p>')
  await checkState(page, testInfo, '默认')
  expect(rules(testInfo).page).toBe('P-09')
  const file = testInfo.outputPath('index.html')
  writeFileSync(file, await page.content())
  await page.goto(`file://${file}#/settings`)
  await checkState(page, testInfo, '默认')
  expect(rules(testInfo).page).toBe('P-09')
})
