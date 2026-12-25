import { readFileSync } from 'node:fs'
import { expect } from 'vitest'
import { call, type Sent } from './api'
import { loginAs } from './login'

type Schema = { type?: string | string[]; format?: string }
type Operation = {
  operationId?: string
  'x-roles'?: Record<string, string>
  parameters?: { name?: string; in?: string; schema?: Schema }[]
  requestBody?: { content?: Record<string, unknown> }
}

const OPEN = '公开'
const LOGGED_IN = ['登录用户', '已登录', '所有登录用户', '所有人', '任何人', '全部', '全部角色', '所有角色'] // 登录了就能进

/** x-roles 里点名的角色；“员工、主管”是两个。 */
const namesIn = (operation: Operation) => Object.keys(operation['x-roles'] ?? {}).flatMap((key) => key.split(/[、,，/；;]/)).map((one) => one.trim()).filter(Boolean)

/** 照 package/design/api.json 的 x-roles，拿每个角色和没登录的，把点名的接口各真的调一次。
 *  没登录的要 401；登录了但不该进的要 403；该进的不能是这两个，也不能出错（5xx），400、404 都算进得去。
 *  发的是空内容和不存在的编号，不用造数据。先读参数、先查记录、后查角色的写法，不该进的会拿到 400、404，在这里就露出来。
 *  “只看自己的”“只看本部门的”它试不出来，另写测试。 */
export async function tryEveryRole(operations: string[]): Promise<void> {
  const { every, roles } = contract()
  if (operations.length === 0) throw new Error('tryEveryRole 要写接口的 operationId，一个都没写')
  const wrong: string[] = []
  for (const name of operations) {
    const found = every.get(name)
    if (!found) throw new Error(`package/design/api.json 里没有接口 ${name}`)
    const allowed = namesIn(found.operation)
    if (allowed.length === 0) throw new Error(`package/design/api.json 的 ${name} 没写 x-roles，不知道谁该进`)
    const open = allowed.includes(OPEN)
    const anyone = allowed.some((one) => LOGGED_IN.includes(one))
    for (const role of [null, ...roles]) {
      const enters = open || (role !== null && (anyone || allowed.includes(role)))
      const { url, sent } = request(found.path, found.operation, found.shared)
      // 每次都重新登录：试到“退出登录”这样的接口，也不影响下一个
      const headers = role === null ? {} : await loginAs(role)
      const got = await call(found.method, url, { ...sent, headers: { ...sent.headers, ...headers } }).then((reply) => reply.status, (error: Error) => `抛了错：${error.message}`)
      const wanted = enters ? '进得去' : role === null ? 401 : 403
      const fine = enters ? typeof got === 'number' && got !== 401 && got !== 403 && got < 500 : got === wanted
      if (!fine) wrong.push(`${name}（${found.method} ${found.path}），${role ?? '没登录'}：要${enters ? '' : ' '}${wanted}，得到 ${got}${hint(wanted, got)}`)
    }
  }
  if (wrong.length > 0) expect.fail(`有 ${wrong.length} 处和 x-roles 不一样：\n${wrong.map((line) => `- ${line}`).join('\n')}`)
}

function hint(wanted: number | string, got: number | string) {
  const early = got === 404 ? '查了记录' : got === 409 ? '看了状态' : got === 400 || got === 422 ? '读了参数' : ''
  if (typeof wanted !== 'number') return ''
  if (early) return `。多半是先${early}、后查角色，把查角色挪到最前面${got === 404 ? '；也可能还没有这个接口' : ''}`
  return typeof got === 'number' && got < 300 ? '。不该进的进去了' : ''
}

/** 合同里的全部接口，和出现过的全部角色。 */
function contract() {
  const { paths = {} } = JSON.parse(readFileSync('package/design/api.json', 'utf8')) as { paths?: Record<string, Record<string, unknown>> }
  const every = new Map<string, { method: string; path: string; operation: Operation; shared: Operation['parameters'] }>()
  const roles = new Set<string>()
  for (const [path, item] of Object.entries(paths)) {
    for (const method of ['get', 'post', 'put', 'patch', 'delete']) {
      const operation = item[method] as Operation | undefined
      if (!operation?.operationId) continue
      every.set(operation.operationId, { method: method.toUpperCase(), path, operation, shared: item.parameters as Operation['parameters'] })
      for (const role of namesIn(operation)) if (role !== OPEN && !LOGGED_IN.includes(role)) roles.add(role)
    }
  }
  return { every, roles }
}

/** 空的内容、不存在的编号。 */
function request(path: string, operation: Operation, shared: Operation['parameters'] = []): { url: string; sent: Sent } {
  const url = path.replace(/\{(\w+)\}/g, (_, name: string) => {
    const schema = [...(operation.parameters ?? []), ...shared].find((one) => one.in === 'path' && one.name === name)?.schema
    return schema?.format === 'uuid' ? '00000000-0000-4000-8000-000000000000' : '0'
  })
  const kinds = Object.keys(operation.requestBody?.content ?? {})
  if (kinds.length === 0) return { url, sent: {} }
  const json = kinds.find((kind) => kind.includes('json'))
  if (json) return { url, sent: { headers: { 'content-type': json }, body: '{}' } }
  if (kinds[0] === 'multipart/form-data') return { url, sent: { headers: { 'content-type': 'multipart/form-data; boundary=none' }, body: '--none--\r\n' } }
  return { url, sent: { headers: { 'content-type': kinds[0] }, body: '' } }
}
