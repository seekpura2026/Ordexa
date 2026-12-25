// 原生菜单：程序能做的事这里全有。自己的命令交给页面做，和按钮走同一条路。
const mac = process.platform === 'darwin'
/** 系统自带的那些命令，Electron 只给英文名，这里写上中文。 @param {[string, string][]} rows */
const roles = (rows) => rows.map(([label, role]) => (role ? { label, role: /** @type {any} */ (role) } : { type: /** @type {const} */ ('separator') }))

/** @param {(name: string) => void} send @returns {import('electron').MenuItemConstructorOptions[]} */
export function menu(send) {
  /** @param {string} label @param {string} accelerator @param {string} name */
  const own = (label, accelerator, name) => ({ label, accelerator: `CmdOrCtrl+${accelerator}`, click: () => send(name) })
  return [
    ...(mac ? [{ label: '办公用品申领', submenu: roles([['关于', 'about'], ['', ''], ['隐藏', 'hide'], ['隐藏其他', 'hideOthers'], ['全部显示', 'unhide'], ['', ''], ['退出', 'quit']]) }] : []),
    { label: '文件', submenu: [own('新申领', 'N', 'new'), own('导出…', 'E', 'export'), ...roles([['', ''], ['关闭窗口', 'close'], ...(mac ? [] : [/** @type {[string, string]} */ (['退出', 'quit'])])])] },
    { label: '编辑', submenu: roles([['撤销', 'undo'], ['重做', 'redo'], ['', ''], ['剪切', 'cut'], ['拷贝', 'copy'], ['粘贴', 'paste'], ['全选', 'selectAll']]) },
    { label: '申领', submenu: [own('领到了／还没领到', 'D', 'receive')] },
    { label: '显示', submenu: roles([['放大', 'zoomIn'], ['缩小', 'zoomOut'], ['实际大小', 'resetZoom'], ['', ''], ['全屏', 'togglefullscreen']]) },
    { label: '窗口', submenu: roles([['最小化', 'minimize'], ['缩放', 'zoom']]) },
  ]
}
