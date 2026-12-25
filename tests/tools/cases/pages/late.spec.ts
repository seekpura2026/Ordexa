import { checkState, expect, test } from '../support/page'

// 跑的时候 ORDEXA_SIZES=390，checkState 给自己 30 秒
test.describe.configure({ timeout: 10_000 })
test('查不完：说是 checkState 在查、停在哪，不是测试超时', async ({ page }, testInfo) => {
  await page.route('http://toy.test/**', (route) => (route.request().url().endsWith('.woff2') ? undefined : route.fulfill({ contentType: 'text/html; charset=utf-8', body: '<!doctype html><html lang="zh-CN"><title>页</title><main data-main><h1>申领</h1></main></html>' })))
  await page.goto('http://toy.test/')
  await page.evaluate(() => { Object.defineProperty(document.fonts, 'ready', { value: new Promise(() => undefined) }) })
  await expect(checkState(page, testInfo, '默认')).rejects.toThrow('“默认”：是 checkState 自己没查完，不是测试写错。给它的 30 秒用完了，停在原来的宽度（一共 1 种尺寸）')
})
