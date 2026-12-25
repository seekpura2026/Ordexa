const page = (from: number) => Array.from({ length: 20 }, (_, n) => from + n)

Page({
  data: { shown: 0, rows: page(1) },
  onShow() { this.setData({ shown: this.data.shown + 1 }) },
  onReachBottom() { if (this.data.rows.length < 40) this.setData({ rows: [...this.data.rows, ...page(21)] }) },
})
