// node scripts/serve.mjs <目录> <端口>：静态文件；没有的网址回 404 和 404.html
import { existsSync, readFileSync, statSync } from 'node:fs'
import { createServer } from 'node:http'
import path from 'node:path'

const [root, port] = process.argv.slice(2)
const types = { '.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8' }
createServer((request, response) => {
  const name = path.normalize(decodeURIComponent(new URL(request.url, 'http://x').pathname))
  const found = [name, `${name}.html`, path.join(name, 'index.html')].map((one) => path.join(root, one)).find((one) => existsSync(one) && statSync(one).isFile())
  const missing = path.join(root, '404.html')
  response.writeHead(found ? 200 : 404, { 'content-type': types[path.extname(found ?? missing)] ?? 'application/octet-stream' })
  response.end(found ? readFileSync(found) : existsSync(missing) ? readFileSync(missing) : '没有这一页')
}).listen(Number(port), '127.0.0.1')
