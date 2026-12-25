import { checkState, test } from '../support/page'

// 跑的时候 ORDEXA_SIZES=900x640,900x640@2
test('放大到 200% 的窗口不是手机：按钮照桌面的查，第一屏也不拿它看', async ({ page }, testInfo) => {
  await page.route('http://toy.test/**', (route) => route.fulfill({ contentType: 'text/html; charset=utf-8', body: '<!doctype html><html lang="zh-CN"><head><title>页</title><meta name="viewport" content="width=device-width"></head><body><header style="height:400px">办公用品</header><main data-main><h1>申领</h1><button style="height:32px;width:64px;color:#000">导出</button></main></body></html>' }))
  await page.goto('http://toy.test/')
  await checkState(page, testInfo, '默认')
})
