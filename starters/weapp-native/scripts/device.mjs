// 开发者工具和真机上看过没有。照 device-check.json 一条条核对：谁看的、哪天、什么手机、看的是哪个提交。少一样就是“没做”，退出 1。
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'

const root = path.resolve(import.meta.dirname, '..')
const list = JSON.parse(fs.readFileSync(path.join(root, 'device-check.json'), 'utf8'))
/** 看过以后小程序又改了，就不算看过。返回哪里不对。 */
function changed(commit) {
  try { return execFileSync('git', ['diff', '--name-only', commit, '--', 'miniprogram', 'package.json', 'project.config.json'], { cwd: root, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim() && `${commit} 之后小程序又改过` } catch { return `没有 ${commit} 这个提交` }
}
const todo = list.flatMap((one) => {
  const lost = Object.entries({ who: '谁看的', when: '哪天', device: '什么手机', commit: '看的是哪个提交' }).filter(([key]) => !one[key]).map(([, name]) => name)
  const why = lost.length === 4 ? '' : lost.length ? `没写${lost.join('、')}` : changed(one.commit) || (one.ok === true ? '' : `看了，没过：${one.note || '没写哪里不对'}`)
  return lost.length || why ? [`没做：${one.what}${why && `（${why}）`}\n    怎么看：${one.how}`] : []
})
if (todo.length) { console.error(`${todo.join('\n')}\n开发者工具和真机：${list.length} 条里 ${todo.length} 条没做。要负责人的 AppID 和微信号，办法在 README.md。`); process.exit(1) }
console.log(`开发者工具和真机：${list.length} 条都有人看过，看的就是现在这份代码。`)
