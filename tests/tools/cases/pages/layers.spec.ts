import type { Page } from '@playwright/test'
import { checkState, expect, test } from '../support/page'

// 换宽度以后，原来开着的弹层自己关了，查到的就是关着的页面
const open = async (page: Page, body: string, script = '') => {
  await page.route('http://toy.test/**', (route) => route.fulfill({ contentType: 'text/html; charset=utf-8', body: `<!doctype html><html lang="zh-CN"><head><title>申领</title><meta name="viewport" content="width=device-width"><style>button,[role=option],[role=menuitem]{min-height:44px;min-width:44px;font-size:16px;color:#000;background:#fff} .pop{position:absolute;top:260px;left:8px;background:#fff;border:1px solid} ${script ? '' : '@media(min-width:700px){#menu{display:none}}'}</style></head><body><main data-main><h1>办公用品申领</h1>${body}</main><script>${script}</script></body></html>` }))
  await page.goto('http://toy.test/')
}
const SELECT = '<button id="b" role="combobox" aria-label="状态" aria-expanded="false" aria-controls="list">全部</button><div id="list" role="listbox" aria-label="状态的选项" class="pop" hidden><div role="option" tabindex="0" aria-selected="false">已批准</div></div>'
const TOGGLE = 'const show=(on)=>{list.hidden=!on;b.setAttribute("aria-expanded",on)};b.onclick=()=>show(list.hidden);'
const rules = (testInfo: { attachments: { name: string; body?: Buffer }[] }) => JSON.parse(String(testInfo.attachments.filter((a) => a.name === 'rules').at(-1)!.body))

test('窗口一变宽窄就自己关的下拉：拦下来，说清哪种宽度、哪个弹层', async ({ page }, testInfo) => {
  await open(page, SELECT, TOGGLE + 'addEventListener("resize",()=>show(false))')
  await page.getByRole('combobox').click()
  const error = await checkState(page, testInfo, '下拉打开').catch((e: Error) => e.message)
  expect(error).toContain('“下拉打开”有 1 处要改：\n- [closed] 390 宽 div#list“状态的选项”：')
  await page.getByRole('combobox').click()
  await checkState(page, testInfo, '下拉打开', { reopen: () => page.getByRole('combobox').click() })
  expect(rules(testInfo).widths[1280].note).toEqual([])
})

test('一直开着的，换个地方画的，都不算关了', async ({ page }, testInfo) => {
  await open(page, SELECT, TOGGLE)
  await page.getByRole('combobox').click()
  await checkState(page, testInfo, '下拉打开')
  await open(page, SELECT, TOGGLE + 'addEventListener("resize",()=>{const el=document.getElementById("list");el.replaceWith(el.cloneNode(true))})')
  await page.getByRole('combobox').click()
  await checkState(page, testInfo, '下拉打开')
})

test('只有手机上才有的菜单，宽的时候样式把它藏起来：不拦，说一句', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 390, height: 800 })
  await open(page, '<div id="menu"><button aria-label="菜单">开</button><ul id="list" role="menu" aria-label="去哪" class="pop"><li role="menuitem" tabindex="0">订单</li></ul></div>')
  await checkState(page, testInfo, '菜单打开', { reopen: () => page.getByRole('button', { name: '菜单' }).click({ timeout: 1000 }) })
  expect(rules(testInfo).widths[390].note).toEqual([])
  expect(rules(testInfo).widths[768].note).toEqual([expect.objectContaining({ rule: 'closed', element: 'ul#list', why: expect.stringContaining('样式把它藏起来了') })])
})

test('别的几种弹层，自己关了一样拦', async ({ page }, testInfo) => {
  const gone = 'addEventListener("resize",()=>setTimeout(()=>document.getElementById("x")?.remove(),50))'
  for (const [body, says] of [
    ['<dialog id="x" aria-label="确认"><button>好</button></dialog>', 'dialog#x“确认”'],
    ['<div popover id="x" aria-label="筛选">只看我的</div>', 'div#x“筛选”'],
    ['<div style="position:fixed;inset:0;background:#fff"><div id="x" role="dialog" aria-modal="true" aria-label="新申领"><button>好</button></div></div>', 'div#x“新申领”'],
    ['<div class="ant-picker-dropdown pop" id="x">十二月</div>', 'div#x“十二月”'],
  ] as const) {
    await open(page, body, gone + ';const x=document.getElementById("x");x.showModal?.();if(x.popover)x.showPopover();x.querySelector("button")?.focus()')
    await expect(checkState(page, testInfo, '开着'), says).rejects.toThrow(`[closed] 390 宽 ${says}`)
  }
})

test('过几秒自己收起来的提示条，组件库给它 role=dialog 的，不算弹层关了', async ({ page }, testInfo) => {
  const toast = (live: string) => `<div role="region" aria-label="通知" ${live}><div id="toast" role="dialog" aria-label="已提交" style="position:fixed;right:8px;bottom:8px;background:#fff">已提交</div></div>`
  const away = 'addEventListener("resize",()=>setTimeout(()=>document.getElementById("toast")?.remove(),300))'
  await open(page, toast('aria-live="polite"'), away)
  await checkState(page, testInfo, '已提交')
  await open(page, toast(''), away)
  await expect(checkState(page, testInfo, '已提交')).rejects.toThrow(/\[closed\] .*“已提交”/)
})
