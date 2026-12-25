# 起步模板

网页的两套都真跑过：从空目录走完全部施工步骤，包括部署演练（见 `tests/walk/`）。小程序那套从空目录走过一张卡，也配着两套后端跑过主旅程（见 `tests/tools/test_weapp.py`），微信里没有看过。桌面那套装、测、打包都有测试（见 `tests/tools/test_electron.py`），部署演练单独跑过。这两套都还没有从头走到尾。

| 目录 | 什么时候用 |
|---|---|
| `node-next/` | 页面和接口都写在 Next.js 里 |
| `node-fastify-next/` | 接口用 Fastify，页面用 Next.js；一个进程、一个端口，Fastify 在前面 |
| `electron/` | 装在电脑上的程序，苹果电脑和 Windows，数据存在本机 |
| `weapp-native/` | 微信小程序，原生写法加 TDesign。单独用，或者放进上面两套的 `weapp/`，拿它们当后端 |

**桌面这一套不一样的地方。** 它带着一个能跑的小例子“办公用品申领”，第一块业务做好以后换掉；没有 Docker，没有端口，没有登录。窗口和主进程之间的调用登记在 `src/calls.js`，对应 `package/design/api.json` 里的 `/ipc/<名字>`，`x-roles` 写 `{"公开": "本机一个人用"}`。改表在 `src/store.js` 往后加一步。没有证书也能做完，签名、怎么改名、怎么加命令看它自己的 `README.md`。`install` 会另外下载 Electron，约 128 MB，下过的不再下。

怎么用：

1. `commands.json`、`deploy.json` 在出包第 6 步抄进 `package/`，按项目改。
2. `commands.json` 里已经写着 `starter`，`pack` 照它把其余文件放进 `package/starter/`。S-0 搭骨架时抄到项目根目录（连同点开头的），运行 `pnpm install`。
3. 骨架里没有写健康检查和首页内容，它们是第一张卡，要先有失败的测试。`Dockerfile` 和冒烟脚本会访问 `/api/health`。
4. `deploy/mark.sh` 和 `deploy/read.sh` 要自己写：一个从正式接口写进一个对象，一个读出来打印。`read` 只打印各版本都有、不会自己变的字段。
5. `open`（`node scripts/open.mjs`）给人打开系统自己用：建一个自己的库，放演示数据，正式构建、正式启动，打印网址和每个角色的账号；Ctrl-C 停，库一起删。还打印库的地址，只在本机用，想看存成什么样就连它。演示数据在 `scripts/demo/`，骨架里还没有：做登录的那张卡放每个角色一个账号（只看本部门的角色放两个人、两个部门），后面的块各加一个文件。

**小程序**（`weapp-native/`）有自己的 `README.md`：三层各说明什么、怎么接后端、上线清单、依赖和许可。先记住两句：浏览器里看过不等于微信里看过，截图不叫“小程序截图”；没有 AppID 和上传密钥时，预览、上传、真机都写“没做”。画布、自己的字、满屏头部、扫码付款怎么测、只有小程序时怎么演练部署，也都在那里。下面几节讲的是网页的两套。

## 加一块业务

几块业务都要登记的东西，一块一个文件，自动收齐。加一块“申领”（`requests`）只新建这些，现成的文件一个都不改：

| 登记什么 | `node-next` 新建 | `node-fastify-next` 新建 | 谁来收 |
|---|---|---|---|
| 菜单 | `lib/menu/requests.ts` | 一样 | `lib/menu.ts` |
| 文案（几处都要用的话） | `lib/texts/requests.ts` | 一样 | `lib/texts.ts` |
| 权限表 | `lib/permissions/requests.ts` | `server/permissions/requests.ts` | 同名的 `permissions.ts` |
| 后台任务 | `lib/jobs/requests.ts` | `server/jobs/requests.ts` | 同名的 `jobs.ts` |
| 接口 | `app/api/requests/route.ts`，Next.js 自己收 | `server/routes/requests.ts` | `server/routes.ts` |
| 页面 | `app/requests/page.tsx` | 一样 | Next.js 自己收 |
| 演示数据 | `scripts/demo/requests.mjs` | 一样 | `scripts/demo-data.mjs` |

除了接口、页面和演示数据，都是 `export default { 名字: … }`：

