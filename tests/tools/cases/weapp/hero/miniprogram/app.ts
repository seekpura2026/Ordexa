import { titleFont } from './utils/title-font'

App({
  globalData: { fontReady: Promise.resolve() },
  onLaunch() {
    // 页面和画布都用它。装不上就用系统的字，不挡着人用
    this.globalData.fontReady = new Promise((done) => wx.loadFontFace({ global: true, family: 'Huangyou', source: `url("${titleFont}")`, complete: () => done() }))
  },
})
