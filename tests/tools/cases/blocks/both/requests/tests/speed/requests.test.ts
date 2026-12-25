import { expect, test } from 'vitest'
import { pool } from '@/lib/db'
import { call } from '../support/api'
import { loginAs } from '../support/login'
import { expectFast } from '../support/speed'

test('B-404 20 万张申请，10 位主管同时打开列表，95% 在 60 毫秒以内', async (context) => {
  const headers = await loginAs('主管')
  await expectFast(context, {
    name: '申请列表', table: 'request', rows: 200_000, people: 10, within: 60,
    fill: (missing) => pool().query(`insert into request (staff_id, item, quantity, created_at)
      select (select id from staff where login = '员工'), 'A4 纸', 1 + n % 9, now() - n * interval '1 minute' from generate_series(1, $1::int) n`, [missing]),
    act: async () => {
      const reply = await call('GET', '/api/requests', { headers })
      expect(reply.body.items).toHaveLength(20)
    },
  })
})
