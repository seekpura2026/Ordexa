// 网站启动时跑一次。先把各块登记的都收一遍：有两块重了名，网站就起不来，并说清是哪两个文件。
export async function register() {
  if (process.env.NEXT_RUNTIME !== 'nodejs') return
  await Promise.all([import('./lib/menu'), import('./lib/texts'), import('./lib/permissions')])
  const [{ jobs }, { runJobs }] = await Promise.all([import('./lib/jobs'), import('./lib/run-jobs')])
  runJobs(jobs)
}
