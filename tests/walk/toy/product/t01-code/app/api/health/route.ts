import pg from 'pg'

// 每次新开一条连接：要查的就是“现在连不连得上”。
export async function GET(): Promise<Response> {
  const client = new pg.Client({ connectionString: process.env.DATABASE_URL, connectionTimeoutMillis: 2000 })
  try {
    await client.connect()
    await client.query('select 1')
    return Response.json({ status: 'ok' })
  } catch (error) {
    console.error('健康检查连不上数据库：', error instanceof Error ? error.message : error)
    return Response.json({ status: 'database_down' }, { status: 503 })
  } finally {
    await client.end().catch(() => {})
  }
}
