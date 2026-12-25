import { pool } from './db.ts'

/** 名字 → 每隔几秒做一次什么。做到一半断了，下次会再来：run 要能重复做。 */
export type Jobs = Record<string, { every: number; run: () => Promise<void> }>

/** 到点就做。开了几个实例时，同一件事同一刻只有一个在做；上一次没做完就跳过这一次；出错记下来，下次再试。 */
export function runJobs(jobs: Jobs): void {
  for (const [name, { every, run }] of Object.entries(jobs)) {
    if (!(every > 0)) throw new Error(`后台任务 ${name} 的 every 要写秒数`)
    let busy = false
    setInterval(async () => {
      if (busy) return
      busy = true
      try {
        await alone(name, run)
      } catch (error) {
        console.error(`后台任务 ${name} 这次没做成，下次再试：`, error)
      } finally {
        busy = false
      }
    }, every * 1000).unref()
  }
}

async function alone(name: string, run: () => Promise<void>) {
  const client = await pool().connect()
  let failure: Error | undefined
  try {
    const { rows } = await client.query('select pg_try_advisory_lock(hashtext($1)) as mine', [`job:${name}`])
    if (!rows[0].mine) return
    try {
      await run()
    } finally {
      await client.query('select pg_advisory_unlock(hashtext($1))', [`job:${name}`])
    }
  } catch (error) {
    failure = error as Error
    throw error
  } finally {
    client.release(failure) // 出过错的连接不还回去，锁跟着它一起放掉
  }
}