```ts
// lib/menu/requests.ts
import type { Menu } from '../menu'
export default { '/requests': { title: '我的申请', order: 10, roles: ['员工', '主管'] } } satisfies Menu

// lib/texts/requests.ts            页面里：text('requests.out_of_stock', { left: 3 })
import type { Texts } from '../texts'
export default { 'requests.out_of_stock': '只剩 {left} 包' } satisfies Texts

// lib/permissions/requests.ts      接口的第一句：const no = refuse('createRequest', user?.role)
import type { Permissions } from '../permissions'
export default { listRequests: ['员工', '主管'], createRequest: ['员工'] } satisfies Permissions

// lib/jobs/requests.ts             每 60 秒一次；开几个实例也只有一个在做
import type { Jobs } from '../jobs'
export default { 'requests.remind': { every: 60, run: remindManagers } } satisfies Jobs
```

`server/` 里的由 Node 直接跑，引别的文件要写全后缀（`'../permissions.ts'`），接口是 `export default async (app) => { app.get(…) }`。Fastify 的权限放在 `onRequest`，不放 `preHandler`：它在 `preHandler` 之前就查参数了。演示数据怎么写，看 `scripts/demo-data.mjs` 开头。

**为什么不许往总文件里加。** 几块业务同时做，各在各的分支上。都往一个菜单文件里加一行，每次合并都冲突，几路只能排队；一块一个文件，合起来什么都不用解。算规则的函数本来就一块一个文件，不用登记。

- 后台任务一个实例同时最多做 3 件，多的排队，不会把网站的数据库连接占光。`run` 里同时用的连接不超过 2 个，做很久的拆成一次一小批。`run` 要能重复做：锁断了的那一次，别的实例可能也在做同一件。
- 两块登记了同一个名字，构建或启动时就停，说清是哪两个文件。名字用块名开头就不会重。
- `lib/` 里的由 `import.meta.glob` 收（Turbopack 和 Vitest 都认，不要换成 webpack 构建），`server/` 和 `scripts/` 里的照目录读。页面里别引 `server/`。
- 菜单、文案会进浏览器，里面不写密钥，也不写不该让人看见的事。

## 测试助手

- `tests/support/login.ts`：每个角色怎么登录，只写在这一处，做登录的那张卡来写。没写之前，下面两个都会报错说到这个文件。
- `tests/support/api.ts`：`await api.as('主管').post('/api/requests/7/approve', { note: '急用' })`，不登录写 `as(null)`。`node-next` 直接调 `route.ts`，所以登录从传进来的 `request` 上读，不用 `cookies()`。
- `tests/support/roles.ts`：`await tryEveryRole(['listRequests', 'createRequest'])`，照 `package/design/api.json` 的 `x-roles` 拿每个角色和没登录的各调一次。没登录要 401，不该进要 403，该进的不能是这两个，也不能是 5xx。
- `tests/support/schema.ts`：`await expectMigrationsMatchContract()`，拿 `package/design/data.sql` 直接建的库和跑迁移出来的比。约束和索引比内容，不比名字；枚举和触发器也比。还没写迁移时，它因为断言失败。
- `tests/support/speed.ts`：量快慢，放 `tests/speed/`，这一层在 `commands.json` 里写着 `"when": "stage"`。

```ts
test('B-404 20 万张申请，10 位主管同时打开列表，95% 在 60 毫秒以内', async (context) => {
  const headers = await loginAs('主管') // 登录先做好，不算在里面
  await expectFast(context, {
    name: '申请列表', table: 'request', rows: 200_000, people: 10, within: 60,
    fill: (missing) => pool().query(`insert into request (staff_id, item, quantity, created_at)
      select 1, 'A4 纸', 1 + n % 9, now() - n * interval '1 minute' from generate_series(1, $1::int) n`, [missing]),
    act: async () => {
      const reply = await call('GET', '/api/requests', { headers })
      expect(reply.body.items).toHaveLength(20)
    },
  })
})
```

它先补够条数、热身，再量 100 次以上；一轮不过再量，最多三轮，取最好的一轮。说的话是“申请列表：200,000 条，10 人同时，95% 在 10 毫秒以内，要求 60”，数字也在 Vitest 报告的 `meta.speed` 里。量的是接口和数据库，不含网络和浏览器画页面。

这种测试看不到 `red`，用 `proof`：补丁把它弄慢，看它不过。上面这条去掉索引就从 10 毫秒变成 134 毫秒：

```diff
--- a/migrations/001-tables.sql
+++ b/migrations/001-tables.sql
@@ -14,4 +14,3 @@
   created_at timestamptz not null default now()
 );
-create index request_newest on request (created_at desc, id desc);
 create table supplier (
```

要求宽、条数少的，去掉索引也不一定慢得过线；那就换成一条一条查，或者先想想条数写得对不对。

## 要留住的几处

改了工具就读不对：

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
