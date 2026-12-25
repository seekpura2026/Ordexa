// WXS 和 JS 有两处不一样：constructor 是名字（'Array'），getRegExp('\d') 里的反斜杠不用写两遍。
// 另外 glass-easel 的插件 1.3.0 登记 wxs 时去掉了后缀，wxs 里互相 require 也要跟着去掉，并让 webpack 知道这层依赖。
module.exports = function (src) {
  const more = [...src.matchAll(/require\(\s*['"]([^'"]+\.wxs)['"]\s*\)/g)].map((m) => m[1])
  this.more = more
  return src.replace(/\.constructor(\s*[!=]==?\s*['"])/g, '.constructor.name$1')
    .replace(/getRegExp\(\s*(['"])((?:\\.|(?!\1).)*)\1/g, (_, q, body) => `getRegExp(${q}${body.replace(/\\(?!\\)/g, '\\\\')}${q}`)
    .replace(/(require\(\s*['"][^'"]+)\.wxs(['"]\s*\))/g, '$1$2')
}
