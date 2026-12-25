// <canvas type="2d"> 拿到的节点，和 createSelectorQuery 里适配器没做的两样：node、computedStyle。
// 节点就是浏览器的画布，补上微信有、浏览器没有的几个方法。像素比不替他乘：不乘就糊，和微信里一样。
import { refuse, stop } from './behave.js'

// 一边最大 1365，过了安卓会崩。通顶的大画布在 3 倍屏上一乘就过，要自己把倍数降下来。
// https://developers.weixin.qq.com/miniprogram/dev/component/canvas.html
const MOST = 1365
/** wx.loadFontFace 装好的字。画布只认这些：wxss 里 @font-face 的字，微信的画布用不到。 */
export const loaded = new Set()

const own = (proto, name) => Object.getOwnPropertyDescriptor(proto, name)
function node(el) {
  if (el.createPath2D) return el
  for (const side of ['width', 'height']) {
    const { get, set } = own(HTMLCanvasElement.prototype, side)
    Object.defineProperty(el, side, { get, set(v) { if (v > MOST) refuse(`画布的 ${side} 是 ${Math.round(v)}，微信最大 ${MOST}：把乘的倍数降下来，例如 Math.min(pixelRatio, ${MOST} / 长的那边)`); set.call(el, v) } })
  }
  const context = el.getContext.bind(el), { get, set } = own(CanvasRenderingContext2D.prototype, 'font')
  return Object.assign(el, {
    getContext(kind) {
      if (kind !== '2d') stop(` canvas.getContext('${kind}')`)
      const pen = context('2d')
      return Object.defineProperty(pen, 'font', { configurable: true, get, set(text) {
        set.call(pen, text)
        const named = get.call(pen), only = [...document.fonts].find((f) => { const family = f.family.replace(/["']/g, ''); return named.includes(family) && ![...loaded].some((l) => l.family.replace(/["']/g, '') === family) })
        if (only) refuse(`画布里用了 ${only.family}，它只写在 wxss 的 @font-face 里：微信的画布要用 wx.loadFontFace 装的字`)
      } })
    },
    createImage: () => new Image(),
    createImageData: (width = el.width, height = el.height) => new ImageData(width, height),
    createPath2D: (path) => new Path2D(path),
    requestAnimationFrame: (f) => requestAnimationFrame(f),
    cancelAnimationFrame: (id) => cancelAnimationFrame(id),
  })
}

/** 只要做一次：wx.createSelectorQuery() 和组件里的 this.createSelectorQuery() 是同一个类。under：页面从屏幕多高的地方开始。 */
export function teach(query, under) {
  const proto = Object.getPrototypeOf(query), push = proto._$push
  if (proto.taught) return
  proto.taught = true
  proto._$push = function (selector, component, single, fields, cb) {
    for (const name of ['ref', 'context']) if (fields[name]) stop(` createSelectorQuery().fields({ ${name}: true })`)
    push.call(this, selector, component, single, fields, (found) => {
      if (found && selector !== null) {
        const nodes = [component._$.getShadowRoot()[single ? 'querySelector' : 'querySelectorAll'](selector)].flat()
        ;[found].flat().forEach((one, n) => {
          const el = nodes[n].getBackendElement()
          if (fields.rect) { one.top -= under(); one.bottom -= under() } // 微信从导航栏下面量起
          for (const name of fields.computedStyle ?? []) one[name] = getComputedStyle(el)[name]
          if (fields.node) one.node = el.localName === 'wx-canvas' ? node(el.querySelector('canvas')) : stop(` <${el.localName.replace(/^wx-/, '')}> 的 node`)
        })
      }
      cb(found)
    })
  }
}
