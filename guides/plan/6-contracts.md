# 第 6 步：工程合同

读：`spec.md`、`model.md`、`design/pages/`、`explore/technical.md`（归为 `base` 的做法在这里落地）。写：`design/architecture.md`、`design/data.sql`、`design/api.json`、`design/external.md`、`commands.json`、`deploy.json`；有老数据要搬时再写 `design/migration.md`。

写到开发者不用再做选择。凡是有两种做法的地方，选一种，写上理由。

## 做

1. **技术栈。** 资料写了的照用。没写就在 `<skill>/starters/` 里选现成的一套：页面和接口一起部署选 `node-next`；接口要单独给别人用、或有长时间的后台任务，选 `node-fastify-next`。选了就把它的 `commands.json` 和 `deploy.json` 复制进 `package/`，写上 `"starter": "node-next"`（或 `"node-fastify-next"`），只改产品需要的地方；`pack` 会把整套带进包里。都不合适再自己定，不写 `starter`（有页面时，`pack` 照样带上页面检查的两个助手），测试工具要能出 Playwright、Vitest 或 JUnit 报告。版本写到具体的主次版本号，记进 `decisions.json`。
2. **`architecture.md`**，按模板写：目录和每个目录管什么；一次请求从进来到存盘的路；页面怎么调接口（类型从 `api.json` 生成，不手抄第二份）；登录和权限在哪一层查；事务从哪到哪、锁什么；重复请求怎么认；后台任务怎么领、怎么重试、几次后停；配置项和密钥清单（名字、用途、缺了会怎样，不写值）；日志记什么、不记什么；备份和恢复；性能目标怎么达到。
   - **几块业务都要登记的东西，一块一个文件，自动收集**：路由、菜单、演示数据、规则、文案、权限表、后台任务。在“目录”里写清放哪、叫什么、谁来收，例如 `src/menu/<块>.ts` 由 `src/menu/index.ts` 按文件名收齐。写成一个大文件，每张卡都要改它，几路就只能排队。
   - **共用的东西**写进“共用的”，一样一行：在哪个文件、干什么、最容易弄错什么。每一路开工先读它，免得各写一份。
   - 模型“不能破的规则”每条写明由谁守住：数据库约束、事务，还是代码。能用数据库约束的就用约束。
   - 每个“两个人同时做”写明具体手段，例如 `UPDATE … WHERE on_hand - reserved >= $1`，看影响行数。
3. **`data.sql`**：能在空库里直接执行。字段类型、非空、默认值、唯一、外键、检查约束、索引都写上。在真数据库里跑一次；没有数据库就起一个临时容器，都不行就在 `DECISIONS.md` 的“做法说明”写“data.sql 没有执行过”。表由 `T-01` 照它一次建全，后面的块不用等谁先建表，所以这时就要写全。没有接口碰的表，上一行写 `-- internal: 谁在用`；谁都往里加、互不影响的表（操作记录、通知），上一行写 `-- append: 谁在写`。
4. **`api.json`**（OpenAPI 3.1）：
   - 每个操作写 `operationId`、`x-requirements`、`x-tables`、`x-roles`、`x-caller`，以及**所有**会返回的状态码。`x-caller` 只有三种：`page` 页面，`worker` 后台任务，`external` 别的系统、部署脚本和健康检查。
   - `x-roles` 写谁能调、看得到哪几条，照模型的权限表：`{"员工":"自己的","主管":"本部门的"}`。不登录也能调的写 `{"公开":"登录之前要用"}`。页面 `roles` 里的人，他用到的接口都要允许他。测试会照它拿每个角色和没登录的真的调一遍（`tryEveryRole`），发空内容、不存在的编号：没登录要 401，不该进的要 403，该进的得到 400、404 也算进得去。所以**身份和角色先查，参数和记录后查**，写进 `architecture.md` 的“一次请求怎么走”；次序反了，不该进的会先拿到 400、404，就红。
   - 报错统一一种结构，例如 `{code, message, details}`；每个状态码的 `description` 里列出它的 `code`；对应的原话在页面文件里。
   - 每个写操作都有被拒的情况；每个读操作至少有没登录的情况。公开的健康检查用“数据库连不上，返回 503”。
   - 不登录也能调的接口逐个列在 `architecture.md`，写明理由，一般只有登录和健康检查；其余一律 401，退出也算在内。
   - 会重复提交的操作写明怎么认出重复。
   - 要有 `getHealth`：`GET /api/health`，查一次数据库，给部署和冒烟用。
5. **核对页面**：每页的 `operations` 都在 `api.json` 里；每个 `操作名.路径` 都能在返回（表单是请求）里找到；`examples/` 的字段都是表里有的；`x-caller: "page"` 的操作都有页面在用。
6. **`external.md`**：每个外部服务写用途、官方文档地址和版本、调哪个接口、超时多少秒、重试几次、结果不知道时查什么、费用上限、密钥放哪个环境变量、没配密钥时怎么拒绝。运行的系统里不许有“没配就假装成功”。测试用本机的假服务，验到哪一层写哪一层。没有外部服务就写一句“没有”。
   - 不确定的接口去查官方文档，不靠记忆。
