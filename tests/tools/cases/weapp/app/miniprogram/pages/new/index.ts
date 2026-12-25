import { ApiError, call } from '../../utils/request'
import { isBulk } from '../../utils/requests'

Page({
  data: { item: '', quantity: '1', wrong: '', problem: '', sending: false, asking: false },
  setItem(e: WechatMiniprogram.CustomEvent<{ value: string }>) { this.setData({ item: e.detail.value, wrong: '' }) },
  setQuantity(e: WechatMiniprogram.CustomEvent<{ value: string }>) { this.setData({ quantity: e.detail.value }) },
  keep() { this.setData({ asking: false }) },
  check() {
    if (!this.data.item.trim()) return this.setData({ wrong: '请写要领什么' })
    if (isBulk(Number(this.data.quantity))) return this.setData({ asking: true })
    return this.send()
  },
  async send() {
    if (this.data.sending) return
    this.setData({ sending: true, asking: false, problem: '' })
    try {
      await call('POST', '/api/requests', { item: this.data.item, quantity: Number(this.data.quantity) })
      wx.navigateBack()
    } catch (e) {
      this.setData({ problem: (e as ApiError).kind === 'refused' ? '数量要是 1 以上的整数，改好再交。' : '没有交上去。检查网络后再试，填的都还在。' })
    } finally { this.setData({ sending: false }) }
  },
})
