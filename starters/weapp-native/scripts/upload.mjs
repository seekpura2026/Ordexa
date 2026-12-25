// 发给微信：node scripts/upload.mjs preview  出一张预览二维码；node scripts/upload.mjs upload 1.2.0 "这一版改了什么"  传上去，再到后台设成体验版、提审。
// 要负责人给的，都从环境变量来：WEAPP_APPID，WEAPP_KEY_FILE（代码上传密钥放在哪，不进 git）；后台开了 IP 白名单的，还要把这台机器的出口 IP 加进去。
// 在“微信公众平台 → 管理 → 开发管理 → 开发设置 → 小程序代码上传”生成。https://developers.weixin.qq.com/miniprogram/dev/devtools/ci.html
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import { createRequire } from 'node:module'
import os from 'node:os'
import path from 'node:path'
import { hosts } from '../miniprogram/utils/config.ts'

const root = path.resolve(import.meta.dirname, '..')
const [what, version, desc] = process.argv.slice(2)
const { WEAPP_APPID: appid, WEAPP_KEY_FILE: key, WEAPP_ROBOT: robot = '1' } = process.env
const not = (why) => { console.error(`没做${what === 'upload' ? '上传' : '预览'}：${why}`); process.exit(1) }
if (!['preview', 'upload'].includes(what)) { console.error('写成 node scripts/upload.mjs preview，或 node scripts/upload.mjs upload 1.2.0 "这一版改了什么"'); process.exit(1) }
if (!appid || appid === 'touristappid') not('缺 AppID，设 WEAPP_APPID')
if (!key || !fs.existsSync(key)) not(key ? `缺上传密钥，WEAPP_KEY_FILE 指的 ${key} 不在` : '缺上传密钥，设 WEAPP_KEY_FILE')
if (what === 'upload') {
  if (!/^\d+\.\d+\.\d+$/.test(version ?? '') || !desc) not('要写版本号和说明：upload 1.2.0 "这一版改了什么"')
  // 体验版、正式版只能连登记过的 https 域名
  for (const [name, url] of Object.entries(hosts)) if (name !== 'develop' && (!url.startsWith('https://') || /example\.com|localhost|\/\/\d+\.\d+\.\d+\.\d+/.test(url))) not(`miniprogram/utils/config.ts 里 ${name} 的接口地址还是 ${url}`)
}
execFileSync(process.execPath, [path.join(root, 'scripts/compile.cjs')], { stdio: 'inherit' }) // 编不过就不发

const secret = path.resolve(key)
process.chdir(fs.mkdtempSync(path.join(os.tmpdir(), 'weapp-'))) // 它会在当前目录里留一个空文件夹
const ci = createRequire(import.meta.url)('miniprogram-ci')
const project = new ci.Project({ appid, type: 'miniProgram', projectPath: root, privateKeyPath: secret, ignores: ['node_modules/**/*', '.preview/**/*', 'dist/**/*', 'package/**/*', 'construction/**/*'] })
const same = { project, desc: desc ?? '预览', robot: Number(robot), setting: { useProjectConfig: true }, onProgressUpdate: () => {} }
try {
  if (what === 'preview') {
    const picture = path.join(root, 'dist/preview.jpg')
    await ci.preview({ ...same, version: version ?? '0.0.0', qrcodeFormat: 'image', qrcodeOutputDest: picture })
    console.log(`预览二维码在 ${picture}，用开发者的微信扫。这一步只说明传上去了，走没走通要在手机上看，看完记进 device-check.json。`)
  } else {
    await ci.upload({ ...same, version })
    console.log(`${version} 传上去了。还没有提审，也没有发布：到公众平台“版本管理”里设成体验版，照 device-check.json 在真机走一遍，再提审。`)
  }
  process.exit(0)
} catch (e) { not(`微信没有收：${e.code ?? ''} ${e.message}`) }