7. **`commands.json`**：用现成的一套就从那里来，否则照模板。测试至少有不开浏览器的一层；有页面就必须有 `e2e`，axe 和页面规则在页面测试里顺着查，不另设一层。小程序、手机应用等别的端，用它自己的测试工具，`kind` 写 `junit` 并给报告路径，例如 `{"run": "pytest --junitxml=reports/api.xml", "kind": "junit", "report": "reports/api.xml", "files": ["tests/api/test_*.py"]}`。Python 等别的语言同理。`services` 要能重复运行。
   - 资料写了快慢的，另设一层，写 `"when": "stage"`：平时只有它自己那张卡跑，阶段收口和最后全量时单独跑，不和别的测试抢机器。
   - 有页面就写 `open`：一条命令建自己的库、灌演示数据、起网站，打印网址和每个角色的账号。评审、终审和负责人靠它亲手用；现成的一套里已经有。
   - `e2e` 不管后端用什么语言，都用 Node 的 `@playwright/test`（`kind: "playwright"`）。axe 的原始结果只能从它的报告里取。
   - `run` 里不写测试目录，工具会把要跑的文件接在后面。`start` 的端口从环境变量来，测试时等于 `E2E_PORT`；起网站的脚本自己传端口也行。
8. **要从老系统搬数据的**，照 `<skill>/templates/each/migration.md` 写 `design/migration.md`：老字段逐个对应、怎么转、转不了的怎么办、搬完怎么对数。
9. **`deploy.json`**：第一次演练在样板块做完时，不在最后。十四步，每步一条命令，例子见下。镜像用提交号当标签，这样才能升级和退回。

## 好的样子

```sql
CREATE TABLE stock (
  item_id  bigint PRIMARY KEY REFERENCES item(id),
  on_hand  integer NOT NULL DEFAULT 0 CHECK (on_hand >= 0),
  reserved integer NOT NULL DEFAULT 0 CHECK (reserved >= 0),
  CHECK (reserved <= on_hand)
);
-- append: 发货、盘点、入库各记一笔
CREATE TABLE stock_move ( … );
```

```json
"/api/requests/{id}/approve": {"post": {
  "operationId": "approveRequest", "x-requirements": ["R-004","R-005"],
  "x-tables": {"read": ["request","request_line"], "write": ["request","stock","stock_move"]},
  "x-roles": {"主管": "本部门的，自己提的除外"}, "x-caller": "page",
  "responses": {"200": {…}, "401": {…}, "403": {"description": "NOT_YOUR_DEPARTMENT"},
                "404": {…}, "409": {"description": "OUT_OF_STOCK 或 ALREADY_HANDLED"}}}}
```

`deploy.json` 自己写时的写法（一个 compose 项目；用现成的一套就从它的改，要补的是 `mark` 和 `read` 两个脚本）。`mark` 把对象编号存进 `{dir}`，`read` 从那里取；`read` 只打印业务内容，不打印时间，前后才能一字不差：

```json
{"steps": {
  "build":   "docker build -t supplies:{here} .",
  "up":      "TAG={here} PORT={port} docker compose -p {name} -f compose.prod.yml up -d --wait",
  "migrate": "TAG={here} docker compose -p {name} -f compose.prod.yml run --rm app node dist/migrate.js",
  "smoke":   "node scripts/smoke.mjs http://127.0.0.1:{port}",
  "mark":    "node scripts/mark.mjs http://127.0.0.1:{port} {dir}/mark.json",
  "read":    "node scripts/read.mjs http://127.0.0.1:{port} {dir}/mark.json",
  "upgrade": "TAG={here} PORT={port} docker compose -p {name} -f compose.prod.yml up -d --wait",
  "rollback":"TAG={prev} PORT={port} docker compose -p {name} -f compose.prod.yml up -d --wait",
  "…": "其余几步：restart backup wipe restore stop down"},
 "not_needed": {}}
```

工具在命令里替换五个词：`{name}` 这次演练独有的容器前缀；`{port}` 空闲端口；`{dir}` 放备份的临时目录；`{here}` 当前提交号；`{prev}` 上一个 START 收口时的提交号。演练的次序，和每步期望看到什么：

1. `build` `up` `migrate` `smoke`：从空数据卷起，冒烟过
2. `mark` `read`：写一条，读出来
3. `restart` `read`：一样
4. `backup` `wipe` `restore` `read`：一样
5. 从头起 `{prev}` 那一版，`mark`，`upgrade` `smoke` `read`，`rollback` `smoke` `read`：都一样。没有上一版时如实写没有
6. `stop` `smoke`：这次必须失败；`down` 清掉

写的时候注意：

- `up` 时库还是空的，所以应用要能在没有表时启动，健康检查等 `migrate` 之后再过；或让 `up` 只等数据库。
- 退回旧版后数据还要读得出来，所以迁移只加不删：删字段放到下一版。
- `wipe` 真的清空数据，不然 `restore` 什么也没证明。

## AI 常犯的错

- **接口只写 200。** 逐条状态表的“不满足时”对过去，每个都要有状态码。
- **先查后改。** “查库存够不够，再扣”中间会被人插进来。写成一条带条件的更新，或在事务里锁行。
- **有表没人用，有接口没人调。** 工具会查；补上使用者或删掉，不要加 `internal` 混过去。
- **密钥写进示例。** 只写变量名。

## 做完时

- 随便挑一条旅程，能顺着说出每一步的页面、接口、表、约束、失败时的状态码。
- `check 6` 过。
