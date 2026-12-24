import { expect, test } from 'vitest'
test('B-116 resolves', async () => { await expect(Promise.resolve(1)).rejects.toThrow() })
test('B-117 snap', async () => { expect(1).toMatchInlineSnapshot(`2`) })
test('B-118 waits', async () => { await expect.poll(()=>1,{timeout:200}).toBe(2) })
test('B-119 timeout', async () => { await new Promise(()=>{}) },300)
