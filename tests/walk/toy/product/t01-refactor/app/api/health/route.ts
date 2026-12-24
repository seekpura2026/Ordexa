import pg from 'pg'

async function canReachDatabase(): Promise<boolean> {
  // 每次新开一条连接：要查的就是“现在连不连得上”。
  const client = new pg.Client({ connectionString: process.env.DATABASE_URL, connectionTimeoutMillis: 2000 })
  try {
    await client.connect()
    await client.query('select 1')
    return true
  } catch (error) {
    console.error('健康检查连不上数据库：', error instanceof Error ? error.message : error)
    return false
  } finally {
    await client.end().catch(() => {})
  }
}

export async function GET(): Promise<Response> {
  return (await canReachDatabase())
    ? Response.json({ status: 'ok' })
    : Response.json({ status: 'database_down' }, { status: 503 })
}
