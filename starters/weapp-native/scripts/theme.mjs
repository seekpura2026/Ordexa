// 把 package/design/tokens.css 的值写进 miniprogram/app.wxss 的 page {}，不手抄。node scripts/theme.mjs 生成；加 --check 只核对。
// px 换成 rpx（375 宽时 1px = 2rpx），TDesign 的变量从同一份值算出来；对比度不到 4.5 的，加深到够为止，算出来的数写在注释里。
import fs from 'node:fs'
import path from 'node:path'

const root = path.resolve(import.meta.dirname, '..'), target = path.join(root, 'miniprogram/app.wxss')
const BEGIN = '/* 以下由 scripts/theme.mjs 生成，不要手改 */', END = '/* 生成的到这里为止 */'
// 还没有 tokens.css，或者它没写到的，用这些
const DEFAULTS = {
  '--color-surface': '#ffffff', '--color-page': '#f3f5f4', '--color-text': '#1d2521', '--color-muted': '#55605b', '--color-border': '#d5dad7',
  '--color-primary': '#0b6b4a', '--color-on-primary': '#ffffff', '--color-danger': '#b3261e', '--color-warning': '#8a4b00', '--color-success': '#146c43',
  '--text-sm': '13px', '--text-md': '15px', '--text-lg': '17px',
}
const LEAST = 26 // 字最小 26rpx：再小，320 宽的手机上就不到 11px

const from = [path.join(root, 'package/design/tokens.css'), path.join(root, '../package/design/tokens.css')].find((f) => fs.existsSync(f))
const css = from ? fs.readFileSync(from, 'utf8').replace(/\/\*[\s\S]*?\*\//g, '') : ''
const body = /:root\s*\{([^}]*)\}/.exec(css.replace(/@media[^{]*\{(?:[^{}]*\{[^}]*\})*[^}]*\}/g, ''))?.[1] ?? ''
const given = Object.fromEntries([...body.matchAll(/(--[\w-]+)\s*:\s*([^;]*)/g)].map(([, k, v]) => [k, v.trim()]).filter(([, v]) => v))
const raw = { ...DEFAULTS, ...given }
if (from) raw['--color-page'] = given['--color-page'] ?? given['--color-bg'] ?? raw['--color-surface'] // 没分底色和表面色的，就是同一个

