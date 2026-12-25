# 施工 0：搭环境

目标：装得上、测得出、打得开。先证明测试工具会报失败，再写第一条测试。

## 搭骨架

在项目根目录做，跟第一张卡 `T-01` 一起。

**有 `package/starter/` 时**：把里面的全部内容（连同点开头的文件）复制到项目根目录，安装，在它上面做。测试配置、每次运行自己的库、页面检查的两个助手、Dockerfile 它都有，不要重写，也不要改掉。`package/commands.json` 和 `deploy.json` 以包里的为准。还缺的是健康检查、第一个页面、建表的迁移、`deploy/mark.sh` 和 `deploy/read.sh`：前三样等测试先红，后两样在做部署的那张卡写。然后做下面第 1、2、5 点。

**没有时**，照下面从头搭。

1. 不是 git 仓库就 `git init`，把包先提交一次。`.gitignore` 里要有 `node_modules`、构建产物、测试报告、`.env`。不要忽略 `construction/`。
2. 已有代码的项目：先按它原来的方法装好、跑一遍原有测试，记下现状。骨架只补缺的测试层，不重排目录。原有测试本来就红的，写进 `README.md` 的“已知问题”。
3. 照 `package/design/architecture.md` 建目录，照 `package/commands.json` 让每条命令都能运行。版本锁死，提交锁文件。
4. **这时只放空壳。** 界线：删掉它，测试跑不起来，就是骨架；删掉它，测试断言不过，就等测试先红再写。
   - 骨架：依赖和锁文件、配置、空路由、建库删库、测试助手、照抄的 `tokens.css`、一个空的迁移。
   - 不是骨架：健康检查、第一个页面、建表的迁移。日志、请求编号这类没有行为证明的，等第一条用到它的行为；一条都没有，写进交回的话。
   - 检查代码的工具要排除 `package/`。
5. 逐条试 `commands.json`：`install`、`services`（连跑两次都要成功）、`check`、`build`、`start`、`open`。命令本身写错了，走“改包”（`6-change.md`）。干净克隆里没有 `.env`，所以测试和构建要用的开发值写在提交进仓库的配置里，并写明只给开发用；真密钥只从环境变量来，正式环境缺了就启动失败。

测试配置必须做到这几件：

- **每次运行用自己的库。** 工具每次给一个新的 `ORDEXA_RUN`。测试启动时用这个名字建库（每层一个，例如 `<ORDEXA_RUN>_api`、`<ORDEXA_RUN>_e2e`），跑迁移，结束时删掉；网站和测试连同一个库。每条测试自己造数据，名字带随机后缀，不依赖别的测试先跑。
- **端口用 `E2E_PORT`**，不写死。网站跑正式构建，不跑开发模式。
- **分几路同时跑。** 现成那两套已经是这样：每个测试进程有自己的网站、端口、库和 `ORDEXA_RUN`。项目要加假时钟、假邮箱这类整个网站共用的东西，按 `ORDEXA_RUN` 起名就自然分开；不要因为它们把 `workers` 改成 1，全量会慢三四倍。同一个文件里的测试也会分到不同进程，谁先谁后不一定：每条测试自己准备要用的数据，不指望前一条留下的。自己搭的，工具在 `E2E_PORTS` 里给了几个空端口（逗号隔开，第一个就是 `E2E_PORT`），照同样的办法用；先只用一个也行。几个网站共用一份构建的，框架写到磁盘上的缓存也要关掉或分开。
- 不设重试，不写报告格式，这两样由工具加。测试进程结束时退出码要对，端口要放掉。
- 时间可以由测试指定（例如环境变量里给“现在”），不要在测试里真的等。
- 生产和测试用同一套迁移。正式环境由前面的代理发静态文件的，测试时也要有人发，不然 axe 查的是没有样式的页面。

Playwright 会先起网站，再跑 `globalSetup`。库要在网站之前建好，所以把建库放进起网站的脚本：建库 → 迁移 → 构建 → 用 `start` 启动。删库放在 `globalTeardown`；那时网站还连着，要用 `DROP DATABASE … WITH (FORCE)`：

