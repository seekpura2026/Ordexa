import { execFileSync } from 'node:child_process'
import { createTestDatabase, dropTestDatabase, runName } from '../../scripts/test-db.mjs'

// 中途被停掉时 Vitest 直接退出，不走 teardown；退出前只能做同步的事
const dropNow = () => { execFileSync(process.execPath, ['scripts/test-db.mjs', 'api'], { stdio: 'inherit' }) }

/** 建好、迁移好一个库当样板；每个测试进程照它复制自己的一份，见 worker-database.ts。 */
export async function setup() {
  process.env.ORDEXA_RUN = process.env.ORDEXA_RUN_ALL = runName
  process.once('exit', dropNow)
  process.env.DATABASE_URL = await createTestDatabase('api')
}

export async function teardown() {
  await dropTestDatabase('api')
  process.off('exit', dropNow)
}
