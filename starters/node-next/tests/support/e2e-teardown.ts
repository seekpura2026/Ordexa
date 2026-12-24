import { dropTestDatabase } from '../../scripts/test-db.mjs'

export default async function teardown() {
  await dropTestDatabase('e2e')
}
