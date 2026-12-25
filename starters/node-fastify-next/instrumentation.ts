// Next.js 准备好之前跑一次。把打包进页面的两样先收一遍：有两块重了名，网站就起不来，并说清是哪两个文件。
export async function register() {
  if (process.env.NEXT_RUNTIME !== 'nodejs') return
  await Promise.all([import('./lib/menu'), import('./lib/texts')])
}
