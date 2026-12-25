// 把 miniprogram/ 原样的代码编译成浏览器能开的网页，只给测试和看效果用。不是微信的编译结果，微信认不认看 scripts/compile.cjs。
import fs from 'node:fs'
import path from 'node:path'
import { createRequire } from 'node:module'
import { pathToFileURL } from 'node:url'
import webpack from 'webpack'
import { builtins, files, unknown } from './builtins.mjs'

const need = createRequire(import.meta.url)
const { GlassEaselMiniprogramWebpackPlugin: Plugin, GlassEaselMiniprogramWxmlLoader: wxml, GlassEaselMiniprogramWxssLoader: wxss, GlassEaselMiniprogramWxsLoader: wxs } = need('glass-easel-miniprogram-webpack-plugin')
const broken = need('./wxml.cjs')
const root = path.resolve(import.meta.dirname, '..'), work = path.join(root, '.preview'), code = path.join(work, 'code')
export const out = path.join(work, 'dist'), assets = code
const json = (file) => { try { return JSON.parse(fs.readFileSync(file, 'utf8')) } catch (e) { throw new Error(`${path.relative(root, file)} 读不出来：${e.message}`) } }
const text = (file) => fs.readFileSync(file, 'utf8')

export async function build() {
  fs.rmSync(work, { recursive: true, force: true })
  fs.cpSync(path.join(root, 'miniprogram'), code, { recursive: true })
  fs.writeFileSync(path.join(work, 'package.json'), '{}') // 我们的 package.json 写着 type: module，编译出来的代码不是
  for (const name of Object.keys(json(path.join(root, 'package.json')).dependencies ?? {})) { // 和“构建 npm”一样：有 miniprogram 字段的整个抄进 miniprogram_npm
    const home = path.join(root, 'node_modules', name), dist = json(path.join(home, 'package.json')).miniprogram
    fs.rmSync(path.join(code, 'miniprogram_npm', name), { recursive: true, force: true }) // 官方编译留下的那份
    if (dist) fs.cpSync(path.join(home, dist), path.join(code, 'miniprogram_npm', name), { recursive: true })
  }
  for (const name of Object.keys(builtins)) {
    const folder = path.join(code, '__builtin', name)
    fs.mkdirSync(folder, { recursive: true })
    for (const [file, body] of Object.entries(files(name))) fs.writeFileSync(path.join(folder, file), body)
  }

  // 从页面出发，找出真的用到的组件；没用到的删掉它的 json，插件就不编它
  const app = json(path.join(code, 'app.json')), wrong = broken(code)
  if (app.tabBar?.custom) wrong.push('app.json 的 tabBar.custom：浏览器替身没有自定义底部栏')
  const paths = [...app.pages, ...(app.subPackages ?? app.subpackages ?? []).flatMap((s) => s.pages.map((p) => path.posix.join(s.root, p)))]
  const used = new Set(Object.keys(builtins).map((n) => `__builtin/${n}/index`))
  const resolve = (ref, by) => {
    const tries = ref.startsWith('/') ? [ref.slice(1)] : [path.posix.join(path.posix.dirname(by), ref), `miniprogram_npm/${ref}`]
    for (const t of tries) for (const p of [t, `${t}/index`]) if (fs.existsSync(path.join(code, p + '.json'))) return p
    wrong.push(`找不到组件：${by}.json 里的 ${ref}`)
  }
  const links = (all, by) => {
    const found = Object.entries(all ?? {}).map(([tag, ref]) => [tag, resolve(ref, by)]).filter(([, p]) => p)
    for (const [, p] of found) follow(p)
    return Object.fromEntries(found.map(([tag, p]) => [tag, '/' + p]))
  }
  const follow = (comp) => {
    if (used.has(comp)) return
    used.add(comp)
    const file = path.join(code, comp + '.json'), it = fs.existsSync(file) ? json(file) : {}
    it.usingComponents = links(it.usingComponents, comp)
    fs.writeFileSync(file, JSON.stringify(it))
  }
  const shared = links(app.usingComponents, 'app')
  const pages = Object.fromEntries(paths.map((p) => {
    if (!fs.existsSync(path.join(code, p + '.wxml'))) { wrong.push(`app.json 写了 ${p}，没有 ${p}.wxml`); return [p, {}] }
    follow(p)
    const own = { ...app.window, ...json(path.join(code, p + '.json')) }
    return [p, { title: own.navigationBarTitleText ?? '', custom: own.navigationStyle === 'custom', reach: own.onReachBottomDistance ?? 50 }]
  }))
  const walk = (dir) => fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => e.isDirectory() ? walk(path.join(dir, e.name)) : [path.join(dir, e.name)])
  for (const file of walk(code)) { const name = path.relative(code, file).replace(/\.json$/, ''); if (file.endsWith('.json') && name !== 'app' && !used.has(name)) fs.rmSync(file) }

  // 用到了替身没有的内置组件，就停；自己写的页面里，属性和事件也要认得
  const known = new Set([...Object.keys(builtins), 'block', 'slot', 'wxs', 'template', 'import', 'include'])
  for (const comp of used) if (!comp.startsWith('__builtin')) {
    const own = json(path.join(code, comp + '.json')), tags = { ...shared, ...own.componentGenerics, ...own.usingComponents }, seen = new Set()
    const read = (file) => {
      if (seen.has(file) || !fs.existsSync(file)) return
      seen.add(file)
      const name = path.relative(code, file), body = text(file).replace(/<!--[\s\S]*?-->/g, '').replace(/<wxs[^>]*>[\s\S]*?<\/wxs>/g, '')
      for (const [, tag, rest] of body.matchAll(/<([a-z][\w-]*)((?:\s+[^\s"'=<>/]+(?:\s*=\s*(?:"[^"]*"|'[^']*'))?)*)/g)) {
        if (tag === 'import' || tag === 'include') { const src = /src\s*=\s*["']([^"']+)/.exec(rest)?.[1]; if (src) read(src.startsWith('/') ? path.join(code, src) : path.resolve(path.dirname(file), src)) }
        if (tag in tags) continue
        if (!known.has(tag)) wrong.push(`${name}：<${tag}> 没在 usingComponents 里登记，浏览器替身里也没有这个内置组件`)
        else if (tag in builtins && !comp.startsWith('miniprogram_npm')) wrong.push(...unknown(tag, rest).map((what) => `${name}：浏览器替身不认 ${what}`))
      }
    }
    read(path.join(code, comp + '.wxml'))
  }
  if (wrong.length) throw new Error([...new Set(wrong)].join('\n') + (wrong.some((w) => w.includes('替身')) ? '\n要用就在 preview/builtins.mjs 和 preview/behave.js 里补上，补不出的只能在开发者工具、真机里看。' : ''))

  // 替身写进每个组件自己的 json，不写进全局：不然替身里的 <input> 会一层层套自己
  const stand = Object.fromEntries(Object.keys(builtins).map((n) => [n, `/__builtin/${n}/index`]))
  for (const comp of used) if (!comp.startsWith('__builtin')) { const file = path.join(code, comp + '.json'), it = json(file); fs.writeFileSync(file, JSON.stringify({ ...it, usingComponents: { ...stand, ...shared, ...it.usingComponents } })) }
  fs.writeFileSync(path.join(code, 'app.json'), '{}')
  // 开发版的接口地址，在替身里就是这个网站自己；别的域名都当成没登记过
  const { hosts } = await import(pathToFileURL(path.join(root, 'miniprogram/utils/config.ts')).href)
  const tab = app.tabBar ?? {}
  const settings = {
    pages, home: paths[0], hosts: [new URL(hosts.develop).origin], info: { lib: json(path.join(root, 'project.config.json')).libVersion },
    tabs: (tab.list ?? []).map((t) => ({ path: t.pagePath, text: t.text, icon: t.iconPath && '/' + t.iconPath, color: tab.color ?? '#555555', selected: tab.selectedColor ?? '#000000' })),
  }
  const config = path.join(work, 'config.js')
  fs.writeFileSync(config, Object.entries(settings).map(([k, v]) => `export const ${k}=${JSON.stringify(v)}`).join('\n'))

  const here = (name) => path.join(root, 'preview', name)
  const stats = await new Promise((done, fail) => webpack({
    mode: 'development', devtool: false, context: root, entry: here('main.js'),
    output: { path: out, filename: 'preview.js', publicPath: '/' },
    resolve: { extensions: ['.ts', '.js'], alias: { 'preview-config': config, 'preview-behave': here('behave.js'), code }, modules: ['miniprogram_npm', path.join(root, 'node_modules')], symlinks: false },
    module: { rules: [
      { test: /\.ts$/, use: here('strip-types.cjs') },
      { test: /\.wxml$/, use: wxml }, { test: /\.wxs$/, use: [wxs, here('wxs.cjs')] },
      { test: /\.wxss$/, use: [{ loader: 'css-loader', options: { sourceMap: false, url: false, import: false, exportType: 'string' } }, wxss, { loader: here('inline-import.cjs'), options: { root: code } }] },
    ] },
    plugins: [new Plugin({ path: code, resourceFilePattern: /\.(jpe?g|png|gif|svg|webp|mp3|m4a|wav)$/, defaultEntry: paths[0], tagNamePrefix: 'wx-', customBootstrap: true })],
  }, (e, s) => e ? fail(e) : done(s)))
  if (stats.hasErrors()) throw new Error(stats.toString({ all: false, errors: true }))
  fs.copyFileSync(here('index.html'), path.join(out, 'index.html'))
  console.log(`浏览器替身编好了：页面 ${paths.length} 个，组件 ${used.size - Object.keys(builtins).length} 个`)
}
