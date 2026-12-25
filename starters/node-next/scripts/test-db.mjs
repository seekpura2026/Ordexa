// 每次跑测试建自己的数据库，跑完删掉。名字来自 ORDEXA_RUN，同时跑几遍也不会互相影响。
// 直接运行 node scripts/test-db.mjs <后缀>：删掉这次运行的这一批库。
import { execFileSync } from 'node:child_process'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import pg from 'pg'
import { migrate } from './migrate.mjs'

export const runName = process.env.ORDEXA_RUN ?? `local_${process.pid}`
const databaseName = (suffix) => `${runName}_${suffix}`.replace(/[^a-z0-9_]/gi, '_').toLowerCase()

let server
function urlOf(database) {
  server ??= process.env.DATABASE_URL
    ?? `postgres://app:app@${execFileSync('docker', ['compose', '-f', 'compose.dev.yml', 'port', 'db', '5432'], { encoding: 'utf8' }).trim()}/postgres`
  const url = new URL(server)
  url.pathname = `/${database}`
  return url.href
}

/** 连到 postgres 库去做：有人连着样板库时，不能照它复制。 */
async function admin(work) {
  const client = new pg.Client({ connectionString: urlOf('postgres') })
  await client.connect()
  try {
    await work(client)
  } finally {
    await client.end()
  }
}

/** 建一个空库，返回它的地址。 */
export async function createEmptyDatabase(suffix) {
  const database = databaseName(suffix)
  await admin(async (client) => {
    await client.query(`drop database if exists "${database}" with (force)`)
    await client.query(`create database "${database}"`)
  })
  return urlOf(database)
}

/** 建库、建表，返回这个库的地址。 */
export async function createTestDatabase(suffix) {
  const url = await createEmptyDatabase(suffix)
  await migrate(url)
  return url
}

/** 照样板库复制一份，返回地址；已经有了就直接用。 */
export async function copyTestDatabase(template, suffix) {
  const database = databaseName(suffix)
  await admin(async (client) => {
    const { rowCount } = await client.query('select 1 from pg_database where datname = $1', [database])
    if (rowCount === 0) await client.query(`create database "${database}" template "${databaseName(template)}"`)
  })
  return urlOf(database)
}

/** 删掉这个后缀的库，和它后面再接 _w0、_w1… 的。样板库先删，删掉之后就不会再有新的复制出来。 */
export async function dropTestDatabase(suffix) {
  const database = databaseName(suffix)
  await admin(async (client) => {
    await client.query(`drop database if exists "${database}" with (force)`)
    const { rows } = await client.query("select datname from pg_database where starts_with(datname, $1 || '_')", [database])
    for (const { datname } of rows) await client.query(`drop database if exists "${datname}" with (force)`)
  })
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) await dropTestDatabase(process.argv[2])
