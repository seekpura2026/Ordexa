# 微信小程序

原生小程序（wxml、wxss、TypeScript）加 TDesign 组件。页面在普通浏览器里就能跑、能测，不用装开发者工具，不用账号。

## 三层，各说各的

| 层 | 命令 | 说明什么 | 不说明什么 |
|---|---|---|---|
| 1 浏览器替身 | `pnpm exec playwright test` | 真代码跑起来：绑定、跳转、请求、画布、每个状态、对比度、字号、点不点得到、有没有被胶囊挡住 | 微信里的真样子、扫码付款授权、键盘、震动、卡不卡、iOS 和安卓的差别 |
| 2 微信官方编译 | `node scripts/compile.cjs`，不联网、不登录 | 微信的编译器收这份代码；体积没超 | 跑起来对不对 |
| 3 开发者工具和真机 | `node scripts/upload.mjs preview` 出二维码，人看完填 `device-check.json`，`node scripts/device.mjs` 核对 | 微信里真的走得通 | |

第 3 层要负责人的 AppID 和上传密钥。没有就报“没做”、退出 1，交付时照写“没做”。三层不合成一句“通过”。截图右上角印着“浏览器替身”，不叫它小程序截图。

`preview/` 里的 `view`、`button`、`wx.request` 都是我们写的替身（连编译和服务器约 1200 行）。用到没写过的内置组件、属性、事件、`wx` 接口，编译或运行时停下来报名字：补一个替身，或者把这个状态放到第 3 层去看，**不要写一个空的骗过去**。升级 glass-easel 三个包时，把页面测试全跑一遍。

## 写页面

- 请求只走 `utils/request.ts` 的 `call`，出错都是 `ApiError`，看 `kind`：`offline`、`timeout`、`login`、`refused`、`server`。cookie 它会存、会带，和网页共用一个后端不用改接口。
- 接口地址在 `utils/config.ts`。体验版、正式版的域名要 https、要备案、要在公众平台登记。
- 颜色和字号只用 `app.wxss` 里的变量。它的 `page {}` 由 `node scripts/theme.mjs` 照 `package/design/tokens.css` 生成，不要手改；`pnpm check` 会核对。TDesign 默认的橙色标签、红色文字按钮对比度不够，生成时已经加深。
- 主内容写 `data-main`。能点的 `view` 写 `aria-role="button"`，只有图标的写 `aria-label`。
- 按钮高至少 96rpx（320 宽的手机上才有 40px），所以 TDesign 的 `size="small"` 和步进器不能单独当按钮用；输入框加 `t-class-input="field"`；字不小于 26rpx。
- 页面最多叠十层：来回跳的用 `redirectTo`，换栏目用 `switchTab`。固定在底部的加 `env(safe-area-inset-bottom)`。右上角的胶囊归微信，用原生导航栏最省事。
- `app.json` 不写 `"style": "v2"`：它给自带的按钮加一套样式，和 TDesign 打架，TDesign 的文档也要求去掉。默认 WebView 渲染，不开 Skyline：它的样式规则和浏览器差得远，浏览器里看过的就不算数了。
- 登录：`wx.login` 拿到的 code 交给自己的后端去换 openid，只能用一次。AppSecret 只放后端，`api.weixin.qq.com` 不许在小程序里调。替身给的 code 是假的，测试时后端把换 openid 的请求发给一个假的微信。
- 下拉刷新在浏览器里做不出，测试写 `await page.evaluate(() => preview.pullDown())`。

**用一个 TDesign 组件**，三步。抄自 skill 的 `tests/tools/cases/weapp/app/`，那几页在浏览器替身里跑过，也过了官方编译：

1. 页面的 `index.json` 的 `usingComponents` 里点名，用一个写一个，路径是 `tdesign-miniprogram/<名字>/<名字>`。漏写或写错，编译停下来报“找不到组件”：

   ```json
   { "usingComponents": { "t-button": "tdesign-miniprogram/button/button", "t-tag": "tdesign-miniprogram/tag/tag", "t-input": "tdesign-miniprogram/input/input" } }
   ```

