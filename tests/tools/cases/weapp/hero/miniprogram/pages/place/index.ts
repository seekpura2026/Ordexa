import { call } from '../../utils/request'

Page({
  data: { place: wx.getStorageSync('place') as string, told: '' },
  onLoad() { this.setData({ place: wx.getStorageSync('place') }) },
  type(e: WechatMiniprogram.Input) { this.setData({ place: e.detail.value }) },
  async ring({ detail: { code } }: WechatMiniprogram.ButtonGetPhoneNumber) {
    if (!code) return this.setData({ told: '好，不打。送到了放在前台。' })
    const { tail } = await call<{ tail: string }>('POST', '/api/phone', { code })
    this.setData({ told: `到了打给尾号 ${tail}。` })
  },
  save() { wx.setStorageSync('place', this.data.place.trim()); this.setData({ told: `记下了，以后送到${this.data.place.trim()}。` }) },
})
