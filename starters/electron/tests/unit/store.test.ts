import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { DatabaseSync } from 'node:sqlite'
import { afterEach, beforeEach, expect, test } from 'vitest'
import { open, STEPS } from '../../src/store.js'

let folder: string, file: string
beforeEach(() => { folder = fs.mkdtempSync(path.join(os.tmpdir(), 'supplies-')); file = path.join(folder, 'supplies.db') })
afterEach(() => fs.rmSync(folder, { recursive: true, force: true }))

const FIRST = STEPS.slice(0, 1)
/** 第 1 版写的一份数据。 */
const old = () => {
  open(file, FIRST).close()
  const db = new DatabaseSync(file)
  db.exec("INSERT INTO request (item, quantity) VALUES ('A4 纸', 2)")
  db.close()
}

test('写进去，关掉再开还在', () => {
  const store = open(file)
  store.add('A4 纸', 2)
  store.close()
  const again = open(file)
  expect(again.list()).toEqual([{ id: 1, item: 'A4 纸', quantity: 2, received: false }])
  again.close()
})

test('旧版写的数据升得上来，升之前留了一份一模一样的', () => {
  old()
  const before = fs.readFileSync(file)
  const store = open(file)
  expect(store.list()).toEqual([{ id: 1, item: 'A4 纸', quantity: 2, received: false }])
  store.close()
  expect(fs.readFileSync(`${file}.v1.bak`)).toEqual(before)
})

test('升到一半出错：和没升过一样，说是升级没做成', () => {
  old()
  const before = fs.readFileSync(file)
  const bad = [...STEPS, { sql: "UPDATE request SET item = '改坏了'; SELECT 没有这一列 FROM request" }]
  expect(() => open(file, bad)).toThrow('UPGRADE_FAILED')
  expect(fs.readFileSync(file).equals(before), '升级断在一半，数据变了：整个升级要放在一个事务里').toBe(true)
  open(file).close() // 修好以后照样升得上来
})

test('更新的版本写的：旧版打不开，一个字节不动', () => {
  open(file, [...STEPS, { breaks: true, sql: 'ALTER TABLE request RENAME COLUMN item TO name' }]).close()
  const before = fs.readFileSync(file)
  let said = '打开了'
  try { open(file).close() } catch (error) { said = (error as Error).message }
  expect(said, '旧版打开了更新的版本写的数据').toBe('NEWER_DATA')
  expect(fs.readFileSync(file).equals(before)).toBe(true)
  expect(fs.readdirSync(folder)).toEqual(['supplies.db'])
})

test('更新的版本只加了一列：旧版照样读写，版本号不倒退', () => {
  open(file).close()
  const store = open(file, [...STEPS, { sql: 'ALTER TABLE request ADD COLUMN note TEXT' }])
  store.add('订书钉', 1)
  store.close()
  const back = open(file)
  back.add('A4 纸', 2)
  expect(back.list().map((one) => one.item)).toEqual(['A4 纸', '订书钉'])
  back.close()
  expect(fs.readFileSync(file).readUInt32BE(60)).toBe(1003)
})

test('不是数据库的文件：报错，不改它', () => {
  fs.writeFileSync(file, '这不是数据库'.repeat(50))
  const before = fs.readFileSync(file)
  expect(() => open(file)).toThrow(/not a database/)
  expect(fs.readFileSync(file).equals(before)).toBe(true)
})
