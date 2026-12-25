// 存盘：一个 SQLite 文件，只在主进程里碰。用 Electron 自带的 node:sqlite，不装别的。
import fs from 'node:fs'
import { DatabaseSync } from 'node:sqlite'
import { Refusal } from './calls.js'

/** 一步一步往上升，发出去的那几步不许再改，只往后加。
 *  加列、加表：旧版照样读得了，什么都不用写。改了、删了旧版要用的东西：写 breaks: true，旧版就不再打开它。
 *  @type {{ breaks?: boolean, sql: string }[]} */
export const STEPS = [
  { breaks: true, sql: `CREATE TABLE request (
      id INTEGER PRIMARY KEY,
      item TEXT NOT NULL CHECK (length(item) BETWEEN 1 AND 50),
      quantity INTEGER NOT NULL CHECK (quantity BETWEEN 1 AND 99)
    ) STRICT` },
  { sql: 'ALTER TABLE request ADD COLUMN received INTEGER NOT NULL DEFAULT 0 CHECK (received IN (0, 1))' },
]

/** 库里记着的版本号：能读它的最老那一版 × 1000 + 升到了第几步。
 *  直接看文件头，不经过 SQLite：新版写的数据，看一眼就放下，一个字节不动。 @param {string} file */
function versionOf(file) {
  if (!fs.existsSync(file)) return 0
  const head = Buffer.alloc(100), handle = fs.openSync(file, 'r')
  try { fs.readSync(handle, head, 0, 100, 0) } finally { fs.closeSync(handle) }
  return head.toString('latin1', 0, 15) === 'SQLite format 3' ? head.readUInt32BE(60) : 0
}

/** 整个升级在一个事务里：断在哪一步，都和没升过一样。 @param {DatabaseSync} db @param {string} file @param {typeof STEPS} steps */
function upgrade(db, file, steps) {
  const now = Number(db.prepare('PRAGMA user_version').get()?.user_version) % 1000
  if (now >= steps.length) return
  if (now) fs.copyFileSync(file, `${file}.v${now}.bak`) // 先留一份旧的
  let n = now
  try {
    db.exec('BEGIN EXCLUSIVE')
    for (; n < steps.length; n++) db.exec(steps[n]?.sql ?? '')
    db.exec(`PRAGMA user_version = ${(steps.findLastIndex((step) => step.breaks) + 1) * 1000 + steps.length}; COMMIT`)
  } catch (error) {
    if (db.isTransaction) db.exec('ROLLBACK')
    throw new Refusal('UPGRADE_FAILED', `第 ${n + 1} 步没做成，${error}`)
  }
}

/** @param {string} file */
export function open(file, steps = STEPS) {
  if (versionOf(file) / 1000 >= steps.length + 1) throw new Refusal('NEWER_DATA')
  const db = new DatabaseSync(file) // 日志用默认的，不开 WAL：一个程序自己用，关上以后只有一个文件，好备份
  try { upgrade(db, file, steps) } catch (error) { db.close(); throw error }
  return {
    list: () => db.prepare('SELECT id, item, quantity, received FROM request ORDER BY id DESC').all()
      .map((row) => ({ id: Number(row.id), item: String(row.item), quantity: Number(row.quantity), received: row.received === 1 })),
    /** @param {string} item @param {number} quantity */
    add: (item, quantity) => { db.prepare('INSERT INTO request (item, quantity) VALUES (?, ?)').run(item, quantity) },
    /** @param {number} id @param {boolean} received */
    receive: (id, received) => db.prepare('UPDATE request SET received = ? WHERE id = ?').run(received ? 1 : 0, id).changes === 1,
    close: () => db.close(),
  }
}
/** @typedef {ReturnType<typeof open>} Store */
