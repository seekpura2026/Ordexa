import { test } from 'vitest'
import { expectMigrationsMatchContract } from '../support/schema'

test('B-400 空库跑一遍迁移，和合同里的表一样；再跑一遍什么都不变', async () => {
  await expectMigrationsMatchContract()
})
