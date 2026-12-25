import pg from 'pg'
import { pool } from './db.ts'

/** 名字 → 每隔几秒做一次什么。run 要能重复做：做到一半断了，下次会从头再来。 */
export type Jobs = Record<string, { every: number; run: () => Promise<void> }>

/** 一个实例同时最多做几件，多的排队。网站的连接池有 10 个，这样再多任务到点，也给网站留着连接。
 *  所以一件 run 里同时用的连接不要超过 2 个；要做很久的，拆成一次做一小批，不然后面的都等它。 */
const AT_ONCE = 3

/** 到点就做。开了几个实例时，同一件事同一刻只有一个在做；上一次没做完就跳过这一次；出错记下来，下次再试。
 *  返回的函数用来停：不再开始新的，等手上的做完。 */
export function runJobs(jobs: Jobs): () => Promise<void> {
  // 锁另用自己的几个连接，不占网站的。拿到一个才能做，所以它也管着同时做几件；断了的，下次自动换新的
  let locks: pg.Pool | undefined
  const lockPool = () => { // 第一次到点才建：构建镜像时没有库的地址
    if (locks) return locks
    locks = new pg.Pool({ ...pool().options, max: AT_ONCE, connectionTimeoutMillis: 0, allowExitOnIdle: true })
    locks.on('error', () => {}) // 闲着的连接断了不要紧，下次换新的
    return locks
  }
  let stopped = false
  const timers = Object.entries(jobs).map(([name, { every, run }]) => {
    if (!(every > 0)) throw new Error(`后台任务 ${name} 的 every 要写秒数`)
    let busy = false
    return setInterval(async () => {
      if (busy) return
      busy = true
      try {
        await alone(lockPool(), name, async () => { if (!stopped) await run() })
      } catch (error) {
        console.error(`后台任务 ${name} 这次没做成，下次再试：`, error)
      } finally {
        busy = false
      }
    }, every * 1000).unref()
  })
  return async () => {
    stopped = true
    for (const timer of timers) clearInterval(timer)
    await locks?.end()
  }
}

/** 拿到锁才做；别的实例正在做，就算了。做到一半锁的连接断了，锁就没了：这一次照样做完，不重来，
 *  可这段时间别的实例可能也开始做同一件。绝不能做两遍的，由 run 自己在库里守住（唯一约束、带条件的更新）。 */
async function alone(locks: pg.Pool, name: string, run: () => Promise<void>) {
  const client = await locks.connect()
  let broken: Error | undefined
  const cut = (error: Error) => {
    if (broken) return // 断一次，pg 会报两遍
    broken = error
    console.error(`后台任务 ${name} 的锁断了，这一次照样做完：${error.message}`)
  }
  client.on('error', cut)
  try {
    const { rows } = await client.query('select pg_try_advisory_lock(hashtext($1)) as mine', [`job:${name}`])
    if (!rows[0].mine) return
    try {
      await run()
    } finally {
      if (!broken) await client.query('select pg_advisory_unlock(hashtext($1))', [`job:${name}`]).catch((error: Error) => { broken = error })
    }
  } catch (error) {
    broken ??= error as Error
    throw error
  } finally {
    client.off('error', cut)
    client.release(broken) // 出过错的连接不留着，锁跟着它一起放掉
  }
}
