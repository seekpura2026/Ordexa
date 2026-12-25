// node scripts/on.mjs <目录> <端口>：在后台开出来，进程号记在 <目录>/pid，开好了才算完
import { spawn } from 'node:child_process'
import { writeFileSync } from 'node:fs'

const [dir, port] = process.argv.slice(2)
const child = spawn(process.execPath, ['scripts/serve.mjs', `${dir}/now`, port], { detached: true, stdio: 'ignore' })
child.unref()
writeFileSync(`${dir}/pid`, String(child.pid))
for (let i = 0; i < 50; i += 1) {
  if (await fetch(`http://127.0.0.1:${port}/`).then((r) => r.ok, () => false)) process.exit(0)
  await new Promise((done) => setTimeout(done, 100))
}
throw new Error(`5 秒还没开出来：${port}`)
