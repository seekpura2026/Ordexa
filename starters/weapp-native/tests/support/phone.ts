import { readFileSync } from 'node:fs'
import path from 'node:path'
import { test, type Page } from '@playwright/test'

type Wx = WechatMiniprogram.Wx
/** 按钮的 open-type 也算：getPhoneNumber、chooseAvatar 这些。 */
type Button = 'getPhoneNumber' | 'getRealtimePhoneNumber' | 'chooseAvatar' | 'agreePrivacyAuthorization' | 'openSetting'
/** 只写用得到的几项就行。 */
type Some<T> = T extends (infer One)[] ? Some<One>[] : T extends object ? { [K in keyof T]?: Some<T[K]> } : T
/** wx 里这个接口成功时给什么。 */
type Answer<K> = K extends keyof Wx ? (Wx[K] extends (option: infer O) => unknown ? (NonNullable<O> extends { success?: (result: infer R) => void } ? Some<Omit<R, 'errMsg'>> : object) : object) : object
type No = '取消' | '不允许' | { errMsg: string }

const TYPES: Record<string, string> = { '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif', '.webp': 'image/webp', '.pdf': 'application/pdf', '.mp4': 'video/mp4' }
/** 手机里的一个文件，写在回答里该写临时路径的地方。真的内容，wx.uploadFile 会原样发出去。 */
export const file = (name: string) => ({ $file: { name: path.basename(name), type: TYPES[path.extname(name).toLowerCase()] ?? 'application/octet-stream', data: readFileSync(name).toString('base64') } }) as unknown as string

const listening = new WeakSet<Page>()
let count = 0
/**
 * 先说好手机怎么答，再去点。一次说好只答一次；没说好就调的，替身停下来报名字。
 *   await phone(page, 'scanCode', { result: 'CABINET-7' })
 *   await phone(page, 'requestPayment', '取消')
 *   await phone(page, 'getLocation', '不允许')
 *   await phone(page, 'chooseMedia', { type: 'image', tempFiles: [{ tempFilePath: file('tests/files/a.png'), size: 1024, fileType: 'image' }] })
 *   await phone(page, 'getPhoneNumber', { code: 'x' })      // <button open-type="getPhoneNumber">
 * 这只说明我们的代码接住了这个回答，不说明手机真的会这样答。答过的，截图最上面和测试报告里都写着。
 */
export async function phone<K extends keyof Wx | Button>(page: Page, name: K, answer: Answer<K> | No) {
  if (!listening.has(page)) {
    listening.add(page)
    page.on('console', (message) => { if (message.text().startsWith('[phone] ')) test.info().annotations.push({ type: '测试替手机答的', description: message.text().slice(8) }) })
  }
  const refused = answer === '取消' ? { errMsg: `${name}:fail cancel` } : answer === '不允许' ? { errMsg: name.startsWith('get') && /Phone/.test(name) ? `${name}:fail user deny` : `${name}:fail auth deny` } : answer
  const item = { name, ...(typeof refused === 'object' && 'errMsg' in refused ? { errMsg: refused.errMsg } : { value: answer }) }
  const put = ({ id, item }: { id: string; item: object }) => {
    if (location.protocol === 'about:' || sessionStorage.getItem(id)) return
    sessionStorage.setItem(id, '1')
    sessionStorage.setItem('preview-phone', JSON.stringify([...JSON.parse(sessionStorage.getItem('preview-phone') ?? '[]') as object[], item]))
  }
  const given = { id: `preview-phone-${++count}`, item }
  await page.addInitScript(put, given) // 还没打开网址的，打开时放进去
  if (page.url() !== 'about:blank') await page.evaluate(put, given)
  const own = page.url() === 'about:blank' ? '' : await page.evaluate(() => (globalThis as unknown as { preview: { own(): string } }).preview.own())
  if (own) throw new Error(`wx.${own} 替身自己会做，不用替它答`)
}
