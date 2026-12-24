import type { APIRequestContext } from '@playwright/test'

/** 从正式接口读现在的库存。 */
export async function penStock(request: APIRequestContext): Promise<number> {
  const body = await (await request.get('/api/requests')).json()
  return body.items[0].stock
}
