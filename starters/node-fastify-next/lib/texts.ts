import { collect } from './collect'

// 文案：几处都要用的话（报错的原话、状态的叫法）。一块业务一个文件 lib/texts/<块>.ts，这里自动收齐。
// 名字用块名开头：'requests.out_of_stock'。只在一个页面出现一次的字，直接写在页面里。

export type Texts = Record<string, string>

export const texts = collect('文案', import.meta.glob<{ default: Texts }>('/lib/texts/*.ts', { eager: true }))

/** text('requests.out_of_stock', { left: 3 })：'只剩 {left} 包' → '只剩 3 包'。 */
export function text(name: string, values: Record<string, string | number> = {}): string {
  if (!Object.hasOwn(texts, name)) throw new Error(`没有这句文案：${name}。加在 lib/texts/ 里这一块的文件`)
  return texts[name].replace(/\{(\w+)\}/g, (whole, key: string) => String(values[key] ?? whole))
}
