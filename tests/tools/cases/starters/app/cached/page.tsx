import { unstable_cache } from 'next/cache'
import { pool } from '@/lib/db'

export const dynamic = 'force-dynamic' // 构建时不跑，不然缓存里先有了构建时的空结果

/** 自己库里的内容，经过 Next 的数据缓存。 */
const notes = unstable_cache(async () => (await pool().query('select text from note order by text')).rows as { text: string }[], ['notes'])

export default async function Cached() {
  return <main><ul>{(await notes()).map(({ text }) => <li key={text}>{text}</li>)}</ul></main>
}
