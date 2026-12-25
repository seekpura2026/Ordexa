import type { Jobs } from '../jobs.ts'

export default {
  'requests.count': { every: 1, run: async () => console.log('后台任务在跑：requests.count') },
} satisfies Jobs
