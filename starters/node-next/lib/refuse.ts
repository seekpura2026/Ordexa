/** 接口（operationId）→ 哪些角色能进。'公开' 是不登录也能进，'登录用户' 是登录了就能进。和 package/design/api.json 的 x-roles 一样。 */
export type Permissions = Record<string, readonly string[]>

/** 能不能进这个接口：不能进就返回 401（没登录）或 403（登录了，不归他），能进是 undefined。
 *  每个接口第一件事就调它，在读参数、查记录之前。 */
export function refuseBy(permissions: Permissions, operation: string, role: string | null | undefined): 401 | 403 | undefined {
  if (!Object.hasOwn(permissions, operation)) throw new Error(`权限表里没有接口 ${operation}`)
  const roles = permissions[operation]
  if (roles.includes('公开')) return undefined
  if (!role) return 401
  return roles.includes(role) || roles.includes('登录用户') ? undefined : 403
}
