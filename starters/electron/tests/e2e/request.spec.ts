import fs from 'node:fs'
import path from 'node:path'
import { STEPS, open as openStore } from '../../src/store.js'
import { answerDialog, checkState, chooseMenu, expect, mainOf, openSecond, test } from '../support/desk'

const EMPTY = '还没有申领过。写上物品和数量，按回车。'

test('几个状态都看得懂：空的、填错了、有记录，深色也一样', async ({ page }, info) => {
  await expect(page.getByRole('status')).toHaveText(EMPTY)
  await checkState(page, info, '空的')
  await page.getByRole('button', { name: '申领' }).click()
  await expect(page.getByRole('status')).toHaveText('物品写 1 到 50 个字，数量写 1 到 99。')
  await checkState(page, info, '填错了')
  await page.getByLabel('物品').fill('A4 纸，80 克，一包五百张，要白一点的，打印合同用，别拿成七十克的那一种啊谢谢')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('listitem')).toHaveCount(1)
  await checkState(page, info, '有记录')
  await page.emulateMedia({ colorScheme: 'dark' })
  await checkState(page, info, '有记录，深色')
})

test('只用键盘走得完：填、交、勾上，焦点不丢', async ({ page }) => {
  await expect(page.getByRole('status')).toHaveText(EMPTY)
  const type = async (key: string, text = '') => { await page.keyboard.press(key); await page.keyboard.type(text) }
  await type('Tab', '订书钉')
  await type('Tab', '3')
  await type('Tab')
  await type('Enter')
  await expect(page.getByRole('listitem')).toHaveText(['订书钉 × 3领到了'])
  await expect(page.getByLabel('物品')).toBeFocused()
  for (let n = 0; n < 3; n++) await type('Tab')
  await type('Space')
  await expect(page.getByLabel('领到了')).toBeChecked()
  await expect(page.getByLabel('领到了')).toBeFocused()
  await page.reload() // 勾上了不等于存上了
  await expect(page.getByLabel('领到了')).toBeChecked()
})

test('正开着被强行结束，再打开，写过的还在', async ({ open }) => {
  const first = await open()
  await first.page.getByLabel('物品').fill('A4 纸')
  await first.page.keyboard.press('Enter')
  await expect(first.page.getByRole('listitem')).toHaveCount(1)
  await first.kill()
  const again = await open()
  await expect(again.page.getByRole('listitem')).toHaveText(['A4 纸 × 1领到了'])
  await again.close()
})

test('更新的版本写的数据：打开时说清楚，文件一个字节不动', async ({ data, open }, info) => {
  const file = path.join(data, 'supplies.db')
  openStore(file, [...STEPS, { breaks: true, sql: 'ALTER TABLE request RENAME COLUMN item TO name' }]).close()
  const before = fs.readFileSync(file)
  const desk = await open()
  await expect(desk.page.getByRole('status')).toHaveText('这份数据是更新的版本写的，这一版打不开。请装回新版；数据原样没动。')
  await expect(desk.page.getByLabel('物品')).toBeHidden()
  await checkState(desk.page, info, '打不开')
  await desk.close()
  expect(fs.readFileSync(file).equals(before)).toBe(true)
})

test('只开一个：第二个自己退出，第一个写到一半的还在', async ({ data, page }) => {
  await page.getByLabel('物品').fill('写到一半')
  expect(openSecond(data)).toBe(0)
  await expect(page.getByLabel('物品')).toHaveValue('写到一半')
})

test('页面碰不到系统，也去不了别处', async ({ desk }) => {
  const { page } = desk
  await expect(page.getByRole('heading', { name: '办公用品申领' })).toBeVisible()
  const seen = await page.evaluate(async () => ({
    bridge: typeof window.desk, node: [typeof (globalThis as any).require, typeof (globalThis as any).process], popup: window.open('https://example.com/'),
    outside: await fetch('https://example.com/').then(() => '连上了', () => '不许'), camera: await navigator.mediaDevices?.getUserMedia({ video: true }).then(() => '给了', () => '不许'),
    secret: (await fetch('/store.js').catch(() => ({ status: 404 }))).status,
  }))
  expect(seen, 'bridge 不是 object：contextIsolation 关了，preload 就给不出 window.desk').toEqual({ bridge: 'object', node: ['undefined', 'undefined'], popup: null, outside: '不许', camera: '不许', secret: 404 })
  await page.evaluate(() => { location.href = 'https://example.com/' })
  await page.waitForTimeout(300)
  expect(page.url()).toBe('app://supplies/')
  await expect(page.evaluate(() => (window.desk.call as (name: string) => Promise<unknown>)('request-remove'))).rejects.toThrow('没登记的调用 /ipc/request-remove')
})

test('窗口的安全设置一项没关；最小就是 ORDEXA_SIZES 的第一个', async ({ desk }) => {
  const seen = await mainOf(desk).evaluate(({ webContents }) => (webContents.getAllWebContents()[0] as any).getLastWebPreferences())
  expect(seen).toMatchObject({ contextIsolation: true, sandbox: true, nodeIntegration: false, webSecurity: true })
  const least = await mainOf(desk).evaluate(({ BrowserWindow }) => { const [win] = BrowserWindow.getAllWindows(); win?.setSize(300, 300); return win?.getContentSize().join('x') })
  expect(least).toBe(process.env.ORDEXA_SIZES?.split(',')[0])
})

test('菜单里的命令都管用：新申领、领到了、导出', async ({ desk, data }) => {
  const { page } = desk, file = path.join(data, '清单.csv')
  await expect(page.getByRole('status')).toHaveText(EMPTY)
  await chooseMenu(desk, '文件', '新申领')
  await expect(page.getByLabel('物品')).toBeFocused()
  await page.keyboard.type('A4 纸')
  await page.keyboard.press('Enter')
  await page.getByLabel('领到了').focus()
  await chooseMenu(desk, '申领', '领到了／还没领到')
  await expect(page.getByLabel('领到了')).toBeChecked()
  await answerDialog(desk, 'showSaveDialog', { filePath: '' })
  await chooseMenu(desk, '文件', '导出…')
  await expect(page.getByRole('status')).toHaveText('')
  await answerDialog(desk, 'showSaveDialog', { filePath: file })
  await chooseMenu(desk, '文件', '导出…')
  await expect(page.getByRole('status')).toHaveText('导出到 清单.csv 了。')
  expect(fs.readFileSync(file, 'utf8')).toContain('"A4 纸","1","是"')
  await answerDialog(desk, 'showSaveDialog', { filePath: path.join(data, '没有这个目录', '清单.csv') })
  await chooseMenu(desk, '文件', '导出…')
  await expect(page.getByRole('status')).toHaveText(/没有做成/)
})
