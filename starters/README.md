# 起步模板

两套都真跑过：从空目录走完全部施工步骤，包括部署演练（见 `tests/walk/`）。

| 目录 | 什么时候用 |
|---|---|
| `node-next/` | 页面和接口都写在 Next.js 里 |
| `node-fastify-next/` | 接口用 Fastify，页面用 Next.js；一个进程、一个端口，Fastify 在前面 |

怎么用：

1. `commands.json`、`deploy.json` 在出包第 6 步抄进 `package/`，按项目改。
2. `commands.json` 里已经写着 `starter`，`pack` 照它把其余文件放进 `package/starter/`。S-0 搭骨架时抄到项目根目录（连同点开头的），运行 `pnpm install`。
3. 骨架里没有写健康检查和首页内容，它们是第一张卡，要先有失败的测试。`Dockerfile` 和冒烟脚本会访问 `/api/health`。
4. `deploy/mark.sh` 和 `deploy/read.sh` 要自己写：一个从正式接口写进一个对象，一个读出来打印。`read` 只打印各版本都有、不会自己变的字段。
5. `open`（`node scripts/open.mjs`）给人打开系统自己用：建一个自己的库，放演示数据，正式构建、正式启动，打印网址和每个角色的账号；Ctrl-C 停，库一起删。骨架里 `scripts/demo-data.mjs` 是空的：做登录的那张卡放进每个角色一个账号，后面的卡接着加对象和状态。

要留住的几处，改了工具就读不对：

- 测试几路同时跑，靠的是一个测试进程有一套自己的东西：
  - 浏览器测试：`E2E_PORTS` 有几个端口就几路。`scripts/e2e-server.mjs` 构建一次，每个端口开一个网站，各有各的库；测试进程里的 `E2E_PORT`、`ORDEXA_RUN`（`<这次运行>_w0`、`_w1`……）说的就是它自己那个网站，网站里看到的 `ORDEXA_RUN` 也一样。只给 `E2E_PORT` 就是一路。
  - 接口测试：`tests/support/api-database.ts` 建好一个样板库，`worker-database.ts` 让每个测试进程照它复制一份，换掉 `DATABASE_URL` 和 `ORDEXA_RUN`。几路看 `ORDEXA_WORKERS`，没设就 4。
  - 项目要加整个网站共用的东西（假时钟、假邮箱、上传目录、临时文件），就按 `ORDEXA_RUN` 起名分开放。几个网站共用一份 `.next`：用到 Next 自己的缓存（`unstable_cache`、`fetch` 的缓存、定时重新生成的页面）时，靠 `next.config.ts` 里的 `experimental: { isrFlushToDisk: false }` 分开，已经写好，不要去掉，不然会从磁盘读到别的网站的内容。不要因为“网站只有一个时钟”把 `workers`、`maxWorkers` 改成 1，也不要关掉 `fullyParallel`。
  - 同一个测试进程里前后几条测试共用一个库，谁先谁后不一定：每条测试自己准备要用的数据，不要指望前一条留下的。
- `playwright.config.ts`：端口用 `E2E_PORTS`、`E2E_PORT`；`reuseExistingServer: false`，端口上有旧网站时报错而不是拿来测；不开重试。
- `tests/support/page.ts`：页面测试的 `test`、`expect` 从它这里来。走到一个状态、断言看到了它，就在原地调用 `checkState(page, testInfo, '库存不足', { role: '员工', fails: ['409 /api/requests'] })`，状态名和 `acceptance.json` 的 `states` 一字不差，`fails` 写这个状态本来就该失败的请求。它扫 axe，在 390、768、1280 三种宽度各照 `package/tool/page_rules.js` 查一遍、截一张图，附上 `axe`、`page`、`rules` 和三张 `shot-*`；少一份、名字对不上、有要改的，工具都不认。截图由工具挪到 `construction/shots/`，不进 git。它不关 CSP，登录后的页面直接用测试里的 `page`。
- `tests/support/axe.ts`：`checkState` 用的那一份 axe 助手，测试里不用单独调用。
- `scripts/site.mjs`：浏览器测试的网站和 `open` 共用这一份，构建、启动、停止、删库都在里面。任何一个网站自己停了，就全部停，这次测试不算过。
- `scripts/test-db.mjs`：每次跑测试用 `ORDEXA_RUN` 起名建库，跑完删，中途被停掉也删。设了 `DATABASE_URL` 就用那台数据库，不起 Docker。
- `compose.dev.yml`：端口由 Docker 挑；要限定范围就设 `DEV_DB_PORTS=4230-4239`。

版本：Node 22.18 以上、pnpm 12、Next.js 16、Vitest 5、Playwright 1.66、PostgreSQL 18。
