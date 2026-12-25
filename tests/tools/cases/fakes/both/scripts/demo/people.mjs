// 登录要验证码的，演示数据也从假服务里读
export default async function ({ url, fakes }) {
  await fetch(`${url}/api/code`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ phone: '13800000009' }) })
  const [sent] = await (await fetch(`${fakes.find(({ file }) => file === 'sms').url}/received`)).json()
  return [{ role: '员工', login: sent.body.phone, password: `验证码 ${sent.body.code}` }]
}