// ---- 颜色 ----
const value = (text, depth = 0) => { const at = /^var\((--[\w-]+)(?:,\s*([^)]+))?\)$/.exec(text); return at && depth < 9 ? value(raw[at[1]] ?? at[2] ?? '', depth + 1) : text }
function rgb(text) {
  const hex = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(text)?.[1]
  if (hex) return (hex.length === 3 ? [...hex].map((c) => c + c) : hex.match(/../g)).map((c) => parseInt(c, 16))
  const parts = /^rgb\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)\s*\)$/.exec(text)
  if (parts) return parts.slice(1).map(Number)
  throw new Error(`${from ?? '默认值'} 里的颜色 ${text} 算不了对比度：写成 #1d2521 这样`)
}
const color = (name) => rgb(value(raw[name]))
const hex = (c) => '#' + c.map((x) => Math.round(x).toString(16).padStart(2, '0')).join('')
const mix = (a, b, part) => a.map((x, i) => x + (b[i] - x) * part)
const light = (c) => { const [r, g, b] = c.map((x) => (x /= 255) <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4); return 0.2126 * r + 0.7152 * g + 0.0722 * b }
const ratio = (a, b) => { const [x, y] = [light(a), light(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05) }
const WHITE = [255, 255, 255], BLACK = [0, 0, 0]
/** 在这几种底色上都够 4.5，不够就往黑（底色暗就往白）里调。 */
function readable(c, ...grounds) {
  const toward = light(grounds[0]) > 0.18 ? BLACK : WHITE
  const worst = (x) => Math.min(...grounds.map((g) => ratio(x, g)))
  let now = c
  for (let n = 1; worst(now) < 4.5 && n <= 50; n++) now = mix(c, toward, n / 50).map(Math.round)
  return [now, worst(now)]
}

// ---- 尺寸 ----
const size = (text) => text.replace(/(-?\d*\.?\d+)(px|rem)\b/g, (_, n, unit) => `${+(n * (unit === 'px' ? 2 : 32)).toFixed(2)}rpx`)
const lines = []
const put = (name, text, why = '') => lines.push(`  ${name}: ${text};${why && ` /* ${why} */`}`)
for (const [name, text] of Object.entries(raw)) {
  const now = size(text), small = /^--(text|font-size)-/.test(name) && /^([\d.]+)rpx$/.test(now) && parseFloat(now) < LEAST
  if (small) put(name, `${LEAST}rpx`, `原来 ${text}，小程序里字不小于 ${LEAST}rpx`)
  else put(name, now)
}

// ---- TDesign ----
const surface = color('--color-surface'), page = color('--color-page'), primary = color('--color-primary')
const ink = (name, c, ...grounds) => { const [now, least] = readable(c, ...grounds); put(name, hex(now), `${least.toFixed(2)}:1${hex(now) === hex(c) ? '' : `，从 ${hex(c)} 加深`}`) }
lines.push('  /* TDesign 用的 */')
const soft = (c) => mix(c, WHITE, 0.9)
// 主色既当按钮的底（上面是 --color-on-primary），也当文字按钮、浅色标签的字
ink('--td-brand-color', primary, color('--color-on-primary'), surface, soft(primary))
put('--td-brand-color-active', hex(mix(primary, BLACK, 0.2)))
put('--td-brand-color-focus', hex(mix(primary, WHITE, 0.8)))
put('--td-brand-color-disabled', hex(mix(primary, WHITE, 0.6)))
put('--td-brand-color-light', hex(soft(primary)))
// 默认的橙色标签 2.82:1、红色文字按钮 4.32:1，都不够 4.5
for (const [td, own] of [['warning', '--color-warning'], ['error', '--color-danger'], ['success', '--color-success']]) {
  const c = color(own), ground = soft(c)
  ink(`--td-${td}-color`, c, surface, ground, ...(light(surface) > 0.18 ? [WHITE] : [])) // 实心标签上是白字
  put(`--td-${td}-color-active`, hex(mix(c, BLACK, 0.2)))
  put(`--td-${td}-color-1`, hex(ground)) // 浅色标签的底
}
ink('--td-text-color-primary', color('--color-text'), surface, page)
ink('--td-text-color-secondary', color('--color-muted'), surface, page)
ink('--td-text-color-placeholder', color('--color-muted'), surface, page)
put('--td-text-color-anti', hex(color('--color-on-primary')))
put('--td-bg-color-container', hex(surface))
put('--td-bg-color-page', hex(page))
put('--td-component-border', hex(color('--color-border')))
put('--td-component-stroke', hex(color('--color-border')))
// 标签的字默认 24rpx，320 宽时只有 10.2px；中号按钮默认 80rpx，320 宽时只有 34px 高，不到 40
put('--td-tag-small-font', '26rpx / 40rpx sans-serif')
put('--td-tag-medium-font', '28rpx / 44rpx sans-serif')
put('--td-button-medium-height', '96rpx')
put('--td-font-size-link-medium', '30rpx')

const block = `${BEGIN}\npage {\n${lines.join('\n')}\n}\n${END}`
const old = fs.readFileSync(target, 'utf8'), at = old.indexOf(BEGIN), to = old.indexOf(END)
if (at < 0 || to < 0) throw new Error('miniprogram/app.wxss 里找不到生成的那一段的头尾两行注释')
const now = old.slice(0, at) + block + old.slice(to + END.length)
const source = from ? path.relative(root, from) : '默认值（还没有 package/design/tokens.css）'
if (now === old) console.log(`主题和 ${source} 一致`)
else if (process.argv.includes('--check')) { console.error(`miniprogram/app.wxss 和 ${source} 对不上：运行 node scripts/theme.mjs`); process.exit(1) }
else { fs.writeFileSync(target, now); console.log(`写好了 miniprogram/app.wxss，照 ${source}`) }
