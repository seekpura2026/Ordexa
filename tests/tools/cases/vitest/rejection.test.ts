import { expect, test } from 'vitest'
test('B-108 没人接的拒绝', () => { void Promise.reject(new Error('late')); expect(1).toBe(1) })
