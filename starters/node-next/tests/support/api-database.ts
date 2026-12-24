import { createTestDatabase, dropTestDatabase } from '../../scripts/test-db.mjs'

export async function setup() {
  process.env.DATABASE_URL_BEFORE = process.env.DATABASE_URL ?? ''
  process.env.DATABASE_URL = await createTestDatabase('api')
}

export async function teardown() {
  if (process.env.DATABASE_URL_BEFORE) process.env.DATABASE_URL = process.env.DATABASE_URL_BEFORE
  else delete process.env.DATABASE_URL
  await dropTestDatabase('api')
}
