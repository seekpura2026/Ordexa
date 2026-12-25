import fs from 'node:fs'

// 每个端口一份数据。/api/title.woff 是给 wx.loadFontFace 试网址用的。
export default () => {
  let photo
  const items = ['A4 纸', '订书钉', '黑色签字笔', '便利贴', '文件夹', '回形针', '可擦写白板笔（粗头，附替换笔芯）'].map((name, n) => ({ id: String(n + 1), name, amount: [5, 2, 12, 3, 10, 1, 4][n], waiting: n === 6 }))
  return async (q, s) => {
    const say = (code, body) => { s.writeHead(code, { 'content-type': 'application/json' }); s.end(JSON.stringify(body)) }
    const parts = []
    for await (const part of q) parts.push(part)
    const body = Buffer.concat(parts)
    if (q.url === '/api/title.woff') {
      const [, data] = /base64,([^']+)/.exec(fs.readFileSync('miniprogram/utils/title-font.ts', 'utf8'))
      s.writeHead(200, { 'content-type': 'font/woff' })
      return s.end(Buffer.from(data, 'base64'))
    }
    if (q.url === '/api/phone') return say(200, { tail: JSON.parse(body).code === 'x7' ? '0137' : '？' })
    if (q.url === '/api/photo' && q.method === 'POST') { photo = body; return say(201, { bytes: body.length, type: q.headers['content-type'].split(';')[0], login: q.headers.cookie ?? '' }) }
    if (q.url === '/api/photo') { s.writeHead(200, { 'content-type': 'multipart/form-data' }); return s.end(photo) }
    if (q.url === '/api/month') return say(200, { items })
    if (q.url === '/api/take') {
      const { code } = JSON.parse(body)
      if (code !== 'CABINET-7') return say(400, { error: 'no_such_code' })
      items.push({ id: String(items.length + 1), name: '修正带', amount: 1, waiting: true })
      return say(201, items.at(-1))
    }
    return say(404, { error: 'not_found' })
  }
}
