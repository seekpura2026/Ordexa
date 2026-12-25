// 主进程：开窗口、发页面、接页面的调用。安全设置照官方清单逐条对过（Electron 45）：
// https://www.electronjs.org/docs/latest/tutorial/security ，下面的 #n 是它的第 n 条。
import { readFile, writeFile } from 'node:fs/promises'
import path from 'node:path'
import { app, BrowserWindow, dialog, ipcMain, Menu, protocol, session } from 'electron'
import { calls, Refusal } from './calls.js'
import { menu } from './menu.js'
import { open } from './store.js'

const ORIGIN = 'app://supplies'
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css' }
/** 页面只拿得到这几个文件（#18）。 @type {Record<string, string>} */
const FILES = { '/': 'index.html', '/app.js': 'app.js', '/app.css': 'app.css', '/tokens.css': 'tokens.css' }
// 只许用自己的脚本和样式，别处的一概不许（#1、#7）
const CSP = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"

/** @type {BrowserWindow | undefined} */ let win
/** @type {ReturnType<typeof open> | undefined} */ let store
let broken = 'BROKEN'

const context = {
  get store() { if (!store) throw new Refusal(broken); return store },
  /** 让人挑一个位置存文件。返回存到了哪里，没存就是空的。 @param {string} name @param {string} text */
  async save(name, text) {
    const { filePath } = await dialog.showSaveDialog(/** @type {BrowserWindow} */ (win), { defaultPath: name })
    if (filePath) await writeFile(filePath, text)
    return filePath ? path.basename(filePath) : ''
  },
}

/** @param {Request} request */
async function page(request) {
  const { host, pathname } = new URL(request.url)
  const file = FILES[pathname]
  if (!file || `app://${host}` !== ORIGIN) return new Response('没有这一页', { status: 404 })
  const type = TYPES[/** @type {keyof typeof TYPES} */ (path.extname(file))]
  return new Response(await readFile(path.join(import.meta.dirname, file)), { headers: { 'content-type': `${type}; charset=utf-8`, 'content-security-policy': CSP } })
}

function start() {
  try { store = open(path.join(app.getPath('userData'), 'supplies.db')) } catch (error) {
    if (error instanceof Refusal) broken = error.code
    console.error('数据打不开', error)
  }
  for (const [name, run] of Object.entries(calls)) ipcMain.handle(`/ipc/${name}`, async (event, input) => {
    try {
      if (event.senderFrame?.origin !== ORIGIN) throw new Refusal('FORBIDDEN') // #17
      return { data: await run(context, input) }
    } catch (error) {
      if (error instanceof Refusal) return { error: error.code }
      console.error(`/ipc/${name}`, error) // 磁盘满了、没有权限
      return { error: 'FAILED' }
    }
  })
  protocol.handle('app', page)
  // 摄像头、麦克风、定位、通知一概不给（#5）。要用哪个，在这里只放开那一个
  session.defaultSession.setPermissionRequestHandler((_contents, _permission, answer) => answer(false))
  session.defaultSession.setPermissionCheckHandler(() => false)

  const hidden = !!process.env.ORDEXA_HIDDEN // 只管窗口露不露面：跑测试时不抢人的屏幕
  win = new BrowserWindow({
    width: 900, height: 640, useContentSize: true, minWidth: 640, minHeight: 520, show: !hidden, // 去掉标题栏，里面最小是 640×480
    webPreferences: {
      preload: path.join(import.meta.dirname, 'preload.cjs'),
      additionalArguments: [`--calls=${Object.keys(calls)}`], // 登记过的才调得到
      contextIsolation: true, sandbox: true, nodeIntegration: false, webSecurity: true, // 都是默认值，写出来免得被关掉（#2 #3 #4 #6）。#8 到 #11 的开关不写，就是关着
    },
  })
  Menu.setApplicationMenu(Menu.buildFromTemplate(menu((name) => win?.webContents.send('/ipc/command', name))))
  win.loadURL(`${ORIGIN}/`)
}

app.enableSandbox() // #4
protocol.registerSchemesAsPrivileged([{ scheme: 'app', privileges: { standard: true, secure: true } }])
app.on('web-contents-created', (_event, contents) => {
  contents.on('will-navigate', (event) => event.preventDefault()) // 只有一页，哪儿也不去（#13）
  contents.on('will-attach-webview', (event) => event.preventDefault()) // #12
  contents.setWindowOpenHandler(() => ({ action: 'deny' })) // #14。要开外面的网址，写死网址再调 shell.openExternal（#15）
})
app.on('window-all-closed', () => app.quit())
app.on('will-quit', () => store?.close())
// 只开一个：第二个不碰数据，叫出第一个就退
if (app.requestSingleInstanceLock()) {
  app.on('second-instance', () => { if (win?.isMinimized()) win.restore(); if (win?.isVisible()) win.focus() })
  app.whenReady().then(start)
} else app.quit()
