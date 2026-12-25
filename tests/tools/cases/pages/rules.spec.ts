import { readdirSync, readFileSync } from 'node:fs'
import path from 'node:path'
import { pathToFileURL } from 'node:url'
import { expect, test } from '@playwright/test'

// rules/ 下每个小页面：data-stop、data-note 写着这个元素该被哪条规则报出来（@390 表示只在这个宽度），别的一条都不许多。
// id 是随手起的元素另写 data-name：报出来该叫什么、看到的字该填什么。
const folder = path.join(import.meta.dirname, 'rules')
const source = readFileSync(path.join(import.meta.dirname, '../../package/tool/page_rules.js'), 'utf8')
const config = {
  words: [{ no: '后端', use: '系统' }, { no: 'backend' }, { no: '申请', use: '申请单' }],
  formats: { date: ['YYYY-MM-DD', 'YYYY-MM-DD HH:mm'], money: ['¥#,##0.00'] },
}
type Finding = { rule: string; element: string; text: string; why: string }

for (const name of readdirSync(folder).filter((file) => file.endsWith('.html'))) {
  test(`规则 ${name}`, async ({ page }) => {
    for (const [width, height] of [[390, 844], [768, 1024], [1280, 800]] as const) {
      await page.setViewportSize({ width, height })
      await page.goto(pathToFileURL(path.join(folder, name)).href)
      await page.waitForFunction(() => [...document.images].every((image) => image.complete))
      const got = (await page.evaluate(`(${source})(${JSON.stringify({ width, ...(/^(project|rolling)\.html$/.test(name) ? config : {}) })})`)) as { stop: Finding[]; note: Finding[] }
      for (const level of ['stop', 'note'] as const) {
        const want = await page.evaluate(([level, width]) => [...document.querySelectorAll(`[data-${level}]`)].flatMap((el) =>
          el.getAttribute(`data-${level}`)!.split(' ').filter((one) => !one.includes('@') || one.endsWith(`@${width}`)).map((one) => `${one.split('@')[0]} ${el.getAttribute('data-name') ?? el.id}`)), [level, width] as const)
        // 里面自己滚的框有没有说一声，只在 rolling 那两页看
        const seen = got[level].filter((one) => one.rule !== 'unseen' || name.startsWith('rolling')).map((one) => `${one.rule} ${/#([\w-]+)$/.exec(one.element)?.[1] ?? `${one.element}“${one.text}”`}`)
        expect.soft(seen.sort(), `${name} ${width} ${level}`).toEqual(want.sort())
      }
    }
  })
}
