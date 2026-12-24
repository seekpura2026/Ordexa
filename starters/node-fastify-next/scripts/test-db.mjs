// 每次跑测试建一个自己的数据库，跑完删掉。名字来自 ORDEXA_RUN，同时跑几遍也不会互相影响。
import { execFileSync } from 'node:child_process'
import pg from 'pg'
import { migrate } from './migrate.mjs'

const name = (process.env.ORDEXA_RUN ?? `local_${process.pid}`).replace(/[^a-z0-9_]/gi, '_').toLowerCase()

function serverUrl() {
  if (process.env.DATABASE_URL) return process.env.DATABASE_URL
  const address = execFileSync('docker', ['compose', '-f', 'compose.dev.yml', 'port', 'db', '5432'], { encoding: 'utf8' }).trim()
  return `postgres://app:app@${address}/postgres`
}

async function admin(run) {
  const client = new pg.Client({ connectionString: serverUrl() })
  await client.connect()
  try {
    await run(client)
  } finally {
    await client.end()
  }
}

/** 建库、建表，返回这个库的地址。 */
export async function createTestDatabase(suffix) {
  const database = `${name}_${suffix}`
  await admin(async (client) => {
    await client.query(`drop database if exists "${database}" with (force)`)
    await client.query(`create database "${database}"`)
  })
  const url = new URL(serverUrl())
  url.pathname = `/${database}`
  await migrate(url.href)
  return url.href
}

export async function dropTestDatabase(suffix) {
  await admin((client) => client.query(`drop database if exists "${name}_${suffix}" with (force)`))
}