2. `index.wxml` 里照名字写。事件用 `bind:`，输入框的值在 `event.detail.value`：

   ```html
   <t-tag wx:if="{{item.bulk}}" variant="light" theme="warning">大宗</t-tag>
   <t-input label="数量" type="number" value="{{quantity}}" maxlength="3" t-class-input="field" bind:change="setQuantity" />
   <t-button block theme="primary" size="large" bind:tap="add">新建申请</t-button>
   ```

3. 颜色不在页面里写。`theme="primary"` 的底色是 `app.wxss` 里的 `--td-brand-color`，`warning`、`danger`、`success` 也各有一个，都是 `node scripts/theme.mjs` 从 `tokens.css` 的 `--color-primary`、`--color-warning`、`--color-danger`、`--color-success` 算出来的。换颜色改 `tokens.css`，再跑它一遍；自己写的 `view` 用 `var(--color-primary)`，两边就是一个颜色。

## 做得有设计

替身里有画布、自己的字、满屏的头部、动效、震动和声音。一整页的例子（满屏头部、画布上一串会晃的回形针、一款标题字）在 skill 的 `tests/tools/cases/weapp/hero/`，主包一共 48 KB。

**画布**：`<canvas type="2d" id="x" aria-role="img" aria-label="画的是什么">`，用 `createSelectorQuery().select('#x').fields({ node: true, size: true })` 拿节点。
- 宽高自己乘 `pixelRatio`，不乘就糊。一边最大 1365，满屏的画布在 3 倍屏上会过，写 `Math.min(pixelRatio, 1365 / 长的那边)`；过了，替身停下来说。
- `requestAnimationFrame`、`createImage`、`createPath2D` 都从画布节点上调，逻辑层没有全局的。离开页面（`onHide`、`onUnload`）要停掉。
- 画的东西读屏读不到。不写 `aria-label` 就是无障碍问题，页面测试会红；纯装饰的写 `aria-hidden="true"`。

**自己的字**：

| 办法 | 页面上的字 | 画布里的字 | 占主包 |
|---|---|---|---|
| `wx.loadFontFace({ global: true, source: 'url("https://…")' })`，写在 `app.ts` | 能 | 能（基础库 3.7.9 起默认就能；自己写 `scopes` 时带上 `native`） | 不占 |
| `wx.loadFontFace` 用 Data URL | 能，基础库 3.7.9 起 | 同上 | 占，是原文件的 4/3 |
| wxss 里 `@font-face`，`src` 写 base64 | 官方页没有写，没在微信里看过 | 替身当作不能，用了就停 | 占，是原文件的 4/3 |

- 只有标题几个字用它：用 `pyftsubset`（fonttools，MIT）只留用到的字，30 个汉字约 10 KB，写成 Data URL 放在 `.ts` 里，用 `loadFontFace` 装。不用网址。
- 正文整套用它：中文字体有几 MB，过了 2 MB 主包放不下，只能放 https 网址。服务器要允许跨域（来源是 `servicewechat.com`），`content-type` 写对，格式用 TTF 或 WOFF，WOFF2 在旧 iOS 上不行。
- 没装好之前先显示系统的字，画布要等它装完再画。`global` 不写就只在当前页面算数。
- 字体的许可要允许放进软件（如 SIL OFL），写在字体文件旁边。

**自定义导航栏**：页面 json 写 `"navigationStyle": "custom"`，页面顶到屏幕最上面，胶囊还在原处。标题照 `wx.getMenuButtonBoundingClientRect()` 摆，左边界 `left` 往右让开；不写死数字，每种手机不一样。字或按钮被胶囊、刘海挡住，`checkState` 会红（规则名 `capsule`）。没有了微信的标题，页面自己写一个 `aria-role="heading" aria-level="1"`，也要自己给返回的办法。替身打开时窗口高 800 以上就当有刘海（状态栏 59），测试里先 `setViewportSize({ width: 430, height: 932 })` 再打开，两种都看一次。真手机的数各不相同，以第 3 层为准。

**动效**：wxss 的 `animation`、`transition`、`@keyframes`。都要在 `@media (prefers-reduced-motion: reduce)` 里关掉。画布在逻辑层，读不到这个设置，就读一个被它关掉的样式：`.select('#sheet').fields({ computedStyle: ['animationName'] })` 是 `none` 就只画一张不动的。官方页没有写微信认不认这条媒体查询，没在微信里看过。

