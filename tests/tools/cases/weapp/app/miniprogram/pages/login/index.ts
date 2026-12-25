import { ApiError, call } from '../../utils/request'

Page({
  data: { login: '', problem: '' },
  setLogin(e: WechatMiniprogram.CustomEvent<{ value: string }>) { this.setData({ login: e.detail.value, problem: '' }) },
  async send() {
    try {
      await call('POST', '/api/login', { login: this.data.login })
      wx.reLaunch({ url: '/pages/requests/index' })
    } catch (e) {
      this.setData({ problem: (e as ApiError).kind === 'refused' ? '没有这个账号，看看有没有打错。' : '没有登录上。检查网络后再试。' })
    }
  },
})
