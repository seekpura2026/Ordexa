import { expect, test } from '@playwright/test'
import { nothing } from './not-here'
test('B-210 找不到模块', async () => { expect(nothing()).toBe(1) })
