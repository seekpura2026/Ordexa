// 打开系统自己用：自己的数据库、演示数据、正式构建、正式启动。按 Ctrl-C 停，数据库一起删掉。
// 端口用 E2E_PORT；没设就挑一个空的。
import { execFileSync } from 'node:child_process'
import { createServer } from 'node:net'
import { loadDemoData } from './demo-data.mjs'
import { serve } from './site.mjs'

/** 占一下再放开：别的网站占着这个端口时，在这里就报错，不会把它当成我们的。 */
function claim(port) {
  return new Promise((resolve, reject) => {
    const probe = createServer()
    probe.on('error', () => reject(new Error(`端口 ${port} 有人在用，关掉它，或者换一个 E2E_PORT`)))
    probe.listen(port, '127.0.0.1', () => {
      const chosen = probe.address().port
      probe.close(() => resolve(chosen))
    })
  })
}

const port = await claim(Number(process.env.E2E_PORT ?? 0))
if (!process.env.DATABASE_URL) execFileSync('docker', ['compose', '-f', 'compose.dev.yml', 'up', '-d', '--wait'], { stdio: 'inherit' })

process.exit(await serve('open', port, async (site) => {
  const accounts = await loadDemoData(site)
  console.log(`\n系统开着：${site.url}`)
  for (const { role, login, password } of accounts) console.log(`  ${role}：账号 ${login}，密码 ${password}`)
  if (accounts.length === 0) console.log('  没有账号（scripts/demo/ 里还没有哪一块返回账号）')
  for (const { name, url } of site.fakes) console.log(`  假的${name}服务在 ${url}，收到的都在这里看：${url}/received`)
  console.log(`  数据库，只在本机用：DATABASE_URL=${site.databaseUrl}`)
  console.log('按 Ctrl-C 停，数据库会一起删掉。跑测试、重新构建之前先停掉它。\n')
}))
