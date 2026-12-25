import { pool } from '@/lib/db'

export const dynamic = 'force-dynamic'

/** ?add= 往库里写一条，?crash=1 让整个网站退出；标题是这个网站自己的 ORDEXA_RUN。 */
export default async function Notes({ searchParams }: { searchParams: Promise<{ add?: string; crash?: string }> }) {
  const { add, crash } = await searchParams
  if (crash) setTimeout(() => process.exit(3), 50)
  if (add) await pool().query('insert into note (text) values ($1)', [add])
  const { rows } = await pool().query('select text from note order by text')
  return <main><h1>{process.env.ORDEXA_RUN}</h1><ul>{rows.map(({ text }) => <li key={text}>{text}</li>)}</ul></main>
}
