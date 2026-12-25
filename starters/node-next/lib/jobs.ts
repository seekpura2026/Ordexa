import { collect } from './collect'
import type { Jobs } from './run-jobs.ts'

// 后台任务：一块业务一个文件 lib/jobs/<块>.ts，这里自动收齐，网站启动时由 instrumentation.ts 开始跑。
export type { Jobs }

export const jobs = collect('后台任务', import.meta.glob<{ default: Jobs }>('/lib/jobs/*.ts', { eager: true }))