**震动和声音**：`wx.vibrateShort`、`vibrateLong` 在浏览器里感觉不到，调了记一笔，测试读 `await page.evaluate(() => preview.did)`。`wx.createInnerAudioContext` 真的放，放不了走 `onError`；`play`、`stop` 也记。

## 手机和微信才答得上来的

扫码、付款、选图、拍照、打电话、位置、手机号、订阅消息，浏览器里没有。测试先说好手机怎么答，再去点，没说好就调的停下来报名字：

```ts
import { file, phone } from '../support/phone'
await phone(page, 'scanCode', { result: 'CABINET-7' })
await phone(page, 'requestPayment', '取消')          // 用户点了取消
await phone(page, 'getLocation', '不允许')           // 用户不给
await phone(page, 'getPhoneNumber', { code: 'x' })   // <button open-type="getPhoneNumber">
await phone(page, 'chooseMedia', { tempFiles: [{ tempFilePath: file('tests/files/a.png') }] })
```

- 一次说好只答一次，按先后答。接口名和给的东西有类型检查。
- 这只说明我们的代码接住了这个回答，不说明手机真的这样答。答过的，截图最上面写着“测试替手机答了：scanCode”，Playwright 报告的 `annotations` 里有答了什么。真的那一遍写进 `device-check.json`，在第 3 层看。
- 每个都要有取消和不允许的说法。失败时 `errMsg` 里取消的有 `cancel`，不允许的各接口、各系统不一样，不要拿整句去比。
- `wx.uploadFile`、`wx.downloadFile` 真的发请求，不用 `phone()`：选来的文件原样传给后端。它们的域名在公众平台要另外登记。上传、下载的进度没有替身，用了就停。

**付款**：钱收没收到，只有后端说了算。`wx.requestPayment` 的 `success` 只当“去问后端”的信号，不能当付了款。

| 谁 | 做什么 |
|---|---|
| 小程序 | 点付款时向自己的后端要付款参数，按钮点过就先不能再点 |
| 后端 | 建一张“没付”的订单，金额自己算，不用小程序给的。向微信支付下单，拿到 `prepay_id`（2 小时有效），用商户私钥签名，把 `timeStamp`、`nonceStr`、`package`、`signType: 'RSA'`、`paySign` 给小程序 |
| 小程序 | `wx.requestPayment`。不管成没成，都去问自己的后端这张订单付了没有，照后端说的显示；`fail cancel` 是用户自己取消 |
| 后端 | **微信支付调回调地址，这一步才算付了款**：先验签，再解密，核对订单号和金额，改成“付了”，5 秒内应答。同一个通知会来好几次，要能重复收。没等到回调就用商户订单号去查，查到的也算数 |

私钥、APIv3 密钥只放后端。测试时：`phone()` 说小程序那一头怎么答；后端那一头，测试拿一对测试密钥签一个回调发给它，再看订单变没变。必须有一条测试：小程序收到 `success`、回调没来，订单还是“没付”。真的付一笔要商户号，没有就写“没做”。

## 测试

- `tests/unit/` 用 Vitest 测纯函数；`tests/e2e/` 用 Playwright，`test`、`expect`、`checkState` 从 `tests/support/page.ts` 来，每个状态查 375、320、430 三种宽度。要换就改 `package/surfaces.json` 里这个面的 `sizes`，用工具跑、直接跑都照它；没有这个文件时才用 `playwright.config.ts` 里的 `metadata.sizes`。
- 一个测试进程一个端口、一份数据（`E2E_PORTS`）。`/api` 转给谁，看 `preview/backend.mjs` 开头：上一层是后端项目就自动构建、启动它，连真的库。
- 后端是别人的、测试时调不到，才写 `tests/fake-api.mjs`。用了它，交付时写明“没有连真后端”。

## 放进别的项目

后端用 `node-next` 或 `node-fastify-next` 时，整个目录放到它的 `weapp/`。外面改四处：

1. `tsconfig.json` 的 `exclude` 加 `"weapp"`；`.dockerignore` 加一行 `weapp`。
2. `package/commands.json` 接上这些，原来的层都留着。两层都要写 `"in": "weapp"`，意思是到那个目录里跑；不写，`exam` 报 `Requiring @playwright/test second time`，看不出是为什么：

