// 微信官方的编译模块，在本机编一遍：不联网、不登录、不要 AppID、不要密钥。编不过、超体积、质量检查不过，都退出 1。
// 它说明微信的编译器收这份代码，不说明在微信里跑起来是对的。
const ci = require('miniprogram-ci'), fs = require('node:fs'), os = require('node:os'), path = require('node:path')
const root = path.resolve(__dirname, '..'), MB = 1024 * 1024
// 单个分包、主包不超过 2 MB，合计不超过 30 MB；服务商代开发的合计 20 MB，那时设 WEAPP_TOTAL_MB=20。
// https://developers.weixin.qq.com/miniprogram/dev/framework/subpackages.html
const ONE = 2, ALL = Number(process.env.WEAPP_TOTAL_MB || 30)
const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'weapp-'))
const leave = (code) => { fs.rmSync(temp, { recursive: true, force: true }); process.exit(code) }
;(async () => {
  process.chdir(temp) // 它会在当前目录里留一个空文件夹
  const key = path.join(temp, 'none.key')
  fs.writeFileSync(key, '本地编译用不到')
  // 先建好 npm，再建项目对象：它一建好就把文件清单记下来了，反过来没用到的组件去不掉
  fs.rmSync(path.join(root, 'miniprogram/miniprogram_npm'), { recursive: true, force: true })
  await ci.packNpmManually({ packageJsonPath: path.join(root, 'package.json'), miniprogramNpmDistDir: path.join(root, 'miniprogram') })
  const local = (projectPath, ignores) => { const one = new ci.Project({ appid: 'touristappid', type: 'miniProgram', projectPath, privateKeyPath: key, ignores }); one.attr = async () => ci.DefaultProjectAttr; return one } // 不去微信那里问项目属性
  const project = local(root, ['node_modules/**/*', '.preview/**/*', 'dist/**/*', 'package/**/*', 'construction/**/*'])
  fs.mkdirSync(path.join(root, 'dist'), { recursive: true })
  const out = await ci.getCompiledResult({ project, version: '0.0.0', desc: '', setting: { useProjectConfig: true }, onProgressUpdate: () => {} }, path.join(root, 'dist/miniprogram.zip'))
  // 官方的依赖分析不认 .ts，体积会量少，所以拿编译出来的那份去量
  const flat = path.join(temp, 'out')
  for (const [name, body] of Object.entries(out)) { fs.mkdirSync(path.dirname(path.join(flat, name)), { recursive: true }); fs.writeFileSync(path.join(flat, name), body) }
  fs.writeFileSync(path.join(flat, 'project.config.json'), JSON.stringify({ appid: 'touristappid', compileType: 'miniprogram', setting: JSON.parse(fs.readFileSync(path.join(root, 'project.config.json'), 'utf8')).setting }))
  const built = local(flat, []), parts = {}
  for (const f of (await ci.analyseCode(built)).files) if (f.moduleId !== null) { const name = f.subPackage || '主包'; parts[name] = (parts[name] ?? 0) + f.size }
  const bad = require('../preview/wxml.cjs')(path.join(root, 'miniprogram')) // 官方编译会放过的一种没闭合
  // 官方的质量检查还建议主包不到 1.5 MB：只是建议，说一声，不拦
  for (const x of (await ci.checkCodeQuality(built)).filter((one) => !one.success)) if (x.name === 'PACKAGE_SIZE_LIMIT') console.log(`提醒：${x.text}`); else bad.push(`${x.name} ${x.text}`)
  for (const [name, size] of Object.entries(parts)) { console.log(`${name} ${Math.ceil(size / 1024)} KB`); if (size > ONE * MB) bad.push(`${name} ${(size / MB).toFixed(2)} MB，超过 ${ONE} MB`) }
  const all = Object.values(parts).reduce((a, b) => a + b, 0)
  if (all > ALL * MB) bad.push(`合计 ${(all / MB).toFixed(2)} MB，超过 ${ALL} MB`)
  if (bad.length) { console.error('官方编译：编过了，检查不过：' + bad.join('；')); leave(1) }
  console.log(`官方编译过了：${Object.keys(out).length} 个文件，dist/miniprogram.zip。没有联网，没有登录；在微信里跑起来对不对，还没有看。`)
  leave(0)
})().catch((e) => { console.error('官方编译不过', e.code ?? '', e.message); leave(1) })
