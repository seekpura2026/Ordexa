import { startFakes } from '../../scripts/fakes.mjs'
import { copyTestDatabase } from '../../scripts/test-db.mjs'

// 每个测试文件之前先跑这里。从这里起，DATABASE_URL 和 ORDEXA_RUN 说的都是这个测试进程自己的。
const run = process.env.ORDEXA_RUN_ALL
const mine = `w${process.env.VITEST_POOL_ID}`
if (process.env.ORDEXA_RUN === run) { // 关了 isolate 时，同一个进程会来好几次
  process.env.DATABASE_URL = await copyTestDatabase('api', `api_${mine}`)
  process.env.ORDEXA_RUN = `${run}_${mine}`
  Object.assign(process.env, (await startFakes()).env) // 有 scripts/fakes/ 才有
}
