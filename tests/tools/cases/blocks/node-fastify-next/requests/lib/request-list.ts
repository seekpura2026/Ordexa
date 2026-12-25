import { pool } from './db.ts'
import type { Staff } from './who.ts'

export type Row = { id: string; item: string; quantity: number; name: string }

/** 员工看自己的，主管看本部门的；新的在前，一页 20 条。 */
export async function listRequests(who: Staff): Promise<Row[]> {
  const mine = who.role === '员工' ? 's.id = $1' : 's.department = (select department from staff where id = $1)'
  const { rows } = await pool().query(`select r.id::text, r.item, r.quantity, s.name from request r join staff s on s.id = r.staff_id where ${mine} order by r.created_at desc, r.id desc limit 20`, [who.id])
  return rows
}
