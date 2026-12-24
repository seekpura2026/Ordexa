// 给测试用的小网站：严格 CSP、要登录的页、会 404 的页、一个空白页。
import http from 'node:http'
const csp = "default-src 'none'; style-src 'self'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'; require-trusted-types-for 'script'"
const page = (title, body) => `<!doctype html><html lang="zh"><head><meta charset="utf-8"><title>${title}</title></head><body><main><h1>${title}</h1>${body}</main></body></html>`
http.createServer((req, res) => {
  const url = new URL(req.url, 'http://x')
  const send = (code, html, more = {}) => { res.writeHead(code, { 'content-type': 'text/html; charset=utf-8', 'content-security-policy': csp, ...more }); res.end(html) }
  if (url.pathname === '/') return send(200, page('首页', '<p>你好</p>'))
  if (url.pathname === '/login') return send(303, '', { location: '/private', 'set-cookie': 'sid=1; HttpOnly; Path=/' })
  if (url.pathname === '/private') return /sid=1/.test(req.headers.cookie ?? '') ? send(200, page('我的申请', '<p>只有登录后能看</p>')) : send(303, '', { location: '/' })
  if (url.pathname === '/bad') return send(200, page('有问题的页', '<img src="/x.png"><button></button>'))
  return send(404, page('没有这一页', '<p>404</p>'))
}).listen(Number(process.env.E2E_PORT), '127.0.0.1')
