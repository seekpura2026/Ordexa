import { readdir } from 'node:fs/promises'

/** 把 server/<目录>/ 里的每个 .ts 都读进来：{'server/routes/requests.ts': 它的内容}。
 *  server/ 由 Node 直接跑、不打包，所以照目录收；页面里用的在 lib/，由 import.meta.glob 收。 */
export async function filesIn<T>(folder: string): Promise<Record<string, T>> {
  const root = new URL(`./${folder}/`, import.meta.url)
  const names = await readdir(root).catch((error: NodeJS.ErrnoException) => {
    if (error.code === 'ENOENT') return [] // 还没有哪一块登记
    throw error
  })
  const out: Record<string, T> = {}
  for (const name of names.filter((one) => one.endsWith('.ts')).sort()) out[`server/${folder}/${name}`] = await import(new URL(encodeURIComponent(name), root).href) as T
  return out
}
