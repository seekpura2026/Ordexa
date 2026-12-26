# 有原型、设计稿或截图时

只有负责人给了这些才读，只管有原型的那个面，别的面照 `5-pages.md` 做全。完整的原型是这个面的基础：设计师在它上面做样板，发给负责人看一次，不用等他点头。负责人说过不满意的、只有线框的，原型只管功能、字段和流程，样子按没有原型的走，要他点头，`look` 也不写“照原型”。原型用了哪个框架、哪个组件库，就用哪个；没用的，照 `5-pages.md` 第 2 节往下选，样子仍以原型为基础。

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

4. **量出数来**，先写进 `tokens.css`，再派设计师：颜色、字号、行高、间距、圆角、控件高，取浏览器算出来的值；差 1px、只出现一两次的，并到最近一档。键盘、焦点、下拉听组件库的。`surfaces.json` 里这个面的 `look` 以“照原型”开头（“照原型，1280 宽”）：工具看到它，和 `design/proto/` 里有它的图，就不要样板页那条决定。
5. **Demo 从原型做起。** 能离线打开的，复制成 `demo/index.html`，先改成可写（`sources/` 里的是只读的），补缺的页和状态，加上模板里的 `db` 和 `#页/状态` 直达，样板页换成设计师做好的，其余的页改用同一份 `tokens.css`。`examples/` 用它的样例数据，做出来才能一张对一张。它的代码不搬进产品。有几个面、只有其中一个有原型的，以模板的 `demo/index.html` 为底，把原型的页照样搬进去，颜色换成变量，数据改读 `examples/`。
6. **样板就是原型的那几页，在它上面做好。** 有哪些页、每页哪几个区和先后、怎么走、写的字（和资料打架、裁过的照裁的）、颜色、字体、字号、圆角，照原型；粗细、深浅（只在原型已有的颜色里换）、间距、对齐、细节做到位，做过以后以样板为准；没画的宽度和状态照它补，页面文件里标“原型没有”；招牌从它已经有的东西里长出来。对比度不够、手机上点不到、要左右滚的，改到刚好过线，记一条决定。原型和 `rules.json` 默认的规矩、`5-pages.md` 第 4 节的写法打架：样子和字照原型，把那条默认规矩改成原型的做法，`from` 写“原型”；会让人误会、丢数据，或者工具会拦的，照规矩改，记一条决定，发给负责人时一起说。设计师交回的话里列的改动，也先记成决定，再派人看样板。
7. **发给负责人一次**：样板和原型并排的图、补了哪些、和文字打架的怎么裁的。设计师要换布局或整套颜色的主意，做一张图和原型并排，写成建议，他点头才换；原型自己就一看是 AI 做的，这张一定要有。不回复就照样板做。
