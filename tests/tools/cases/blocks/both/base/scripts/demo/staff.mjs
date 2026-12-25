import pg from 'pg'

const PEOPLE = [['lilei', '李雷', '员工', '市场部'], ['hanmei', '韩梅', '员工', '财务部'], ['wangmin', '王敏', '主管', '市场部'], ['zhouqi', '周琪', '主管', '财务部'], ['zhaoqiang', '赵强', '行政', '行政部']]

export default async function ({ databaseUrl }) {
  const client = new pg.Client({ connectionString: databaseUrl })
  await client.connect()
  for (const row of PEOPLE) await client.query('insert into staff (login, name, role, department) values ($1, $2, $3, $4)', row)
  await client.end()
  return PEOPLE.map(([login, name, role, department]) => ({ role: `${role}（${department} ${name}）`, login, password: '不用密码' }))
}
