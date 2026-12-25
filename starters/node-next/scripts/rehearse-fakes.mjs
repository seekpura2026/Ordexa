// 部署演练里的假服务。不带参数：都开起来，在演练的容器里跑；env：打印网站要的变量，给 sh 用；received <名字>：打印它收到的。
import { received, startFakes } from './fakes.mjs'

const [what, file] = process.argv.slice(2), first = 4001 // 容器里只有它们，端口从 4001 往后排
if (what === 'received') console.log(JSON.stringify(await received(file)))
else if (what === 'env') {
  const { env, list, stop } = await startFakes()
  delete env.ORDEXA_FAKES // 这台机器上的端口，容器里用不上
  list.forEach((one, n) => { env[one.env] = `http://fakes:${first + n}` })
  for (const [key, value] of Object.entries(env)) console.log(`export ${key}='${value.replaceAll("'", "'\\''")}'`)
  await stop()
} else await startFakes({ run: process.env.ORDEXA_RUN, siteUrl: 'http://app:3000', first })
