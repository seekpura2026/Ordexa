import { checkState, expect, test } from '../support/page'

// 没给 ORDEXA_SIZES：照 package/surfaces.json。SEEN 是该有的几张图
test('直接跑，看的也是包里写的那几种尺寸', async ({ page }, testInfo) => {
  await page.route('http://toy.test/**', (route) => route.fulfill({ contentType: 'text/html; charset=utf-8', body: '<!doctype html><html lang="zh-CN"><head><title>页</title><meta name="viewport" content="width=device-width"></head><body><main data-main><h1>申领</h1></main></body></html>' }))
  await page.goto('http://toy.test/')
  await checkState(page, testInfo, '默认')
  expect(testInfo.attachments.filter((a) => a.name.startsWith('shot-')).map((a) => a.name.slice(5)).join()).toBe(process.env.SEEN)
})
