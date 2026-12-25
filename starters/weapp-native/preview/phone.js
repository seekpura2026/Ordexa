// 扫码、付款、选图这些，只有手机和微信答得上来。测试先用 tests/support/phone.ts 的 phone() 说好怎么答，这里照着答，一次说好只答一次。
// 答过什么，屏幕最上面写着“测试替手机答了：…”，截图里看得见；控制台也说一句，phone() 把它记进测试报告。
const ASKED = 'preview-phone', DONE = 'preview-phone-done' // 放 sessionStorage：换页、刷新都还在，也不会被 wx.clearStorageSync 清掉
const read = (key) => JSON.parse(sessionStorage.getItem(key) ?? '[]')
const queued = () => read(ASKED)
export const promised = (name) => queued().some((one) => one.name === name)
export const names = () => queued().map((one) => one.name)

/** 测试给的文件变成手机里的临时文件：网址能给 <image> 用，也能给 wx.uploadFile 用。 */
export const temporary = (blob, name) => `${URL.createObjectURL(blob)}#${encodeURIComponent(name)}`
const revive = (value) => {
  if (Array.isArray(value)) return value.map(revive)
  if (!value || typeof value !== 'object') return value
  if (value.$file) { const { name, type, data } = value.$file; return temporary(new Blob([Uint8Array.from(atob(data), (c) => c.charCodeAt(0))], { type }), name) }
  return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, revive(v)]))
}
export function show() {
  const all = read(DONE), el = document.querySelector('#told')
  el.hidden = !all.length
  el.textContent = `测试替手机答了：${all.join('、')}`
}
/** 取一个说好的回答：{ value } 或 { errMsg }。没说好就是 undefined。 */
export function take(name) {
  const all = queued(), at = all.findIndex((one) => one.name === name)
  if (at < 0) return undefined
  const [{ value, errMsg }] = all.splice(at, 1)
  sessionStorage.setItem(ASKED, JSON.stringify(all))
  sessionStorage.setItem(DONE, JSON.stringify([...read(DONE), errMsg ? `${name}（没成）` : name]))
  show()
  console.info(`[phone] ${name} ${errMsg ?? JSON.stringify(value, (key, v) => (v?.$file ? `文件 ${v.$file.name}` : v))}`)
  return errMsg ? { errMsg } : { value: revive(value) }
}
