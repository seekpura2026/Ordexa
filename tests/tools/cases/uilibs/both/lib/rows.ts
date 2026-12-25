export const states = ['待审批', '已批准', '已领取']
export const teams = ['市场部', '财务部', '仓库']
const items = ['A4 纸', '订书机', '签字笔']

export const rows = Array.from({ length: 23 }, (_, n) => ({
  id: `SL-${String(n + 1).padStart(3, '0')}`,
  item: items[n % 3]!,
  team: teams[n % 3]!,
  day: `2026-12-${String(n + 1).padStart(2, '0')}`,
  state: states[n % 2]!,
}))
export type Row = (typeof rows)[number]

/** 日期不交给浏览器决定怎么写。 */
export const chinese = (d: Date) => `${d.getFullYear()}年${d.getMonth() + 1}月${d.getDate()}日`
