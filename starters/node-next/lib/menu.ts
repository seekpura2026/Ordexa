import { collect } from './collect'

// 菜单：一块业务一个文件 lib/menu/<块>.ts，这里自动收齐。加一项不改这个文件。浏览器和服务端都能用。

/** 网址 → 菜单上这一项。order 小的在前，一样大按网址排；roles 不写就是登录了都看得见。 */
export type Menu = Record<string, { title: string; order: number; roles?: readonly string[] }>

export const menu = collect('菜单', import.meta.glob<{ default: Menu }>('/lib/menu/*.ts', { eager: true }))

/** 这个角色看得见的，排好了先后。 */
export function menuFor(role: string) {
  return Object.entries(menu)
    .filter(([, item]) => !item.roles || item.roles.includes(role))
    .map(([href, { title, order }]) => ({ href, title, order }))
    .sort((a, b) => a.order - b.order || (a.href < b.href ? -1 : 1))
}
