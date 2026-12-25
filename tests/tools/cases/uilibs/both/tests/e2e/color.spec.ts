import { readFileSync } from 'node:fs'
import type { Locator } from '@playwright/test'
import { expect, test } from '../support/page'
import { day } from './ui'

/** tokens.css 里的主色，写成浏览器报的样子。 */
const hex = /--color-primary:\s*#(\w{6})/.exec(readFileSync('app/tokens.css', 'utf8'))![1]!
const primary = `rgb(${[0, 2, 4].map((at) => parseInt(hex.slice(at, at + 2), 16)).join(', ')})`

/** 等颜色渐变完再比。 */
const css = (what: Locator, name: string) => what.evaluate(async (el, name) => {
  await Promise.all(el.getAnimations().map((a) => a.finished))
  return getComputedStyle(el).getPropertyValue(name)
}, name)

test('按钮、焦点圈、选中的日期都是 tokens.css 里的主色', async ({ page }) => {
  await page.goto('/')
  const button = page.getByRole('button', { name: '申领用品' })
  expect(await css(button, 'background-color')).toBe(primary)
  await page.keyboard.press('Tab')
  for (let n = 0; n < 5 && !(await button.evaluate((el) => el === document.activeElement)); n++) await page.keyboard.press('Tab')
  expect([await css(button, 'outline-color'), await css(button, 'border-top-color')]).toContain(primary)
  await button.click()
  await page.getByLabel('领用日期').click()
  await day(page, 25).click()
  await page.getByLabel('领用日期').click()
  await expect.poll(() => css(day(page, 25), 'background-color')).toBe(primary)
})
