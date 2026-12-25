import { collect } from '../lib/collect.ts'
import type { Jobs } from '../lib/run-jobs.ts'
import { filesIn } from './files.ts'

// 后台任务：一块业务一个文件 server/jobs/<块>.ts，这里自动收齐，网站启动后由 index.ts 开始跑。
export type { Jobs }

export const jobs = collect('后台任务', await filesIn<{ default: Jobs }>('jobs'))
