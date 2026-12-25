// 自己写的 wxml 有没有标签没闭合、属性写坏。用 glass-easel 自己的编译器看，它的每一条提醒都当错。
// 官方编译会放过一种：文件写到结尾，最外层少一个 </view>，它不报错，自己补上。所以 scripts/compile.cjs 也用这一份。
const fs = require('node:fs'), path = require('node:path')
const { TmplGroup } = require('glass-easel-template-compiler')

module.exports = (home) => fs.readdirSync(home, { recursive: true }).map(String)
  .filter((name) => name.endsWith('.wxml') && !/^(miniprogram_npm|__builtin)[\\/]/.test(name)).sort()
  .flatMap((name) => {
    const group = new TmplGroup()
    const found = group.addTmpl(name.replace(/\.wxml$/, ''), fs.readFileSync(path.join(home, name), 'utf8')) ?? []
    return found.map((one) => `${name} 第 ${one.startLine + 1} 行：${{ 'missing end tag': '这个标签没有闭合', 'invalid end tag': '多出来的结束标签' }[one.message] ?? one.message}`)
  })
