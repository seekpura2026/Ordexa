export const after = ['staff']

export default async function ({ url }) {
  const cookie = (await fetch(`${url}/api/login`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ login: 'zhaoqiang' }) })).headers.get('set-cookie').split(';')[0]
  const done = await fetch(`${url}/api/suppliers`, { method: 'POST', headers: { 'content-type': 'application/json', cookie }, body: JSON.stringify({ name: '晨光文具批发部' }) })
  if (done.status !== 201) throw new Error(`加不了供应商：${done.status} ${await done.text()}`)
}
