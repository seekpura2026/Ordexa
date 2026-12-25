// navigationStyle: custom 的页面顶到屏幕最上面。字和能点的东西被胶囊、刘海压住，checkState 就红。
// 看的是没滚动时的位置：滚起来从底下经过，微信里也这样，不算。
const clipped = (el) => /auto|scroll|hidden|clip/.test(getComputedStyle(el).overflow)
const cross = (a, b) => ({ left: Math.max(a.left, b.left), top: Math.max(a.top, b.top), right: Math.min(a.right, b.right), bottom: Math.min(a.bottom, b.bottom) })
const area = (r) => Math.max(0, r.right - r.left) * Math.max(0, r.bottom - r.top)

/** 没滚动时在屏幕的哪里；被外面的框裁掉的不算。 */
function rest(rect, el) {
  let { left, top, right, bottom } = rect
  for (let up = el; up && up !== document.body; up = up.parentElement) {
    if (up !== el && clipped(up)) {
      left += up.scrollLeft; right += up.scrollLeft; top += up.scrollTop; bottom += up.scrollTop
      ;({ left, top, right, bottom } = cross({ left, top, right, bottom }, up.getBoundingClientRect()))
    }
    if (getComputedStyle(up).position === 'fixed') return { left, top, right, bottom }
  }
  return { left, top: top + scrollY, right, bottom: bottom + scrollY }
}
const called = (el) => el.localName.replace(/^wx-/, '') + [...el.classList].map((c) => '.' + c.replace(/^.*?--/, '')).slice(0, 2).join('')

export function covered(width, bar) {
  const box = document.querySelector('.page-box:not([hidden])')
  if (!box || !document.body.classList.contains('custom')) return []
  const zones = [['胶囊', document.querySelector('#capsule').getBoundingClientRect(), 'wx.getMenuButtonBoundingClientRect()'], ['刘海、状态栏', { left: 0, top: 0, right: innerWidth, bottom: bar }, 'wx.getWindowInfo().statusBarHeight']]
  const found = new Map()
  const look = (el, rect, text, enough) => {
    if (found.has(el) || el.closest('[aria-hidden=true],[inert]') || !el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return
    const at = rest(rect, el)
    for (const [name, zone, ask] of zones) if (enough(cross(at, zone), at)) return found.set(el, { rule: 'capsule', width, element: called(el), text: text.trim().replace(/\s+/g, ' ').slice(0, 40), why: `被${name}挡住了：照 ${ask} 让开`, count: 1 })
  }
  const texts = document.createTreeWalker(box, NodeFilter.SHOW_TEXT)
  while (texts.nextNode()) {
    const { currentNode: one } = texts
    if (!one.data.trim()) continue
    const range = document.createRange()
    range.selectNodeContents(one)
    for (const line of range.getClientRects()) look(one.parentElement, line, one.data, (hit) => hit.right - hit.left > 2 && hit.bottom - hit.top > 3) // 行高比字高，挨着一点不算
  }
  for (const el of box.querySelectorAll('a,input,textarea,[role=button],[role=link],[role=switch],[role=img],img:not([alt=""])')) {
    const rect = el.getBoundingClientRect()
    if (rect.width >= innerWidth - 1) continue // 通栏的大图、大画布本来就在底下
    look(el, rect, el.getAttribute('aria-label') ?? '', (hit, at) => area(hit) > area(at) / 5)
  }
  return [...found.values()]
}
