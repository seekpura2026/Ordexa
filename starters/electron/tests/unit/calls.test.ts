import fs from 'node:fs'
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'
import { calls } from '../../src/calls.js'
import { open } from '../../src/store.js'

let store: ReturnType<typeof open>
beforeEach(() => { store = open(':memory:') })
afterEach(() => store.close())
const context = (save = async (name: string, _text: string) => name) => ({ store, save })

describe('参数在主进程这边再查一次', () => {
  test.each([undefined, null, 'A4 纸', {}, { item: '', quantity: 1 }, { item: '  ', quantity: 1 }, { item: '纸'.repeat(51), quantity: 1 },
    { item: 'A4 纸', quantity: 0 }, { item: 'A4 纸', quantity: 100 }, { item: 'A4 纸', quantity: 1.5 }, { item: 'A4 纸', quantity: '2' }, { item: ['A4 纸'], quantity: 1 }])('request-add %j', (input) => {
    expect(() => calls['request-add'](context(), input)).toThrow('BAD_REQUEST')
    expect(store.list()).toEqual([])
  })
  test.each([undefined, { id: '1', received: true }, { id: 1, received: 1 }, { id: -1, received: true }])('request-receive %j', (input) => {
    expect(() => calls['request-receive'](context(), input)).toThrow('BAD_REQUEST')
  })
})

test('没有这一条：NOT_FOUND', () => {
  expect(() => calls['request-receive'](context(), { id: 7, received: true })).toThrow('NOT_FOUND')
})

test('导出：引号、公式都不会让表格软件读错', async () => {
  store.add('=1+1', 1)
  store.add('3" 软盘', 2)
  const save = vi.fn(async () => '清单.csv')
  expect(await calls['request-export'](context(save))).toBe('清单.csv')
  expect(save).toHaveBeenCalledWith('办公用品申领.csv', '\uFEFF"物品","数量","领到了"\r\n"3"" 软盘","2","否"\r\n"\'=1+1","1","否"\r\n')
})

const CONTRACT = 'package/design/api.json'
test.runIf(fs.existsSync(CONTRACT))('登记的调用和 package/design/api.json 写的一样', () => {
  const paths = Object.keys(JSON.parse(fs.readFileSync(CONTRACT, 'utf8')).paths ?? {}).filter((one) => one.startsWith('/ipc/'))
  expect(Object.keys(calls).map((name) => `/ipc/${name}`).sort()).toEqual(paths.sort())
})
