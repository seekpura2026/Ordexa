import { expect, test } from 'vitest'
import { pool } from '@/lib/db'
import { meet } from '../meet'

test('B-311 两个文件写同一个唯一键', async () => {
  await meet('api', 'B-311')
  await pool().query("insert into note (text) values ('same')")
  await meet('api-wrote', 'B-311')
  expect((await pool().query('select text from note')).rows).toEqual([{ text: 'same' }])
  const { rows } = await pool().query('select current_database() as name')
  expect(rows[0].name).toBe(process.env.ORDEXA_RUN!.replace(/_w(\d+)$/, '_api_w$1'))
}, 20_000)
