import path from 'node:path'
import type { Page, TestInfo } from '@playwright/test'
import { checkState, expect, test } from '../support/page'

// 跑的时候 ORDEXA_SIZES=320,900x640,900x640@2
const open = async (page: Page, body: string) => {
  await page.route('http://toy.test/**', (route) => route.fulfill({ contentType: 'text/html; charset=utf-8', body: `<!doctype html><html lang="zh-CN"><head><title>页</title><meta name="viewport" content="width=device-width"></head><body>${body}</body></html>` }))
  await page.goto('http://toy.test/')
}
const wide = (jpeg: Buffer) => { let at = 2; while (jpeg[at + 1]! < 0xc0 || jpeg[at + 1]! > 0xc2) at += 2 + jpeg.readUInt16BE(at + 2); return jpeg.readUInt16BE(at + 7) }

test('几种尺寸各一张图，放大的只剩一半宽', async ({ page }, testInfo) => {
  await open(page, '<main data-main><h1>办公用品申领</h1><p>一切正常</p></main>')
  await checkState(page, testInfo, '默认')
  const shots = testInfo.attachments.filter((a) => a.name.startsWith('shot-')).map((a) => [a.name, wide(a.body!)])
  expect(shots).toEqual([['shot-320', 320], ['shot-900', 900], ['shot-900@2', 450]])
  expect(testInfo.attachments.filter((a) => a.name === 'axe')).toHaveLength(2) // 最窄的那种再扫一次
})

test('主内容不在第一屏：最窄和最宽的都查；包在上一层也找得到', async ({ page }, testInfo) => {
  await open(page, '<div style="height:1200px"></div><main data-main><h1>办公用品申领</h1><p>一切正常</p></main>')
  const inside = Object.assign(Object.create(testInfo), { config: { ...testInfo.config, configFile: path.join(path.dirname(testInfo.config.configFile!), 'weapp/playwright.config.ts') } }) as TestInfo
  inside.attach = testInfo.attach.bind(testInfo)
  inside.setTimeout = testInfo.setTimeout.bind(testInfo)
  const error = await checkState(page, inside, '默认').catch((e: Error) => e.message)
  expect(error).toContain('[first-screen] 320、900 宽')
  expect(error).not.toContain('找不到 package')
})
