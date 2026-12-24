# 起步模板

两套都真跑过：从空目录走完全部施工步骤，包括部署演练（见 `tests/walk/`）。

| 目录 | 什么时候用 |
|---|---|
| `node-next/` | 页面和接口都写在 Next.js 里 |
| `node-fastify-next/` | 接口用 Fastify，页面用 Next.js；一个进程、一个端口，Fastify 在前面 |

怎么用：

1. `commands.json`、`deploy.json` 在出包第 6 步抄进 `package/`，按项目改。
2. 在 `package/commands.json` 里写 `"starter": "node-next"`，`pack` 就把其余文件放进 `package/starter/`。S-0 搭骨架时抄到项目根目录（连同点开头的），运行 `pnpm install`。
3. 骨架里没有写健康检查和首页内容，它们是第一张卡，要先有失败的测试。`Dockerfile` 和冒烟脚本会访问 `/api/health`。
4. `deploy/mark.sh` 和 `deploy/read.sh` 要自己写：一个从正式接口写进一个对象，一个读出来打印。`read` 只打印各版本都有、不会自己变的字段。

要留住的几处，改了工具就读不对：

- `playwright.config.ts`：端口用 `E2E_PORT`；`reuseExistingServer: false`，端口上有旧网站时报错而不是拿来测；不开重试。
- `tests/support/axe.ts`：完整结果用 `testInfo.attach('axe', …)` 附上。它不关 CSP，登录后的页面直接用测试里的 `page`。另外附一份 `page`（网址和状态码），404 的页面不会被当成扫过；没附 `page` 工具不认。
- `scripts/test-db.mjs`：每次跑测试用 `ORDEXA_RUN` 起名建一个库，跑完删。设了 `DATABASE_URL` 就用那台数据库，不起 Docker。
- `compose.dev.yml`：端口由 Docker 挑；要限定范围就设 `DEV_DB_PORTS=4230-4239`。

版本：Node 22.18 以上、pnpm 12、Next.js 16、Vitest 5、Playwright 1.66、PostgreSQL 18。
