export const after = ['staff']

export default async function ({ url, accounts }) {
  for (const [login, item, quantity] of [['lilei', 'A4 纸', 5], ['hanmei', '订书机', 1]]) {
    if (!accounts.some((one) => one.login === login)) throw new Error(`没有账号 ${login}`)
    const cookie = (await fetch(`${url}/api/login`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ login }) })).headers.get('set-cookie').split(';')[0]
    const done = await fetch(`${url}/api/requests`, { method: 'POST', headers: { 'content-type': 'application/json', cookie }, body: JSON.stringify({ item, quantity }) })
    if (done.status !== 201) throw new Error(`提不了申请：${done.status} ${await done.text()}`)
  }
}
