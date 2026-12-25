# 微信小程序

原生小程序（wxml、wxss、TypeScript）加 TDesign 组件。页面在普通浏览器里就能跑、能测，不用装开发者工具，不用账号。

## 三层，各说各的

| 层 | 命令 | 说明什么 | 不说明什么 |
|---|---|---|---|
| 1 浏览器替身 | `pnpm exec playwright test` | 真代码跑起来：绑定、跳转、请求、每个状态、对比度、字号、点不点得到 | 微信里的真样子、授权、键盘、iOS 和安卓的差别 |
| 2 微信官方编译 | `node scripts/compile.cjs`，不联网、不登录 | 微信的编译器收这份代码；体积没超 | 跑起来对不对 |
| 3 开发者工具和真机 | `node scripts/upload.mjs preview` 出二维码，人看完填 `device-check.json`，`node scripts/device.mjs` 核对 | 微信里真的走得通 | |

第 3 层要负责人的 AppID 和上传密钥。没有就报“没做”、退出 1，交付时照写“没做”。三层不合成一句“通过”。截图右上角印着“浏览器替身”，不叫它小程序截图。

`preview/` 里的 `view`、`button`、`wx.request` 都是我们写的替身（连编译和服务器约 900 行）。用到没写过的内置组件、属性、事件、`wx` 接口，编译或运行时停下来报名字：补一个替身，或者把这个状态放到第 3 层去看，**不要写一个空的骗过去**。升级 glass-easel 三个包时，把页面测试全跑一遍。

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

## 测试

- `tests/unit/` 用 Vitest 测纯函数；`tests/e2e/` 用 Playwright，`test`、`expect`、`checkState` 从 `tests/support/page.ts` 来，每个状态查 375、320、430 三种宽度。要换就设 `ORDEXA_SIZES=375,320`。
- 一个测试进程一个端口、一份数据（`E2E_PORTS`）。`/api` 转给谁，看 `preview/backend.mjs` 开头：上一层是后端项目就自动构建、启动它，连真的库。
- 后端是别人的、测试时调不到，才写 `tests/fake-api.mjs`。用了它，交付时写明“没有连真后端”。

## 放进别的项目

后端用 `node-next` 或 `node-fastify-next` 时，整个目录放到它的 `weapp/`。外面改四处：

1. `tsconfig.json` 的 `exclude` 加 `"weapp"`；`.dockerignore` 加一行 `weapp`。
2. `package/commands.json` 接上这些，原来的层都留着：

```json
{
  "install": "pnpm install --frozen-lockfile && pnpm --dir weapp install --frozen-lockfile",
  "check": "pnpm typecheck && pnpm lint && pnpm --dir weapp check",
  "build": "pnpm build && node weapp/scripts/compile.cjs",
  "code": ["weapp/miniprogram/**"],
  "test": {
    "weapp-unit": {"run": "weapp/node_modules/.bin/vitest run --root weapp", "kind": "vitest", "files": ["weapp/tests/unit/**/*.test.ts"]},
    "weapp": {"run": "weapp/node_modules/.bin/playwright test -c weapp", "kind": "playwright", "files": ["weapp/tests/e2e/**/*.spec.ts"], "widths": [375, 320, 430]}
  }
}
```

3. `package/deploy.json` 照后端的写，只在 `build` 后面接上 ` && pnpm --dir weapp install --frozen-lockfile && node weapp/scripts/compile.cjs`。
4. 打开看：`node weapp/scripts/open.mjs`，后端带演示数据和账号一起开。

只有小程序、没有后端的，`deploy.json` 就用这里这份：`build` 是官方编译，其余 13 步没有服务器可以演练，理由写在 `not_needed`。

## 上线清单

1. `node scripts/compile.cjs` 过。单个包 2 MB、合计 30 MB（服务商代开发 20 MB，设 `WEAPP_TOTAL_MB=20`）。
2. 后端照它自己的 `deploy.json` 演练过。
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
| 上传要代码上传密钥；IP 白名单可以不开，官方建议开 | https://developers.weixin.qq.com/miniprogram/dev/devtools/ci.html |

## 依赖和许可

版本都写死。只有 `tdesign-miniprogram`（MIT）会进小程序的包。其余只在开发时用：glass-easel 五个包、miniprogram-ci、miniprogram-api-typings、webpack、css-loader、Vitest、oxlint、`@types/node` 是 MIT；Playwright、TypeScript 是 Apache-2.0；axe-core 和 `@axe-core/playwright` 是 MPL-2.0。装依赖时不跑它们自带的脚本。
