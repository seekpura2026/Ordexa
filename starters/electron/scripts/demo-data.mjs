// 演示数据：open 打开时看到的那几条。换成自己的，每种样子都有一条。
/** @param {import('../src/store.js').Store} store */
export function fill(store) {
  store.add('A4 纸', 2)
  store.add('订书钉', 1)
  store.receive(1, true)
}
