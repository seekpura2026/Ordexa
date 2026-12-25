// 小程序的 .ts 去掉类型就是 JS：只许能直接擦掉的写法，tsconfig.json 里的 erasableSyntaxOnly 管着。
process.removeAllListeners('warning') // Node 每次都要说这是实验功能
module.exports = (src) => require('node:module').stripTypeScriptTypes(src)
