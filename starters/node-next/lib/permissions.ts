import { collect } from './collect'
import { refuseBy, type Permissions } from './refuse'

// 权限表：一块业务一个文件 lib/permissions/<块>.ts，这里自动收齐。只在服务端用。
export type { Permissions }

export const permissions = collect('权限表', import.meta.glob<{ default: Permissions }>('/lib/permissions/*.ts', { eager: true }))

/** 每个接口的第一句：const no = refuse('createRequest', user?.role)；no 有值就用它当状态码返回。 */
export const refuse = (operation: string, role: string | null | undefined) => refuseBy(permissions, operation, role)
