# 有原型、设计稿或截图时

只有负责人给了这些才读，只管有原型的那个面，别的面照 `5-pages.md` 做全。他已经定过样子：这个面不做第 3 节的两版和点头，其余各节照做。原型用了哪个框架、哪个组件库，就用哪个；没用的，照 `5-pages.md` 第 2 节往下选，样子仍听原型。

第 1 步做前三条，第 5 步从第 4 条接着。

## 第 1 步

1. **列清单，再截图。** 读原型的源码，列出每一屏、弹窗、出错、空状态，和怎么走到；大的先找路由表和数据，不从头读到尾。每页这时就编好 `P-01` 这样的号，以后不改。
   - 照清单写死每一步怎么点，不让脚本自己乱点：登录和弹窗后面的它走不到。存成 `package/design/proto/P-03-库存不够-1280.png`，逐张打开看：截到的可能是换页之前那一屏。
   - 原型画的那一种宽度，全部截；它自己有分界的，每一段各截主要状态。
   - 交来的就是截图，直接改名放进去。纸质单据的照片不是原型：转成文字版，另记一条决定，打印的照它排。
2. **查漏。** 源码里的中文，逐句去截图时页面上的字里找。没露过面的，就是漏了一屏，或者是废稿；样例数据、注释里的字不算漏。
3. **写成文字版** `sources/原型.html.md`：一屏一行，每个能点的一行，每句带规则的话一行；一处的几个按钮和报错可以并成一行。

截图和查漏用这一段，存成 `construction/proto.cjs`，第 5 步核对 Demo 还要用：

```js
// 在工作目录运行：NODE_PATH=<装了 playwright 的目录>/node_modules node construction/proto.cjs
const { chromium } = require('playwright'), fs = require('fs')
const file = 'sources/原型.html', out = 'package/design/proto', widths = [1280]
const shots = {                                  // 一屏一行：名字，怎么走到
  'P-02-默认': async (p) => {},
  'P-03-库存不够': async (p) => { await p.getByText('李雷').click(); await p.getByText('批准').click() },
}
;(async () => {
  const browser = await chromium.launch(), seen = []
  fs.mkdirSync(out, { recursive: true })
  for (const width of widths) for (const [name, walk] of Object.entries(shots)) {
    const p = await browser.newPage({ viewport: { width, height: 800 } })
    await p.goto('file://' + encodeURI(process.cwd() + '/' + file))
    await walk(p)
    await p.waitForTimeout(500)                  // 等动画停
    await p.screenshot({ path: `${out}/${name}-${width}.png`, fullPage: true })
    seen.push(await p.innerText('body'))
    await p.close()
  }
  await browser.close()
  const said = new Set(fs.readFileSync(file, 'utf8').match(/[\u4e00-\u9fff][^<>"'`{}\n]*/g))
  for (const s of said) if (!seen.join('\n').includes(s.trim())) console.log('没露过面：' + s.trim())
})()
```

## 第 5 步

4. **量出数来**，写进 `tokens.css`：颜色、字号、行高、间距、圆角、控件高，取浏览器算出来的值；差 1px、只出现一两次的，并到最近一档。样子听原型，键盘、焦点、下拉听组件库的。`system.md` 的“方向”写“照原型”，只有一个面有的，写明是哪个面。`surfaces.json` 里这个面的 `look` 以“照原型”开头（“照原型，1280 宽”）：工具看到它，和 `design/proto/` 里有它的图，就不要样板页那条决定。
5. **Demo 就是原型。** 能离线打开的，复制成 `demo/index.html`，只补缺的页和状态，不重画。`examples/` 用它的样例数据，做出来才能一张对一张。它的代码不搬进产品。只有一个面有原型的，以模板的 `demo/index.html` 为底，把原型的页照样搬进去，颜色换成变量，数据改读 `examples/`。
6. **原型画的宽度，一处不改；没画的宽度和状态，照它的样子补**，页面文件里标“原型没有”。只有对比度不够、手机上点不到、要左右滚这三样，改到刚好过线，记一条决定。
7. **发给负责人一次**：补了哪些、和文字打架的怎么裁的、哪几处建议改。不回复就照原型。
