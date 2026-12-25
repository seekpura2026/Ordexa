import { readFileSync } from 'node:fs'
import path from 'node:path'
import { expect, test } from '@playwright/test'

// 两千个元素、每行都有按钮和长句的一页，规则一种宽度要在 300 毫秒内跑完。取三次里最快的：慢的那次是机器忙。
test('规则跑得快', async ({ page }, testInfo) => {
  const source = readFileSync(path.join(import.meta.dirname, '../../package/tool/page_rules.js'), 'utf8')
  const table = (rows: string) => `<html lang="zh-CN"><style>.f{overflow-x:auto}.f table{min-width:1800px}.f td{word-break:break-all}.f i{display:block;width:3.2em}</style><body><main data-main>${rows}</main></body></html>`
  const plain = table(`<table><tbody>${Array.from({ length: 200 }, (_, n) => `<tr><td>SO-20261224-${n}</td><td><span>得力牌彩色长尾夹十二只装，大号，适合装订五十页以上的会议资料</span></td><td><b>${n}</b></td><td>¥1,234.50</td><td>2026-12-24 10:30</td><td><button>详情</button> <button>撤回</button></td></tr>`).join('')}</tbody></table>`)
  // 最费事的样子：按钮全在框外面，每个格子都折行
  const folded = table(`<div class="f"><table><tbody>${Array.from({ length: 200 }, (_, n) => `<tr><td><i>行政中心</i></td><td><i>${n + 100} 件一箱</i></td><td><i>签字笔、复印纸、文件夹</i></td><td><button>详情</button> <button>撤回</button></td></tr>`).join('')}</tbody></table></div>`)
  for (const html of [plain, folded]) {
    await page.setContent(html)
    for (const width of [390, 1280]) {
      await page.setViewportSize({ width, height: 800 })
      const ran = await page.evaluate(`(() => { const run = ${source}; const all = [1, 2, 3].map(() => { document.body.style.paddingTop = Math.random() + 'px'; const t = performance.now(); run(${JSON.stringify({ width, formats: { date: ['YYYY-MM-DD HH:mm'], money: ['¥#,##0.00'] } })}); return performance.now() - t }); return { count: document.querySelectorAll('*').length, ms: Math.min(...all), all } })()`) as { count: number; ms: number; all: number[] }
      expect(ran.count).toBeGreaterThan(2000)
      await testInfo.attach('speed', { body: JSON.stringify({ width, ...ran }), contentType: 'application/json' })
      console.log(width, JSON.stringify(ran))
      expect(ran.ms).toBeLessThan(300)
    }
  }
})
