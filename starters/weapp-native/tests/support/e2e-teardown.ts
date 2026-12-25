import { connect } from 'node:net'

const answering = (port: string) => new Promise<boolean>((resolve) => {
  const probe = connect(Number(port), '127.0.0.1')
  probe.on('connect', () => { probe.destroy(); resolve(true) })
  probe.on('error', () => resolve(false))
})

export default async function teardown() {
  const ports = process.env.E2E_PORTS!.split(',')
  const alive = await Promise.all(ports.map(answering))
  // 网站在最后一条测试之后才倒下，没有哪条测试会失败，在这里说出来
  if (alive.includes(false)) throw new Error(`测试还没收尾，网站就自己停了：端口 ${ports.filter((_, n) => !alive[n]).join('、')}`)
}
