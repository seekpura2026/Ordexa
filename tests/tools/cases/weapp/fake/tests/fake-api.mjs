// 照 tests/tools/cases/blocks 那个后端的样子回话。每个端口一份数据。
export default () => {
  const sessions = new Map(), rows = [{ id: '1', item: '可擦写白板笔（黑色，粗头，每盒十二支，附替换笔芯）', quantity: 99, name: '李雷' }]
  return async (q, s) => {
    const say = (code, body, more) => { s.writeHead(code, { 'content-type': 'application/json', ...more }); s.end(JSON.stringify(body)) }
    let text = ''
    for await (const part of q) text += part
    const body = text ? JSON.parse(text) : {}, who = sessions.get(/session=([\w-]+)/.exec(q.headers.cookie ?? '')?.[1])
    if (q.url === '/api/login') {
      if (body.login !== '员工') return say(400, { error: 'bad_login' })
      const session = crypto.randomUUID()
      sessions.set(session, '李雷')
      return say(200, {}, { 'set-cookie': `session=${session}; Path=/; HttpOnly` })
    }
    if (q.url !== '/api/requests') return say(404, { error: 'not_found' })
    if (!who) return say(401, { error: 'no' })
    if (q.method === 'GET') return say(200, { items: rows })
    if (!Number.isInteger(body.quantity) || body.quantity < 1) return say(400, { error: 'bad_request' })
    rows.unshift({ id: String(rows.length + 1), item: body.item, quantity: body.quantity, name: who })
    return say(201, rows[0])
  }
}
