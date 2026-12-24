import AxeBuilder from '@axe-core/playwright'
import { expect, type Page, type TestInfo } from '@playwright/test'

/**
 * 用官方 axe 扫当前页面，要求没有违规。
 * 先把页面带到要扫的状态，并且断言看到了那个状态，再调用它。
 * 它不关 CSP，登录后的页面直接用测试里那个 page 就行。
 * 完整结果附在报告里（名字必须是 axe），ordexa.py 会自己再核对一遍。
 */
export async function expectNoA11yViolations(page: Page, testInfo: TestInfo) {
  const status = await page.evaluate(
    () => (performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming | undefined)?.responseStatus ?? 0,
  )
  await testInfo.attach('page', { body: JSON.stringify({ url: page.url(), status }), contentType: 'application/json' })
  expect(status, `${page.url()} 没有正常打开，扫它没有意义`).toBeLessThan(400)

  const result = await new AxeBuilder({ page }).analyze()
  await testInfo.attach('axe', { body: JSON.stringify(result), contentType: 'application/json' })
  expect(result.passes.length, 'axe 什么都没扫到').toBeGreaterThan(0)
  expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).join(', ')}`)).toEqual([])
}
