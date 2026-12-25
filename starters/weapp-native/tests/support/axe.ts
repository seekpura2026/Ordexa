import AxeBuilder from '@axe-core/playwright'
import { expect, type Page, type TestInfo } from '@playwright/test'

/**
 * 用官方 axe 扫当前页面，要求没有违规。写在页面测试里：走到一个状态，断言看到了它，就在原地扫。
 * state 和 acceptance.json 里这条行为的 states 一字不差；走过几个状态就调用几次。
 * 它不关 CSP，登录后的页面直接用测试里那个 page 就行。
 * expected：这一页本来就该是 404、403，在 checkState 的 fails 里写明过；照样扫。
 * status：这一页打开时服务器回的状态码，checkState 给；不给就自己问浏览器。
 * 完整结果附在报告里（名字必须是 axe），ordexa.py 会自己再核对一遍。
 */
export async function expectNoA11yViolations(page: Page, testInfo: TestInfo, state: string, { expected = false, status: given }: { expected?: boolean; status?: number } = {}) {
  const status = given ?? await page.evaluate(
    () => (performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming | undefined)?.responseStatus ?? 0,
  )
  await testInfo.attach('page', { body: JSON.stringify({ state, url: page.url(), status, ...(expected ? { expected } : {}) }), contentType: 'application/json' })
  expect(status, `“${state}”：${page.url()} 回的是 ${status}，是服务自己出错了：修好它再扫。5 开头的写进 fails 也不放行；要看“出错了”的样子，让页面好好打开，里面的那个请求失败`).toBeLessThan(500)
  if (!expected) expect(status, `“${state}”：${page.url()} 没有正常打开，扫它没有意义。本来就该是 ${status} 的页，在 checkState 的 fails 里写 '${status} ${new URL(page.url()).pathname}'`).toBeLessThan(400)

  // Electron 不许测试另开一页，axe 默认的收尾要另开一页，那里用旧的办法
  const desktop = await page.evaluate(() => navigator.userAgent.includes('Electron/'))
  const result = await new AxeBuilder({ page }).setLegacyMode(desktop).analyze()
  await testInfo.attach('axe', { body: JSON.stringify({ state, ...result }), contentType: 'application/json' })
  expect(result.passes.length, `“${state}”：axe 什么都没扫到`).toBeGreaterThan(0)
  expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).join(', ')}`), `“${state}”有无障碍违规`).toEqual([])
}
