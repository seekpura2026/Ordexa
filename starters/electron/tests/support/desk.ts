import { _electron, type ElectronApplication, type Page } from '@playwright/test'
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import { createRequire } from 'node:module'
import os from 'node:os'
import path from 'node:path'
import { BUILT_BIN, launch } from '../../scripts/launch.mjs'
import { expect, test as base, watch } from './page'

// 页面测试用这里的 test。同一套测试两种跑法：平时跑源码；ORDEXA_APP=dist 跑打好的包，也可以写装好的程序在哪。
export { checkState, sizesOf } from './page'
export { expect }

const PACKED = process.env.ORDEXA_APP === 'dist' ? BUILT_BIN : process.env.ORDEXA_APP
/** app 只有跑源码时有：正式包关了调试开关，够不着主进程。 */
export type Desk = { page: Page; app?: ElectronApplication; close: () => Promise<void>; kill: () => Promise<void> }

async function source(data: string): Promise<Desk> {
  const app = await _electron.launch({ args: ['.', `--user-data-dir=${data}`], env: { ...process.env, ORDEXA_HIDDEN: '1' } as Record<string, string>, timeout: 40_000 })
  const gone = new Promise((done) => app.process().once('exit', done))
  return { app, page: await app.firstWindow(), close: () => app.close(), kill: async () => { app.process().kill('SIGKILL'); await gone } }
}

/** data：这条测试自己的数据目录。open()：打开程序，可以开几次，用的是同一个目录。page：开好的窗口。 */
export const test = base.extend<{ data: string; open: () => Promise<Desk>; desk: Desk; page: Page }>({
  // oxlint-disable-next-line no-empty-pattern -- Playwright 要这样写
  data: async ({}, use) => {
    const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'supplies-'))
    await use(folder)
    fs.rmSync(folder, { recursive: true, force: true, maxRetries: 5 })
  },
  open: async ({ data }, use, info) => {
    const all: Desk[] = []
    await use(async () => {
      const desk = await (PACKED ? launch(PACKED, data) : source(data))
      all.push(desk)
      desk.page.setDefaultTimeout(5_000)
      watch(desk.page)
      return desk
    })
    const last = all.at(-1)?.page
    const errors = last && !last.isClosed() ? (await last.pageErrors({ filter: 'all' })).map(String) : []
    if (last && !last.isClosed() && info.status !== info.expectedStatus) await info.attach('failed', { body: await last.screenshot(), contentType: 'image/png' })
    for (const desk of all) await desk.kill().catch(() => {})
    expect(errors, '页面自己报了错').toEqual([])
  },
  desk: async ({ open }, use) => { await use(await open()) },
  page: async ({ desk }, use) => { await use(desk.page) },
})

/** 要碰主进程的（菜单、系统弹窗、窗口设置），只能在源码上跑；跑包的时候跳过，报告里看得到。 */
export function mainOf(desk: Desk): ElectronApplication {
  test.skip(!desk.app, '正式包关了调试开关，够不着主进程；这一条只在源码上跑')
  return desk.app!
}

/** 系统弹窗在网页外面，测试点不到：换成直接给出人会选的结果。例：answerDialog(desk, 'showSaveDialog', { filePath })，取消就是 { filePath: '' }。 */
export const answerDialog = (desk: Desk, name: 'showSaveDialog' | 'showOpenDialog' | 'showMessageBox', result: Record<string, unknown>) =>
  mainOf(desk).evaluate(({ dialog }, [key, value]) => { Object.assign(dialog, { [key]: async () => value }) }, [name, result] as const)

/** 选菜单里的一条：chooseMenu(desk, '文件', '导出…')。 */
export const chooseMenu = (desk: Desk, ...labels: [string, string]) => mainOf(desk).evaluate(({ Menu }, [top, name]) => {
  const found = Menu.getApplicationMenu()?.items.find((one) => one.label === top)?.submenu?.items.find((one) => one.label === name)
  if (!found) throw new Error(`菜单里没有 ${top} › ${name}`)
  found.click()
}, labels)

/** 再开一个，看它自己退不退。返回退出码。 */
export function openSecond(data: string) {
  const [bin, args] = PACKED ? [PACKED, []] : [String(createRequire(import.meta.url)('electron')), ['.']]
  const second = spawnSync(bin, [...args, `--user-data-dir=${data}`], { timeout: 40_000, env: { ...process.env, ORDEXA_HIDDEN: '1' } })
  if (second.error) throw new Error(`第二个没有自己退出：${second.error.message}`)
  return second.status
}