```ts
webServer: {
  command: 'node scripts/e2e-server.mjs',
  url: `http://127.0.0.1:${process.env.E2E_PORT}/`,
  reuseExistingServer: false,        // 端口上有旧网站时报错，不拿来测
  gracefulShutdown: { signal: 'SIGTERM', timeout: 5_000 },
}
```

页面检查有两个助手。`tests/support/axe.ts` 扫 axe，由 `checkState` 调用，测试里不单独用。工具逐个状态核对它的两份附件：官方 axe 的原始结果，和这一页自己的网址、状态码（不然 404 的页面也会“没有违规”）；两份里都要有状态名：

```ts
import AxeBuilder from '@axe-core/playwright'
import { expect, type Page, type TestInfo } from '@playwright/test'

export async function expectNoA11yViolations(page: Page, testInfo: TestInfo, state: string) {
  const status = await page.evaluate(() => (performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming | undefined)?.responseStatus ?? 0)
  await testInfo.attach('page', { body: JSON.stringify({ state, url: page.url(), status }), contentType: 'application/json' })
  expect(status, `${page.url()} 没有正常打开，扫它没有意义`).toBeLessThan(400)

  const result = await new AxeBuilder({ page }).analyze()
  await testInfo.attach('axe', { body: JSON.stringify({ state, ...result }), contentType: 'application/json' })
  expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).join(', ')}`)).toEqual([])
}
```

`tests/support/page.ts` 导出 `test`、`expect` 和 `checkState(page, testInfo, 状态名, { role, fails })`，页面测试只用它。它从打开页面起记着控制台报错和失败的请求；调用时先扫 axe，再在 390、768、1280 三种宽度各跑一遍 `package/tool/page_rules.js`，各附一张截图 `shot-390` 这样的 JPEG；然后附上 `rules`：`{state, role, url, page, widths: {"390": {stop, note}, …}, stop, note}`；最后断言要改的是 0 条。

两个助手都不关规则，不排除元素，不只挑几组标签，不吞掉断言。报出来就改页面。函数名不要改，从测试目录里的文件导出，`exam` 靠名字找到它们。

做完提交一次，工作区要干净：`git add -A && git commit -m "T-01 setup"`。

## 考测试工具

考之前工作区要干净。

```bash
python3 package/tool/ordexa.py exam
```

它往每一层放四个小测试：会过的、会失败的、跳过的、重试才过的，看读出来对不对。读不对就不能开工。有页面的，还拿你的 axe 助手扫两页：没毛病的一页要过；有个没名字按钮的一页，测试要失败，附上的原始结果里也要有 `button-name`。`checkState` 也考两页：没毛病的要过，附得出三张截图；露出 `undefined` 的要失败，三种宽度都报得出。常见原因：

| 看到 | 多半是 |
|---|---|
| 一条测试都没找到 | `commands.json` 的 `files` 和测试配置里的目录不一致 |
| 失败的那条读成通过 | 命令后面接了 `|| true`，或脚本吃掉了退出码 |
| 浏览器层全部出错 | 浏览器没装，或网站没起来；先手动运行 `build`、`start` 看报错 |
| axe 助手或 `checkState` 没过 | 照它说的改助手：少查了规则、违规没断言，或结果没原样附上。有现成的一套就重新抄一份 |
| 重试的读不出来 | 配置里写了自己的 `retries` 或报告格式，去掉，由工具加 |

不要为了过考试去改工具。单条命令最多跑 1800 秒，不够就设环境变量 `ORDEXA_TIMEOUT`（秒）。

负责人限定了端口或容器名时，设 `ORDEXA_PORTS=4300-4319`、`ORDEXA_COMPOSE_NAME=<前缀>`，工具就只用这些；现成那套的开发数据库另设 `DEV_DB_PORTS`。每个新会话都要重新 `export`，所以派活时填进话术的“环境变量”。

## 第一张卡

`exam` 过了，照 `1-task.md` 做 `T-01`：健康检查的测试和第一个页面的浏览器测试（走到默认状态，顺手扫 axe）一起写。看到它们失败，再写代码。

做完应当是：空目录里装得上，`/api/health` 真的查了数据库（把库停掉会变成 503），第一个页面在浏览器里看得到而且有样式，这张卡涉及的每一层都跑过真测试。
