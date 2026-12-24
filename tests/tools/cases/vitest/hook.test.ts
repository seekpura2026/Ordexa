import { beforeEach, describe, expect, test } from 'vitest'
beforeEach(() => { throw new Error('连不上数据库') })
describe('组', () => { test('B-111 钩子里出错', () => { expect(1).toBe(1) }) })