```json
{
  "install": "pnpm install --frozen-lockfile && pnpm --dir weapp install --frozen-lockfile",
  "check": "pnpm typecheck && pnpm lint && pnpm --dir weapp check",
  "build": "pnpm build && node weapp/scripts/compile.cjs",
  "code": ["weapp/miniprogram/**"],
  "test": {
    "weapp-unit": {"in": "weapp", "run": "pnpm exec vitest run", "kind": "vitest", "files": ["weapp/tests/unit/**/*.test.ts"]},
    "weapp": {"in": "weapp", "run": "pnpm exec playwright test", "kind": "playwright", "files": ["weapp/tests/e2e/**/*.spec.ts"]}
  }
}
```

3. `package/deploy.json` 照后端的写，只在 `build` 后面接上 ` && pnpm --dir weapp install --frozen-lockfile && node weapp/scripts/compile.cjs`。
4. 打开看：`node weapp/scripts/open.mjs`，后端带演示数据和账号一起开。

## 只有小程序时的部署演练

后端是别人的、或者没有后端，`deploy.json` 就用这里这份，步骤都在 `scripts/rehearse.mjs`。演练的是装得上、停得掉、升得了、退得回：`up` 用编译好的那份在 `{port}` 上开浏览器替身；“手机”是 `{dir}` 里一份浏览器的用户目录，`wx.setStorage` 存的都在里面，换版本不动它；`smoke` 用这只手机打开首页，看到有字的 `data-main` 才算过，停掉以后它必须失败。

- 手机里存东西的（草稿、送货地址、登录），`surfaces.json` 的 `keeps` 写“存在用户自己那里：……”，`backup`、`wipe`、`restore` 照旧不需要；什么都不存就写“不存”。有东西存的，写 `scripts/stored.mjs`：`export async function mark(page)` 从页面写一样，`export async function read(page)` 从页面读出来返回一句话，没存过返回空的。`deploy.json` 里把 `mark`、`read` 从 `not_needed` 挪到 `steps`：`"mark": "node scripts/rehearse.mjs mark {dir} {port}"`，`read` 一样。例子在 skill 的 `tests/tools/cases/weapp/hero/scripts/stored.mjs`。
- `deploy.json` 写了 `mark`、`read`，`rehearse` 就在换版本前后各读一遍，不一样就不过。新版改了存的名字或样子，要认得旧的；退回去时旧版也要读得了新版存过的。
- **没跑的**：真正的上传、提审、发布，要负责人给账号，照下面的清单做。微信里旧版本换新版本、用户手机里存的还在不在，也只有真机才知道。写进 `package/surfaces.json` 这个面的 `not_run`，工具会一路带到最后一句话：

```json
{"id": "weapp", "title": "顾客小程序", "used": "看", "who": "顾客，微信里扫码进来", "enter": "扫码打开首页，不登录能看",
 "first": "unit", "walk": "e2e", "sizes": [375, 320, 430], "a11y": "axe", "look": "三种宽度的截图",
 "keeps": "存在用户自己那里：送货地址在顾客手机里", "ship": "官方编译、量包大小；换版本以后手机里存的还在",
 "not_run": [{"what": "真正的上传、提审、发布", "needs": "N-01"}, {"what": "真机里走一遍主旅程", "needs": "N-01"}]}
```

## 上线清单

1. `node scripts/compile.cjs` 过。单个包 2 MB、合计 30 MB（服务商代开发 20 MB，设 `WEAPP_TOTAL_MB=20`）。
2. 部署演练过了：有后端的照后端的 `deploy.json`，只有小程序的照上一节。
3. **旧小程序配新后端**：`node scripts/old-weapp.mjs <上一次发布的标签>`。用户手机里的旧版本不会马上换，后端先上线的那段时间是旧小程序在调新接口。它取出旧提交，用旧的小程序和旧的页面测试对着现在的后端跑名字里写着“主旅程”的那几条。第一次发布不用跑。
4. 负责人给：AppID、代码上传密钥、（开了白名单的）这台机器的出口 IP、登记好的域名、类目、《用户隐私保护指引》、备案。密钥放在仓库外面。
5. `WEAPP_APPID=… WEAPP_KEY_FILE=… node scripts/upload.mjs preview`，照 `device-check.json` 在真机上走，看完填上谁、哪天、什么手机、哪个提交；`node scripts/device.mjs` 过。看过以后又改了小程序，要重看。
6. `node scripts/upload.mjs upload 1.2.0 "这一版改了什么"`，在公众平台设成体验版，再提审、分阶段发布。有账号的，给审核的人一个测试账号。

