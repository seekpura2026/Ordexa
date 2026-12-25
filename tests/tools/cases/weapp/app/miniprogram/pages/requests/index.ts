import { ApiError, call } from '../../utils/request'
import { row, type Item } from '../../utils/requests'

Page({
  data: { state: 'loading' as 'loading' | 'failed' | 'ready', items: [] as ReturnType<typeof row>[] },
  onShow() { this.load() },
  onPullDownRefresh() { this.load().then(() => wx.stopPullDownRefresh()) },
  add() { wx.navigateTo({ url: '/pages/new/index' }) },
  async load() {
    this.setData({ state: 'loading' })
    try {
      const { items } = await call<{ items: Item[] }>('GET', '/api/requests')
      this.setData({ items: items.map(row), state: 'ready' })
    } catch (e) {
      if ((e as ApiError).kind === 'login') wx.reLaunch({ url: '/pages/login/index' })
      else this.setData({ state: 'failed' })
    }
  },
})
