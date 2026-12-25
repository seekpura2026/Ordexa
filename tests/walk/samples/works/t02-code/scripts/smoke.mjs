const [base] = process.argv.slice(2)
for (const [where, status, text] of [['/', 200, '海报作品'], ['/works/cup', 200, '纸杯'], ['/no-such', 404, '没有这一页']]) {
  const answer = await fetch(base + where)
  if (answer.status !== status || !(await answer.text()).includes(text)) throw new Error(`${where} 不对：${answer.status}`)
}
