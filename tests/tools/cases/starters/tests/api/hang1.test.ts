import { test } from 'vitest'
import { pool } from '@/lib/db'
import { meet } from '../meet'
test('B-313 卡住', async () => {
  await pool().query('select 1')
  await meet('hang', 'B-313')
  await new Promise(() => {})
}, 0)
