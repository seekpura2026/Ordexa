import { checkState, expect, test } from '../support/page'
import type { Page } from '@playwright/test'

declare const wx: any, preview: { did: { name: string; type?: string }[] }
const ink = (page: Page) => page.locator('canvas').evaluate((el: HTMLCanvasElement) => {
  const { data } = el.getContext('2d')!.getImageData(0, 0, el.width, el.height)
  let sum = 0, many = 0
  for (let n = 3; n < data.length; n += 4) if (data[n]) { many++; sum = (sum * 31 + n) % 1e9 }
  return { many, sum, sharp: el.width / el.clientWidth }
})
const opened = async (page: Page) => { await page.goto('/'); await expect(page.getByRole('heading', { name: '这个月领了' })).toBeVisible() }
const drawn = async (page: Page) => { await expect(page.getByRole('img', { name: '7 枚回形针连成一串' })).toBeVisible(); await expect.poll(async () => (await ink(page)).many).toBeGreaterThan(1000); return ink(page) }

test('B-050 首屏：满屏的头部、会动的一串、自己的字', async ({ page }, info) => {
  await opened(page)
  const before = await drawn(page)
  expect(before.sharp).toBe(2)
  await expect.poll(async () => (await ink(page)).sum).not.toBe(before.sum)
  const wide = (name: string) => page.locator('[class$=lead]').evaluate((el, family) => { const pen = document.createElement('canvas').getContext('2d')!; pen.font = `40px ${family}`; return [getComputedStyle(el).fontFamily, pen.measureText('这个月领了').width] as const }, name)
  expect((await wide('Huangyou, sans-serif'))[0]).toContain('Huangyou')
  expect((await wide('Huangyou, sans-serif'))[1]).not.toBe((await wide('sans-serif'))[1])
  expect(await page.evaluate(() => { const a = wx.getMenuButtonBoundingClientRect(), b = document.querySelector('#capsule')!.getBoundingClientRect(); return [a.left - b.left, a.top - b.top, a.width - b.width, a.height - b.height] })).toEqual([0, 0, 0, 0])
  await page.touchscreen.tap(375 - 7 - 43, 200)
  await expect.poll(() => page.evaluate(() => preview.did)).toEqual([{ name: 'vibrateShort', type: 'light' }])
  await checkState(page, info, '有一样没批')
})

test('B-052 系统设了少动，就不动', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await opened(page)
  const before = await drawn(page)
  await page.waitForTimeout(400)
  expect(await ink(page)).toEqual(before)
  expect(await page.evaluate(() => document.getAnimations().length)).toBe(0)
})

const seen = (page: Page, work: string) => page.evaluate(`(async () => { try { return await (${work}) } catch (e) { return String(e.message ?? e.errMsg) } })()`)

test('B-053 字从网址装；声音真的放；量位置从导航栏下面量起', async ({ page }) => {
  await opened(page)
  const font = (more: string) => seen(page, `wx.loadFontFace({ family: 'Other', ${more} }).then((r) => r.errMsg)`)
  const has = () => page.evaluate(() => [...document.fonts].some((f) => f.family === 'Other'))
  expect(await font("source: 'url(\"http://127.0.0.1:4310/api/title.woff\")'")).toBe('loadFontFace:ok')
  expect(await has()).toBe(true)
  expect(await font("source: 'url(\"http://fonts.example.com/a.woff\")'")).toContain('要 https 网址')
  expect(await font("source: '/fonts/a.woff'")).toContain('网址读不懂')
  expect(await font("source: 'url(\"http://127.0.0.1:4310/api/month\")'")).toContain('不是认得的字体文件')

  await page.getByRole('button', { name: '还没说送到哪' }).tap()
  await expect(page.getByRole('textbox', { name: '送到哪' })).toBeVisible()
  expect(await has()).toBe(false) // 没写 global，只在装它的那一页算数
  const top = await seen(page, "new Promise((r) => wx.createSelectorQuery().select('.page').boundingClientRect().exec(([a]) => r(a.top)))")
  expect(top).toBe(0)
  await page.getByRole('button', { name: '返回' }).tap()
  await expect.poll(has).toBe(true)

  // 0.1 秒的静音
  const wav = Buffer.alloc(844)
  wav.write('RIFF', 0); wav.writeUInt32LE(836, 4); wav.write('WAVEfmt ', 8); wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22)
  wav.writeUInt32LE(8000, 24); wav.writeUInt32LE(8000, 28); wav.writeUInt16LE(1, 32); wav.writeUInt16LE(8, 34); wav.write('data', 36); wav.writeUInt32LE(800, 40); wav.fill(128, 44)
  const play = (src: string) => seen(page, `new Promise((r) => { const a = wx.createInnerAudioContext(); a.onEnded(() => r('放完了')); a.onError((e) => r('放不了 ' + e.errCode)); a.src = '${src}'; a.play() })`)
  expect(await play(`data:audio/wav;base64,${wav.toString('base64')}`)).toBe('放完了')
  expect(await play('/sounds/none.mp3')).toBe('放不了 10004')
  expect(await page.evaluate(() => preview.did.map((one) => one.name))).toEqual(['audio.play', 'audio.play'])
  expect(await seen(page, 'wx.createInnerAudioContext().onFly()')).toContain('浏览器替身没有 InnerAudioContext.onFly')
})
