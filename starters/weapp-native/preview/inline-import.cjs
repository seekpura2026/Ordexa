// wxss 的 @import 就地展开（glass-easel 的 webpack 插件 1.3.0 还不认）。
const fs = require('node:fs'), path = require('node:path')
const seen = (file, text, root, add) => text.replace(/@import\s+(?:url\()?['"]([^'"]+)['"]\)?\s*;?/g, (_, p) => {
  const at = path.resolve(p.startsWith('/') ? root : path.dirname(file), p.replace(/^\//, ''))
  add(at); return seen(at, fs.readFileSync(at, 'utf8'), root, add)
})
module.exports = function (src) { return seen(this.resourcePath, src, this.getOptions().root, (f) => this.addDependency(f)) }
