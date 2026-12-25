import { readFileSync } from 'node:fs'
import { checkState, expect, test } from '../support/page'
import { file, phone } from '../support/phone'
import type { Page } from '@playwright/test'

const PHOTO = 'tests/files/cabinet.png'
const seen = (page: Page, work: string) => page.evaluate(`(async () => { try { return await (${work}) } catch (e) { return String(e.message ?? e.errMsg) } })()`)
const scan = (page: Page) => page.getByRole('button', { name: '扫柜子，再领一样' }).tap()

test('B-054 扫柜子上的码，领到一样；取消和不允许各有说法', async ({ page }, info) => {
  await page.addInitScript(() => localStorage.setItem('place', '"二楼行政部"'))
  await phone(page, 'scanCode', { result: 'CABINET-7' }) // 打开之前就能说
  await page.goto('/')
  await scan(page)
  await expect(page.getByRole('status')).toHaveText('领了修正带，等主管点头。')
  await expect(page.getByRole('img', { name: '8 枚回形针' })).toBeVisible()
  await expect(page.locator('#told')).toHaveText('测试替手机答了：scanCode')
  await checkState(page, info, '领到了')
  await phone(page, 'scanCode', '取消')
  await scan(page)
  await expect(page.getByRole('status')).toHaveCount(0)
  await phone(page, 'scanCode', '不允许')
  await scan(page)
  await expect(page.getByRole('status')).toHaveText('扫不了：到设置里允许使用相机。')
  await page.reload()
  await expect(page.locator('#told')).toHaveText('测试替手机答了：scanCode、scanCode（没成）、scanCode（没成）')
  expect(info.annotations.map((one) => one.description)).toEqual(['scanCode {"result":"CABINET-7"}', 'scanCode scanCode:fail cancel', 'scanCode scanCode:fail auth deny'])
})

test('B-055 手机号的按钮，给和不给', async ({ page }, info) => {
  await page.goto('/pages/place/index')
  await phone(page, 'getPhoneNumber', { code: 'x7' })
  await page.getByRole('button', { name: '到了打给我' }).tap()
  await expect(page.getByRole('status')).toHaveText('到了打给尾号 0137。')
  await phone(page, 'getPhoneNumber', '不允许')
  await page.getByRole('button', { name: '到了打给我' }).tap()
  await expect(page.getByRole('status')).toHaveText('好，不打。送到了放在前台。')
  await checkState(page, info, '不打电话')
})

test('B-056 选的图真的传上去、下得回来；付款、位置、订阅；没说好的停下来', async ({ page }) => {
  await page.goto('/pages/place/index')
  await phone(page, 'chooseMedia', { type: 'image', tempFiles: [{ tempFilePath: file(PHOTO), size: 80, fileType: 'image' }] })
  await phone(page, 'chooseMedia', '取消')
  const url = "'http://127.0.0.1:4310/api/photo'"
  const sent = await seen(page, `wx.chooseMedia({ count: 1 }).then(({ tempFiles: [one] }) => new Promise((r, no) => wx.uploadFile({ url: ${url}, filePath: one.tempFilePath, name: 'photo', header: { cookie: 'session=a' }, formData: { cabinet: '7' }, success: (a) => r([a.statusCode, JSON.parse(a.data)]), fail: no })))`) as [number, { bytes: number; type: string; login: string }]
  expect(sent).toEqual([201, { bytes: expect.any(Number), type: 'multipart/form-data', login: 'session=a' }])
  expect(await seen(page, 'wx.chooseMedia({ count: 1 })')).toBe('chooseMedia:fail cancel')
  const back = await seen(page, `new Promise((r, no) => wx.downloadFile({ url: ${url}, success: async (a) => r([a.statusCode, a.tempFilePath, [...new Uint8Array(await fetch(a.tempFilePath).then((b) => b.arrayBuffer()))]]), fail: no }))`) as [number, string, number[]]
  expect([back[0], back[1].split('#')[1]]).toEqual([200, 'photo'])
  const got = Buffer.from(back[2])
  expect(got.length).toBe(sent[1].bytes)
  expect(got.includes(readFileSync(PHOTO))).toBe(true)
  for (const part of ['name="cabinet"', 'name="photo"; filename="cabinet.png"', 'image/png']) expect(got.includes(part)).toBe(true)
  expect(await seen(page, "new Promise((r) => wx.downloadFile({ url: 'http://127.0.0.1:4310/api/none', success: (a) => r(a.statusCode) }))")).toBe(404)
  expect(await seen(page, "new Promise((r) => wx.uploadFile({ url: 'https://other.example.com/', filePath: '', name: 'x', fail: (e) => r(e.errMsg) }))")).toBe('uploadFile:fail url not in domain list')

  await phone(page, 'requestPayment', '取消')
  expect(await seen(page, 'wx.requestPayment({})')).toBe('requestPayment:fail cancel')
  await phone(page, 'requestPayment', { errMsg: 'requestPayment:fail 余额不足' })
  expect(await seen(page, 'new Promise((r) => wx.requestPayment({ fail: (e) => r(e.errMsg) }))')).toBe('requestPayment:fail 余额不足')
  await phone(page, 'getLocation', { latitude: 39.9, longitude: 116.4 })
  expect(await seen(page, 'new Promise((r) => wx.getLocation({ success: r }))')).toEqual({ errMsg: 'getLocation:ok', latitude: 39.9, longitude: 116.4 })
  await phone(page, 'requestSubscribeMessage', { 'TMPL-1': 'reject' })
  expect(await seen(page, "wx.requestSubscribeMessage({ tmplIds: ['TMPL-1'] })")).toEqual({ errMsg: 'requestSubscribeMessage:ok', 'TMPL-1': 'reject' })
  expect(await seen(page, 'wx.requestSubscribeMessage({})')).toMatch(/^浏览器替身没有 wx.requestSubscribeMessage：扫码、付款、选图这类手机才答得上来的，测试里先用 phone\(\) 说好怎么答/)
  await expect(phone(page, 'request', {})).rejects.toThrow('wx.request 替身自己会做，不用替它答')
})
