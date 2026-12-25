// 打开打好的包，连上它的窗口。测试、演练共用。
// 正式包关了 Node 的调试开关，Playwright 的 _electron.launch 连不上；用 Chromium 自己的调试端口，只够得着页面，够不着主进程。
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { createRequire } from 'node:module'
import path from 'node:path'
import { setTimeout as wait } from 'node:timers/promises'
import { chromium } from '@playwright/test'

const NAME = createRequire(import.meta.url)('../package.json').productName, ARM = process.arch === 'arm64'
export const APP = process.platform === 'darwin' ? `${NAME}.app` : NAME                                  // 装好以后叫什么
export const BIN = process.platform === 'darwin' ? `${APP}/Contents/MacOS/${NAME}` : `${APP}/${NAME}.exe` // 打开的是里面哪个文件
/** pack:dir 打在哪里。 */
export const BUILT = path.resolve(import.meta.dirname, '../dist', process.platform === 'darwin' ? `mac${ARM ? '-arm64' : ''}/${APP}` : `win${ARM ? '-arm64' : ''}-unpacked`)
export const BUILT_BIN = process.platform === 'darwin' ? path.join(path.dirname(BUILT), BIN) : path.join(BUILT, `${NAME}.exe`)

/** @param {string} bin @param {string} data */
export async function launch(bin, data) {
  const child = spawn(bin, [`--user-data-dir=${data}`, '--remote-debugging-port=0', '--inspect=0'], { env: { ...process.env, ORDEXA_HIDDEN: '1' }, stdio: ['ignore', 'ignore', 'pipe'] })
  const gone = once(child, 'exit') // 打不开（没有这个文件）时会抛错
  let said = ''
  const address = new Promise((found) => child.stderr.on('data', (part) => {
    said += part
    const match = /DevTools listening on (ws:\S+)/.exec(said)
    if (match) found(match[1])
  }))
  const kill = async () => { child.kill('SIGKILL'); await gone }
  const url = await Promise.race([address, gone.then(([code, signal]) => { throw new Error(`程序没开起来，退出码 ${code ?? signal}：${said}`) }), wait(40_000, '', { ref: false })])
  if (!url) { await kill(); throw new Error(`40 秒还没开起来：${said}`) }
  if (said.includes('Debugger listening')) { await kill(); throw new Error('正式包的调试开关没关：electron-builder.js 的 electronFuses 没有生效') }
  const browser = await chromium.connectOverCDP(url)
  const context = browser.contexts()[0]
  if (!context) throw new Error('连上了，可是没有窗口')
  const page = context.pages()[0] ?? await context.waitForEvent('page')
  return {
    page, kill,
    /** 像人一样关掉窗口，等程序自己退出。 */
    close: async () => {
      if (child.exitCode === null && child.signalCode === null) await page.close()
      if (!await Promise.race([gone, wait(10_000, '', { ref: false })])) { await kill(); throw new Error('关了窗口，10 秒还没退出') }
    },
  }
}
