import { expect, test } from 'vitest'
import { nothing } from './not-here'
test('B-106 找不到模块', () => { expect(nothing()).toBe(1) })
