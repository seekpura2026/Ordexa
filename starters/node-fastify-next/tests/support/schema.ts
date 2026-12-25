import { readFileSync } from 'node:fs'
import pg from 'pg'
import { expect } from 'vitest'
import { migrate } from '../../scripts/migrate.mjs'
import { createEmptyDatabase, dropTestDatabase } from '../../scripts/test-db.mjs'

/** 一样东西叫什么 → 它是什么样。约束和索引拿内容当名字：叫法不同不算不一样。 */
type Shape = Map<string, string>

const OWN = 'schema_migrations' // 迁移自己的记录表，两边都不算

const LOOK = `
with mine as (
  select c.oid, c.relname, case when n.nspname = 'public' then '' else n.nspname || '.' end || c.relname as said
  from pg_class c join pg_namespace n on n.oid = c.relnamespace
  where c.relkind in ('r', 'p') and n.nspname not like 'pg\\_%' and n.nspname <> 'information_schema' and c.relname <> '${OWN}'
)
select '表 ' || said as name, '有' as shape from mine
union all
select '表 ' || said || ' 的列 ' || a.attname,
  format_type(a.atttypid, a.atttypmod) || case when a.attnotnull then ' 不能空' else ' 可以空' end
  || case when a.attidentity <> '' then ' 自动编号（' || case a.attidentity when 'a' then 'always' else 'by default' end || '）' else '' end
  || case when a.attgenerated <> '' then ' 算出来的 ' || pg_get_expr(d.adbin, d.adrelid) when d.adbin is not null then ' 默认 ' || pg_get_expr(d.adbin, d.adrelid) else '' end
from mine join pg_attribute a on a.attrelid = mine.oid and a.attnum > 0 and not a.attisdropped
left join pg_attrdef d on d.adrelid = a.attrelid and d.adnum = a.attnum
union all
select '表 ' || said || ' 的约束 ' || pg_get_constraintdef(k.oid), '有'
from mine join pg_constraint k on k.conrelid = mine.oid where k.contype <> 'n' -- 不能空已经写在列上
union all
select '表 ' || said || ' 的索引 ' || regexp_replace(pg_get_indexdef(i.indexrelid), ' INDEX .*? ON ', ' INDEX ON '), '有'
from mine join pg_index i on i.indrelid = mine.oid where not exists (select from pg_constraint k where k.conindid = i.indexrelid and k.contype in ('p', 'u', 'x'))
union all
select '表 ' || said || ' 的触发器 ' || t.tgname, pg_get_triggerdef(t.oid)
from mine join pg_trigger t on t.tgrelid = mine.oid where not t.tgisinternal
union all
select '类型 ' || t.typname, string_agg(e.enumlabel, '、' order by e.enumsortorder)
from pg_type t join pg_enum e on e.enumtypid = t.oid group by t.typname`

/** 拿 package/design/data.sql 直接建的库，和空库跑一遍迁移出来的，比表、列、约束、索引；再跑一遍迁移，什么都不该变。 */
export async function expectMigrationsMatchContract(): Promise<void> {
  const tag = `api_schema_w${process.env.VITEST_POOL_ID ?? 0}`
  try {
    const contract = await createEmptyDatabase(`${tag}_contract`)
    await connected(contract, (client) => client.query(readFileSync('package/design/data.sql', 'utf8'))).catch((error: Error) => {
      throw new Error(`package/design/data.sql 自己就执行不了：${error.message}`, { cause: error })
    })
    const migrated = await createEmptyDatabase(`${tag}_migrated`)
    await migrate(migrated)
    const [wanted, once] = [await look(contract), await look(migrated)]
    const wrong = compare(wanted, once, '合同', '迁移')
    if (wrong.length > 0) expect.fail(`迁移建出来的和 package/design/data.sql 有 ${wrong.length} 处不一样：\n${wrong.join('\n')}`)
    await migrate(migrated)
    const again = compare(once, await look(migrated), '第一遍', '第二遍')
    if (again.length > 0) expect.fail(`迁移再跑一遍，结构变了 ${again.length} 处：\n${again.join('\n')}`)
  } finally {
    await dropTestDatabase(tag)
  }
}

async function connected<T>(url: string, work: (client: pg.Client) => Promise<T>): Promise<T> {
  const client = new pg.Client({ connectionString: url })
  await client.connect()
  try {
    return await work(client)
  } finally {
    await client.end()
  }
}

async function look(url: string): Promise<Shape> {
  const { rows } = await connected(url, (client) => client.query<{ name: string; shape: string }>(LOOK))
  const shape: Shape = new Map()
  for (const { name, shape: value } of rows) shape.set(name, shape.has(name) ? `${shape.get(name)} 又${value}` : value) // 一模一样的约束写了两遍
  return shape
}

/** 逐条说；整张表没有的，只说表，不再一列一列说。 */
function compare(left: Shape, right: Shape, one: string, other: string): string[] {
  const lost = [...new Set([...left.keys(), ...right.keys()])].filter((name) => /^表 \S+$/.test(name) && left.has(name) !== right.has(name))
  return [...new Set([...left.keys(), ...right.keys()])].sort()
    .filter((name) => left.get(name) !== right.get(name) && !lost.some((table) => name.startsWith(`${table} 的`)))
    .map((name) => `- ${name}：${one}里${left.has(name) ? `是 ${left.get(name)}` : '没有'}，${other}出来${right.has(name) ? `是 ${right.get(name)}` : '没有'}`.replaceAll('里是 有', '里有').replaceAll('出来是 有', '出来有'))
}
