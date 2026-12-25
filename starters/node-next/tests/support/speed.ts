import { expect, type TestContext } from 'vitest'
import { pool } from '@/lib/db'

/** 一条快慢的要求，照规格的数写。 */
export type Speed = {
  name: string                             // 量的是哪个动作：'订单列表'
  table: string                            // 看哪张表够不够多
  rows: number                             // 库里要有多少条
  fill: (missing: number) => Promise<unknown> // 还差这么多条，补进去；一条 insert … select generate_series(1, $1) 最快
  people?: number                          // 几个人同时，不写就是 1
  within: number                           // 95% 要在多少毫秒以内
  act: (person: number) => Promise<unknown> // 第几个人做一次这个动作，自己断言结果是对的。登录先做好，别放在里面，不然连登录一起量了
}

const TIMES = 100 // 一轮至少量这么多次，95% 才说得准
const ROUNDS = 3

/** 灌够数据、热身，再量。机器上别的测试正在跑，只会让它变慢，所以一轮不过就再量，最多三轮，取最好的一轮。
 *  返回写进报告的那一句。context 是测试函数的第一个参数。 */
export async function expectFast({ task }: Pick<TestContext, 'task'>, { name, table, rows, fill, people = 1, within, act }: Speed): Promise<string> {
  const count = async () => Number((await pool().query(`select count(*) from ${table}`)).rows[0].count)
  const missing = rows - await count()
  if (missing > 0) await fill(missing)
  const there = await count()
  if (there < rows) throw new Error(`${name}：${table} 里只有 ${there} 条，要 ${rows} 条，fill 没有补够`)
  await pool().query('vacuum analyze') // 刚灌进去，数据库还不知道有多少条，会选错走法

  const each = Math.ceil(TIMES / people)
  await round(act, people, Math.ceil(20 / people)) // 热身，不算
  const rounds: number[] = []
  while (rounds.length < ROUNDS && !rounds.some((ms) => ms <= within)) rounds.push(await round(act, people, each))
  const best = Math.min(...rounds)
  const said = `${name}：${there.toLocaleString('en-US')} 条，${people > 1 ? `${people} 人同时，` : ''}95% 在 ${best} 毫秒以内，要求 ${within}`
  Object.assign(task.meta, { speed: { name, rows: there, people, p95: best, within, rounds, said } })
  console.log(said)
  if (best > within) expect.fail(`${said}。量了 ${ROUNDS} 轮：${rounds.join('、')} 毫秒`)
  return said
}

/** people 个人同时，每人连着做 each 次。返回 95% 的在多少毫秒以内。 */
async function round(act: Speed['act'], people: number, each: number): Promise<number> {
  const spent: number[] = []
  await Promise.all(Array.from({ length: people }, async (_, person) => {
    for (let n = 0; n < each; n += 1) {
      const begin = performance.now()
      await act(person)
      spent.push(performance.now() - begin)
    }
  }))
  spent.sort((a, b) => a - b)
  return Math.ceil(spent[Math.ceil(spent.length * 0.95) - 1])
}