## 数字从哪来

2026-12-25 打开原页核过。微信会改，上线前再看一眼。

| 数字 | 原页 |
|---|---|
| 单个分包、主包 2 MB，合计 30 MB，服务商代开发 20 MB | https://developers.weixin.qq.com/miniprogram/dev/framework/subpackages.html |
| 域名要 https、要备案，不能是 IP 或 localhost；同时最多 10 个请求；默认等 60 秒；有回话就进 `success`；`api.weixin.qq.com` 不能在小程序里调 | https://developers.weixin.qq.com/miniprogram/dev/framework/ability/network.html |
| 登录的 code 只能用一次；`session_key` 不下发给小程序 | https://developers.weixin.qq.com/miniprogram/dev/framework/open-ability/login.html |
| 页面最多叠十层 | https://developers.weixin.qq.com/miniprogram/dev/api/route/wx.navigateTo.html |
| 底部栏 2 到 5 个；`"style": "v2"` 是启用新版组件样式 | https://developers.weixin.qq.com/miniprogram/dev/reference/configuration/app.html |
| 用 TDesign 要去掉 `"style": "v2"` | https://github.com/Tencent/tdesign-miniprogram/blob/develop/packages/tdesign-miniprogram/site/docs/getting-started.md |
| 画布一边最大 1365，不设宽高时是 300×150 | https://developers.weixin.qq.com/miniprogram/dev/component/canvas.html |
| 画布怎么拿、像素比自己乘 | https://developers.weixin.qq.com/miniprogram/dev/framework/ability/canvas.html |
| `loadFontFace`：https 或 Data URL（3.7.9 起），`scopes` 的 `native` 管画布，TTF、WOFF，跨域 | https://developers.weixin.qq.com/miniprogram/dev/api/ui/font/wx.loadFontFace.html |
| `navigationStyle: custom` 只留胶囊；胶囊的位置以屏幕左上角为原点 | https://developers.weixin.qq.com/miniprogram/dev/reference/configuration/page.html 、 https://developers.weixin.qq.com/miniprogram/dev/api/ui/menu/wx.getMenuButtonBoundingClientRect.html |
| 小程序付款的顺序；回来以后要查单；`prepay_id` 2 小时有效；按钮要防重复点 | https://pay.weixin.qq.com/doc/v3/merchant/4012791911 |
| 不可只依赖前端回调，以查单和支付成功回调为准；取消是 `requestPayment:fail cancel` | https://pay.weixin.qq.com/doc/v3/merchant/4012791898 |
| 下单；回调要验签、5 秒内应答、会重复来；用商户订单号查 | https://pay.weixin.qq.com/doc/v3/merchant/4012791897 、 https://pay.weixin.qq.com/doc/v3/merchant/4012791902 、 https://pay.weixin.qq.com/doc/v3/merchant/4012791900 |
| 手机号的 code 5 分钟有效、只能用一次，由后端去换；每次 0.03 元；个人主体用不了 | https://developers.weixin.qq.com/miniprogram/dev/framework/open-ability/getPhoneNumber.html |
| 上传是 POST 的 multipart/form-data；下载一次最大 200 MB，回了话就算成功 | https://developers.weixin.qq.com/miniprogram/dev/api/network/upload/wx.uploadFile.html 、 https://developers.weixin.qq.com/miniprogram/dev/api/network/download/wx.downloadFile.html |
| 上传要代码上传密钥；IP 白名单可以不开，官方建议开 | https://developers.weixin.qq.com/miniprogram/dev/devtools/ci.html |

## 依赖和许可

版本都写死。只有 `tdesign-miniprogram`（MIT）会进小程序的包。其余只在开发时用：glass-easel 五个包、miniprogram-ci、miniprogram-api-typings、webpack、css-loader、Vitest、oxlint、`@types/node` 是 MIT；Playwright、TypeScript 是 Apache-2.0；axe-core 和 `@axe-core/playwright` 是 MPL-2.0。装依赖时不跑它们自带的脚本。
