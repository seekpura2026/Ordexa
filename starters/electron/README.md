# 桌面程序的骨架

一个窗口、一个本机数据库，苹果电脑和 Windows 都能打包。带着一个小例子“办公用品申领”，换成自己的。

## 签名：没有证书也能做完

- **做到了哪一步**：苹果的 `.dmg`（两种芯片各一个）和 Windows 的安装程序都打得出来，`pnpm dist`。都没有签名，也没有自动更新：出新版就把新安装包发给用户，装上去盖掉旧的，数据不动。
- **用户第一次打开看到什么**：苹果电脑说无法验证开发者，要去“系统设置 → 隐私与安全性”，往下滚，点“仍要打开”（[苹果的说明](https://support.apple.com/zh-cn/102445)）。Windows 弹出“不认识这个程序”的提醒，点“更多信息 → 仍要运行”；开着“智能应用控制”的电脑会直接不让开（[微软的说明](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation)）。每出一版都要再来一遍。
- **要负责人给什么**：苹果的 Developer ID 证书（`CSC_LINK`、`CSC_KEY_PASSWORD`）和公证用的密钥（`APPLE_API_KEY`、`APPLE_API_KEY_ID`、`APPLE_API_ISSUER`）；Windows 的签名服务（`AZURE_SIGN`，写 `azureSignOptions` 那段 JSON，再加上服务的登录变量）。都只设成环境变量，不进仓库，打包配置不用改；Windows 的签名要在 Windows 上打包才做得了。Windows 签了名，头几周照样可能提醒，要等下载的人多起来。

## 从哪里改起

| 要做什么 | 改哪里 |
|---|---|
| 程序叫什么 | `package.json` 的 `productName`（只用英文和数字，安装目录、数据目录跟着它）、`author`；`electron-builder.js` 的 `appId`；`src/main.js` 的 `ORIGIN`；`src/index.html`、`src/menu.js` 里的中文名。发出去以后不要再改 `productName`：数据目录会跟着变 |
| 颜色和间距 | `src/tokens.css`，从 `package/design/tokens.css` 抄，深色也写 |
| 加一个调用 | `src/calls.js` 加一行，名字就是 `package/design/api.json` 里的 `/ipc/<名字>`。页面用 `src/app.js` 里的 `call('<名字>', 参数)`。没登记的，类型检查和页面测试都会红 |
| 加一个文件给页面 | `src/main.js` 的 `FILES` 加一行，没写的页面拿不到 |
| 改表 | `src/store.js` 的 `STEPS` 往后加一步。旧版读不了的，写 `breaks: true` |
| 加一个命令 | `src/menu.js` 加一条，`src/app.js` 的 `COMMANDS` 加同名的一个。页面上做得到的，菜单里都要有 |

`pnpm start` 打开源码；`node scripts/open.mjs` 打一个包打开，用自己的一份演示数据（`scripts/demo-data.mjs`），关掉就删。

图标还没有：放一张 1024×1024 的 `build/icon.png`，打包时自己用上。

## 测试

- `pnpm exec playwright test` 测源码；`pnpm pack:dir && pnpm test:packed` 把同一套对着打好的包再跑一遍。正式包关了调试开关，够不着菜单和系统弹窗，那两条会跳过。
- 每条测试有自己的数据目录。`open()` 可以开几次，用的是同一个目录。
- 查哪几种尺寸写在 `package/surfaces.json` 这个面的 `sizes` 里：最小窗口放第一个、常用、常用放大到 200%，测源码、测打好的包、直接在命令行跑，看的都是它。没有这个文件时才用 `playwright.config.ts` 里的 `metadata.sizes`。
- `ORDEXA_HIDDEN=1` 让窗口不露面，免得抢人的屏幕。它不影响别的。
- 忙着的机器上打开一次约 10 秒，一条测试最多开三次，所以一条给 90 秒。

## 用了谁的东西

| 名字和版本 | 许可 | 进不进安装包 |
|---|---|---|
| Electron 45.8.2（自带 Chromium、Node.js、SQLite） | MIT；Chromium 里各家的许可在包里的 `LICENSES.chromium.html`，不要删 | 进 |
| electron-builder 26.18.0、oxlint 1.99.0、Vitest 5.1.2、@types/node 26.6.12 | MIT | 不进 |
| Playwright 1.66.1、TypeScript 7.1.2 | Apache-2.0 | 不进 |
| @axe-core/playwright 4.14.1 | MPL-2.0 | 不进 |

Electron 要常升：旧版自带的浏览器有公开的漏洞。
