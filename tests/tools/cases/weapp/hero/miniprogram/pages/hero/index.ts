import { Chain } from '../../utils/chain'
import { ApiError, call } from '../../utils/request'

type Item = { id: string; name: string; amount: number; waiting: boolean }
let chain: Chain | undefined, from = 0

Page({
  data: { state: 'loading' as 'loading' | 'failed' | 'ready', top: 0, tall: 0, right: 0, items: [] as Item[], latest: [] as Item[], waiting: 0, said: '', place: '', told: '' },
  onLoad() {
    // 标题和胶囊排在同一行，右边让开它
    const button = wx.getMenuButtonBoundingClientRect(), { screenWidth } = wx.getWindowInfo()
    this.setData({ top: button.top, tall: button.height, right: screenWidth - button.left })
    this.load()
  },
  onShow() { this.setData({ place: wx.getStorageSync('place') }); chain?.start() },
  onHide() { chain?.stop() },
  onUnload() { chain?.stop(); chain = undefined },
  async load() {
    this.setData({ state: 'loading' })
    try {
      const { items } = await call<{ items: Item[] }>('GET', '/api/month')
      const waiting = items.filter((one) => one.waiting).length
      const said = `${items.length} 枚回形针连成一串挂着${waiting ? `，最下面 ${waiting} 枚是红的，还没批` : ''}`
      this.setData({ state: 'ready', items, latest: items.slice(-2).reverse(), waiting, said }, () => this.hang())
    } catch { this.setData({ state: 'failed' }) }
  },
  async hang() {
    await getApp<{ globalData: { fontReady: Promise<void> } }>().globalData.fontReady
    chain?.stop()
    // 系统设了少动，wxss 里就关了动画；画布里读它，跟着一起关
    wx.createSelectorQuery().select('#chain').fields({ node: true, size: true }).select('#sheet').fields({ computedStyle: ['animationName'] }).exec(([box, sheet]) => {
      const button = wx.getMenuButtonBoundingClientRect()
      chain = new Chain(box.node, { width: box.width, height: box.height, left: (button.left + button.right) / 2, top: button.bottom - 4, count: this.data.items.length, waiting: this.data.waiting, still: sheet.animationName === 'none' })
    })
  },
  touch(e: WechatMiniprogram.TouchCanvas) { from = e.touches[0]!.x; if (chain?.push(from, e.touches[0]!.y, 9)) wx.vibrateShort({ type: 'light' }) },
  swing(e: WechatMiniprogram.TouchCanvas) { const { x, y } = e.touches[0]!; chain?.push(x, y, x - from); from = x },
  where() { wx.navigateTo({ url: '/pages/place/index' }) },
  async scan() {
    if (!this.data.place) return this.setData({ told: '先说一下送到哪。' })
    try {
      const { result } = await wx.scanCode({ onlyFromCamera: true })
      const { name } = await call<Item>('POST', '/api/take', { code: result, place: this.data.place })
      this.setData({ told: `领了${name}，等主管点头。` })
      this.load()
    } catch (e) {
      const why = e instanceof ApiError ? '没领成，再扫一次。' : /cancel/.test((e as { errMsg: string }).errMsg) ? '' : '扫不了：到设置里允许使用相机。'
      this.setData({ told: why })
    }
  },
})
