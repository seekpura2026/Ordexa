import { checkState, test } from '../support/page'

// 故意不过的一条：看工具把它读成断言失败，信息里说得清改哪里。
test('B-401 露出内部编号', async ({ page }, testInfo) => {
  await page.route('http://toy.test/', (route) => route.fulfill({ contentType: 'text/html; charset=utf-8', body: '<!doctype html><html lang="zh-CN"><title>页</title><main data-main><h1>申领</h1><p id="who">申领人：undefined</p></main></html>' }))
  await page.goto('http://toy.test/')
  await checkState(page, testInfo, '默认')
})
