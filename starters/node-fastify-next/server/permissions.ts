import { collect } from '../lib/collect.ts'
import { refuseBy, type Permissions } from '../lib/refuse.ts'
import { filesIn } from './files.ts'

// 权限表：一块业务一个文件 server/permissions/<块>.ts，这里自动收齐。
export type { Permissions }

export const permissions = collect('权限表', await filesIn<{ default: Permissions }>('permissions'))

/** 每个接口的第一句：const no = refuse('createRequest', user?.role)；no 有值就用它当状态码返回。
 *  放在 onRequest 里，不要放在 preHandler：Fastify 在 preHandler 之前就查参数了，不该进的会先拿到 400。 */
export const refuse = (operation: string, role: string | null | undefined) => refuseBy(permissions, operation, role)
