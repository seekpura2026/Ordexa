import pg from 'pg'

const store = globalThis as unknown as { pool?: pg.Pool }

/** 全进程共用一个连接池。没给地址就直接报错，不猜。 */
export function pool(): pg.Pool {
  if (store.pool) return store.pool
  const url = process.env.DATABASE_URL
  if (!url) throw new Error('缺少环境变量 DATABASE_URL')
  store.pool = new pg.Pool({ connectionString: url, max: 10, connectionTimeoutMillis: 2000 })
  store.pool.on('error', (error) => console.error('空闲的数据库连接断了：', error.message))
  return store.pool
}
