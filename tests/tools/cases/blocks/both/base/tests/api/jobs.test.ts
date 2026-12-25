import { setTimeout as sleep } from 'node:timers/promises'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { pool } from '@/lib/db'
import { runJobs, type Jobs } from '@/lib/run-jobs'

const wrong: string[] = []
const stops: (() => Promise<void>)[] = []
const start = (jobs: Jobs) => stops.push(runJobs(jobs))

beforeEach(() => {
  wrong.length = 0
  vi.spyOn(console, 'error').mockImplementation((...said: unknown[]) => { wrong.push(said.map(String).join(' ')) })
})
afterEach(async () => {
  for (const stop of stops.splice(0)) await stop()
})

test('B-421 同一秒到点的任务比连接池多两件，全都做成，网站照样查得到', async () => {
  const count = pool().options.max! + 2
  const done = new Set<string>()
  start(Object.fromEntries(Array.from({ length: count }, (_, n) => [`many.${n}`, {
    every: 1, run: async () => { await pool().query('select pg_sleep(0.3)'); done.add(`many.${n}`) },
  }])))
  await sleep(1050) // 都到点了
  const slowest = { ms: 0 }
  const end = performance.now() + 4000
  while (done.size < count && performance.now() < end) {
    const begin = performance.now()
    await pool().query('select 1').catch((error: Error) => wrong.push(`网站的查询：${error.message}`))
    slowest.ms = Math.max(slowest.ms, performance.now() - begin)
    await sleep(20)
  }
  expect(wrong).toEqual([])
  expect(done.size).toBe(count)
  expect(slowest.ms).toBeLessThan(1000)
})

test('B-422 两个实例同时跑，同一件事同一刻只有一个在做', async () => {
  let now = 0
  let most = 0
  let times = 0
  const jobs: Jobs = { 'alone.count': { every: 0.2, run: async () => {
    now += 1
    most = Math.max(most, now)
    await sleep(150)
    now -= 1
    times += 1
  } } }
  start(jobs)
  start(jobs)
  await sleep(2000)
  expect(most).toBe(1)
  expect(times).toBeGreaterThan(3)
  expect(wrong).toEqual([])
})

test('B-423 做到一半，捏着锁的连接断了：网站不倒，这次做完，下次照常', async () => {
  let started = 0
  let done = 0
  start({ 'cut.off': { every: 0.2, run: async () => { started += 1; await sleep(300); done += 1 } } })
  await vi.waitFor(() => expect(started).toBe(1), 2000)
  const { rowCount } = await pool().query("select pg_terminate_backend(pid) from pg_locks where locktype = 'advisory' and database = (select oid from pg_database where datname = current_database())")
  expect(rowCount).toBe(1)
  await vi.waitFor(() => expect(done).toBeGreaterThanOrEqual(3), 4000)
  expect(wrong).toHaveLength(1)
  expect(wrong[0]).toContain('cut.off 的锁断了')
})
