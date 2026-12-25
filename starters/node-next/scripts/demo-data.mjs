// 演示数据：open.mjs 开好网站之后调用它。一块业务一个文件 scripts/demo/<块>.mjs，这里自动收齐；加一块不改这个文件。
//
// 每个文件：
//   export const after = ['staff']                 要先有哪几块的数据，写文件名；不用等就不写
//   export default async function ({ url, databaseUrl, accounts, fakes }) { … return [{ role, login, password }] }
//
// accounts 是前面几块已经放好的账号，拿来登录；自己放了新账号才返回，会打印给人看。
// fakes 是开着的假服务 [{ file, name, url }]：登录要验证码的，去它的 url + '/received' 里读。
// 该有的：每个角色一个账号，只看本部门的角色放两个人、两个部门；每种对象在每个状态各有几个，让人一打开就能看到真的内容。
// 照产品自己的办法建：调用 url 上的正式接口（先登录，再提交、审批……），不要直接往表里插。
// 只有产品自己也建不出来的第一个账号，才用 databaseUrl。
import { readdir } from 'node:fs/promises'

const folder = new URL('./demo/', import.meta.url)

/** @param {{ url: string, databaseUrl: string, fakes: { file: string, name: string, url: string }[] }} site
 *  @returns {Promise<{ role: string, login: string, password: string }[]>} 打印给人看的账号 */
export async function loadDemoData(site) {
  const files = await readdir(folder).catch((error) => { if (error.code === 'ENOENT') return []; throw error })
  const parts = new Map()
  for (const file of files.filter((name) => /\.m[jt]s$/.test(name)).sort()) {
    const name = file.replace(/\.m[jt]s$/, '')
    const { default: load, after = [] } = await import(new URL(file, folder).href)
    if (typeof load !== 'function') throw new Error(`演示数据：scripts/demo/${file} 没有 export default 一个函数`)
    parts.set(name, { file: `scripts/demo/${file}`, load, after })
  }
  const accounts = []
  const from = new Map()
  for (const { file, load } of inOrder(parts)) {
    let made
    try {
      made = await load({ ...site, accounts: [...accounts] }) ?? []
    } catch (error) {
      throw new Error(`演示数据：${file} 没放成：${error.message}`, { cause: error })
    }
    for (const account of made) {
      if (from.has(account.login)) throw new Error(`演示数据里有两个账号“${account.login}”：${from.get(account.login)} 和 ${file}。改掉其中一个`)
      from.set(account.login, file)
      accounts.push(account)
    }
  }
  return accounts
}

/** 先放别人要用的，其余照文件名。 */
function inOrder(parts) {
  const done = []
  const visit = (name, path) => {
    const part = parts.get(name)
    if (!part) throw new Error(`演示数据：${parts.get(path.at(-1)).file} 的 after 写了 ${name}，没有 scripts/demo/${name}.mjs`)
    if (path.includes(name)) throw new Error(`演示数据：${[...path.slice(path.indexOf(name)), name].join(' → ')} 互相等`)
    if (done.includes(part)) return
    for (const other of part.after) visit(other, [...path, name])
    done.push(part)
  }
  for (const name of parts.keys()) visit(name, [])
  return done
}
