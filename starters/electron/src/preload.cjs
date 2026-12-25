// 页面只看得到这两样，看不到 ipcRenderer（#20）。名字由 calls.js 登记，主进程传过来。
const { contextBridge, ipcRenderer } = require('electron')
const names = process.argv.find((one) => one.startsWith('--calls='))?.slice('--calls='.length).split(',') ?? []

contextBridge.exposeInMainWorld('desk', {
  /** @param {string} name @param {unknown} input */
  call: async (name, input) => {
    if (!names.includes(name)) throw new Error(`没登记的调用 /ipc/${name}：先写进 src/calls.js`)
    return ipcRenderer.invoke(`/ipc/${name}`, input)
  },
  /** 菜单里选了哪个命令。 @param {(name: string) => void} run */
  onCommand: (run) => { ipcRenderer.on('/ipc/command', (_event, name) => run(name)) },
})
