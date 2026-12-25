const rooms: Record<string, string[]> = { 一楼: ['前台', '仓库'], 二楼: ['市场部', '财务部', '行政部'] }
const floors = Object.keys(rooms)

Page({
  data: {
    slides: ['纸张', '笔', '收纳'], slide: 0, said: '', day: '', rows: [1, 2, 3, 4, 5],
    kinds: [{ text: '纸张' }, { text: '笔' }], kind: 0, places: [floors, rooms[floors[0]!]!], place: [0, 0],
    html: '<p style="color:#8a4b00">先领先用，<b>用完再领</b><script>document.title = "坏"</script></p><a href="https://example.com">不能点</a>',
  },
  turn(e: WechatMiniprogram.SwiperChange) { this.setData({ slide: e.detail.current }) },
  setKind(e: WechatMiniprogram.PickerChange) { this.setData({ kind: Number(e.detail.value) }) },
  movePlace(e: WechatMiniprogram.CustomEvent<{ column: number; value: number }>) { if (e.detail.column === 0) this.setData({ places: [floors, rooms[floors[e.detail.value]!]!] }) },
  setPlace(e: WechatMiniprogram.CustomEvent<{ value: number[] }>) { this.setData({ place: e.detail.value }) },
  setDay(e: WechatMiniprogram.PickerChange) { this.setData({ day: String(e.detail.value) }) },
  left() { this.setData({ said: '没选日期' }) },
  setUrgent(e: WechatMiniprogram.SwitchChange) { this.setData({ said: e.detail.value ? '加急' : '不急' }) },
  send(e: WechatMiniprogram.FormSubmit) { this.setData({ said: JSON.stringify(e.detail.value) }) },
  clear() { this.setData({ said: '清空了' }) },
  more() { if (this.data.rows.length < 10) this.setData({ rows: [...this.data.rows, 6, 7, 8, 9, 10] }) },
})
