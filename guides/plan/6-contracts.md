# 第 6 步：工程合同

读：`surfaces.json`、`spec.md`、`model.md`、`design/pages/`、`explore/technical.md`（归为 `base` 的做法在这里落地）。写：`design/architecture.md`、`design/external.md`、`commands.json`、`deploy.json`，补齐 `surfaces.json`；有库写 `design/data.sql`，有接口写 `design/api.json`，没有就删掉那份模板；有老数据要搬再写 `design/migration.md`。

两种做法都行的，选一种，写理由。

## 做

1. **技术栈。** 给人看的面，框架和组件库第 5 步已经定了，照它写。其余（服务端、库、测试工具）资料写了的照用，已有代码的沿用；没写的，看 `<skill>/starters/` 有没有对得上的：

   | 现成的 | 什么时候用 |
   |---|---|
   | `node-next` | 有登录、有库的网站，页面和接口一起部署 |
   | `node-fastify-next` | 同上，接口还要单独给别人用，或有长时间的后台任务 |
   | `weapp-native` | 微信小程序 |
   | `electron` | 装在电脑上的程序，数据存本机 |

   选了就把它的 `commands.json` 和 `deploy.json` 复制进 `package/`，写上 `"starter": "node-next"`，只改产品需要的地方；`pack` 会把整套带进包里。后台加小程序用两套，写成表 `{".": "node-fastify-next", "weapp": "weapp-native"}`，命令和 `deploy.json` 怎么合看 `<skill>/starters/weapp-native/README.md` 的“放进别的项目”；上传、提审、退回版本写进 `not_run`。
   **没有库、没有登录的站，命令行，库，别的语言，都不套它们**：不写 `starter`，照下面的例子自己定。测试工具要能出 Playwright、Vitest 或 JUnit 报告。版本写到具体的号，记进 `decisions.json`。
2. **`architecture.md`**，按模板写，没有的那节写一句“没有”。页面用的类型从 `api.json` 生成，不手抄第二份；密钥只写名字、用途、缺了会怎样，不写值。
   - **几块业务都要登记的东西，一块一个文件，自动收集**：路由、菜单、演示数据、规则、文案、权限表、后台任务。在“目录”里写清放哪、谁来收，例如 `lib/menu/requests.ts` 由 `lib/menu.ts` 按文件名收齐；用起步模板的照它的 `README.md`“加一块业务”那张表抄。
   - **该不该只写一份**，问一句：明天改这一处，另一处不改，算不算错？算错就是同一条规则（“可用 = 在库 − 占用”，申请、批准、月报都算它），第二处就只留一份。不算错只是长得像，第三处还一样再合。
   - **做成什么**，从小到大挑，第一个够用的就停：约束、对照表、函数、组件、类。类只用在三种情况：区分错误的种类；一直拿着状态或连接；现在就有两种做法。不许 `BaseService`、`RequestManager` 这种什么都装的。
   - **两块以上要用的**写进“共用的”，一样一行：签名、文件、哪张卡做（第 7 步回来填）、哪几块用、最容易弄错什么。都由样板块做完，别的路才开。只有一块用的留在自己目录，不进表。
   - 模型“不能破的规则”每条写明由谁守住：数据库约束、事务，还是代码。
   - 每个“两个人同时做”写明具体手段，例如 `UPDATE … WHERE on_hand - reserved >= $1`，看影响行数；不先查后改。
3. **`data.sql`**（有库才写）：类型、非空、默认值、唯一、外键、检查约束、索引都写上。在真数据库里跑一次；跑不了就写进“做法说明”。表由 `T-01` 照它一次建全，所以这时就要写全。没有接口碰的表，上一行写 `-- internal: 谁在用`；谁都往里加、互不影响的表，上一行写 `-- append: 谁在写`。
4. **`api.json`**（OpenAPI 3.1，有接口才写；装在电脑上的，页面调本机代码也写在这里，路径是 `/ipc/<名字>`，用 `post`；它没有状态码，约定成功写 200、每种拒绝和失败写 409，真返回的是 `description` 里的 `code`）：
   - 每个操作写 `operationId`、`x-requirements`、`x-tables`、`x-roles`、`x-caller`，以及**所有**会返回的状态码（逐条对状态表的“不满足时”；意外的 500 不写）。`x-caller` 三种：`page` 页面，`worker` 后台任务，`external` 别的系统、部署脚本和健康检查。
   - `x-roles` 写谁能调、看得到哪几条，照模型的权限表：`{"员工":"自己的","主管":"本部门的"}`。不登录也能调的写 `{"公开":"登录之前要用"}`，后半句照实写：没有登录、给部署用。页面 `roles` 里的人，他用到的接口都要允许他。测试会拿每个角色和没登录的调一遍（`tryEveryRole`），发的是空内容、不存在的编号，没登录要 401，不该进的要 403。所以**身份和角色先查，参数和记录后查**，写进 `architecture.md` 的“一次请求怎么走”。
   - 报错统一一种结构，例如 `{code, message, details}`；每个状态码的 `description` 里列出它的 `code`。
   - 每个写操作都有被拒的情况；有登录的，每个读操作至少有没登录的情况。
   - 有登录的，不登录也能调的逐个列在 `architecture.md`，一般只有登录和健康检查；其余一律 401，退出也算在内。
   - 会重复提交的操作写明怎么认出重复。
   - 有服务的要有 `getHealth`：`GET /api/health`，给部署和冒烟用；有库的查一次库，连不上返回 503。没有服务的不写它，成品要能报自己的版本。
5. **核对页面**（有接口的）：每页的 `operations` 都在 `api.json` 里；每个 `操作名.路径` 都能在返回（表单是请求）里找到；`examples/` 的字段都是表里有的；`x-caller: "page"` 的操作都有页面在用。
6. **`external.md`**：每个外部服务写用途、官方文档地址和版本、调哪个接口、超时几秒、重试几次、结果不知道时查什么、费用上限、密钥放哪个变量、没配时怎么拒绝。运行的系统里不许有“没配就假装成功”。测试用本机的假服务，没有就写“没有”。
7. **`commands.json`**：用现成的一套就从那里来，否则照模板。每个面要有一层拿做好的成品从头走到尾（`surfaces.json` 的 `walk`），成品由这一层自己先打，工具只在收口时跑 `build`；有规则要算的，再有一层直接测规则，不经过成品。浏览器跑得了的用 Node 的 `@playwright/test`（`kind: "playwright"`），axe 和页面规则在里面顺着查，不另设一层。别的测试工具 `kind` 写 `junit`，给报告路径。用不到的不写；`services` 要能重复运行。
   - `junit` 的层，不是 Python 的要多写一项 `exam`：一个文件，里面四个小测试，会过、会失败、跳过、崩掉，由 `T-01` 写，工具拿它考这一层。它不能落在哪一层的 `files` 里。
   - 一层在子目录里跑的，写 `"in": "weapp"`，`files` 仍从仓库根写起。
   - 资料写了快慢的，另设一层，写 `"when": "stage"`：平时只有它那张卡跑，收口和最后全量时单独跑。
   - 都写 `open`，评审、终审和负责人靠它亲手用。有页面的：建自己的库、灌演示数据、起网站，打印网址和每个角色的账号，内容就是产品的只放真内容；小程序开浏览器替身，写明怎么换一个人；桌面程序开带演示数据的窗口；接口：起好的服务加一把试用的 key；命令行、库：装到一个干净目录，放好样例输入，打印一句能照抄的命令就退出。
   - `run` 里不写测试目录，工具会把要跑的文件接在后面。`start` 的端口从环境变量来，测试时等于 `E2E_PORT`。
8. **要从老系统搬数据的**，照 `<skill>/templates/each/migration.md` 写 `design/migration.md`：老字段逐个对应、怎么转、转不了的怎么办、搬完怎么对数。
9. **`deploy.json`**：十四步，每步一条命令，例子见下。每一版带着提交号。没有的写进 `not_needed`，带上理由，照事实定：
   - `build` `up` `smoke` `stop` `down` `upgrade` `rollback` 哪种项目都要：打得出、装得上、用得了、停得掉、卸得掉、升得了、退得回。
   - 只要有一个面存东西，`mark` `read` `restart` `backup` `wipe` `restore` 都要。`migrate` 可以写“程序启动时自己做”。
10. **补齐 `surfaces.json`**，照 `<skill>/templates/surfaces.json`：
   - `first` 平时先在哪一层看到红；`walk` 用成品从 `enter` 进去走到尾的那一层，不许直接调内部函数。真环境这里没有的（微信里、手边没有的系统），`enter` 仍照真用户写；`walk` 用最接近的跑：小程序在浏览器替身里，桌面程序用本机系统打的包，差的那一遍写进 `not_run`。用户的系统和这里不同的，他要装的那种包，最后一个 START 写一条行为：打得出，版本对；打不出的写进 `not_run`。两个面共用一层，`sizes` 要一样，不一样就分两层。
   - `a11y`：浏览器跑得了的（替身也算）写 `axe`；跑不了的写一条真行为的编号，第 7 步写它。命令行查：不靠颜色也看得懂；关掉输入也跑得完；有颜色的 `NO_COLOR` 管用，有转圈的能换成一行静字，有提问的都有对应的参数。没人看也没人敲的写“没人看”。
   - `keeps` 存什么、存在哪；什么都不存的，以“不存”开头。`ship` 怎么装上、升级、退回。
   - **`not_run`：该做、这里没条件做的**（真机、签名、提审、真发布、真模型），一样一句，`needs` 指到要负责人给的 `N-01`：现在就编号，第 7 步写进 `plan.json`。事实上没有的才是“不适用”，以后做的是范围外，三样不混。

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

有服务、有库的 `deploy.json`，照 `<skill>/starters/node-next/deploy.json` 改；要补的是 `mark` 和 `read` 两个脚本。`mark` 把对象编号存进 `{dir}`，`read` 从那里取；`read` 只打印业务内容，不打印时间。

没有服务的，“部署”就是装到一个干净地方，静态网站也是：`up` 放进 `{dir}`，用正式那种网站服务器和同一份配置在 `{port}` 上打开，`stop` 停掉它；版本写进成品里的一个文件，冒烟读它。命令行用 `--version` 报，写成 `1.0.0（提交号）`，例如把领用表转成月报的 `report`，测试的一层和部署：

```json
{"run": "python3 -m pytest --junitxml=reports/cli.xml", "kind": "junit", "report": "reports/cli.xml", "files": ["tests/cli/test_*.py"]}
```

```json
{"steps": {"build": "sh scripts/build.sh dist", "up": "sh deploy/install.sh {dir} {here}", "smoke": "sh deploy/smoke.sh {dir} {here}",
           "upgrade": "sh deploy/install.sh {dir} {here}", "rollback": "ln -sf ../versions/{prev} {dir}/bin/report",
           "stop": "rm {dir}/bin/report", "down": "rm -rf {dir}/bin {dir}/versions"},
 "not_needed": {"migrate": "没有库", "mark": "什么都不存", "…": "read restart backup wipe restore 同 mark"}}
```

冒烟先看装的是不是这一版，再做成一件真事，再看一件该拒绝的真被拒。

工具在命令里替换五个词：`{name}` 这次演练独有的容器前缀；`{port}` 空闲端口；`{dir}` 放备份的临时目录；`{here}` 当前提交号；`{prev}` 上一个 START 收口时的提交号。演练的次序，和每步期望看到什么：

1. `build` `up` `migrate` `smoke`：从空的起，冒烟过。
2. `mark` 写一条，`read` 读出来；`restart` 之后、`backup` `wipe` `restore` 之后，读出来都一样。
3. 从头起 `{prev}` 那一版，`mark`，`upgrade` `smoke` `read`，`rollback` `smoke` `read`：都一样。退回后的冒烟用旧版自己那份，`{here}` 也是旧版的号；上一版只有骨架、还写不进东西的，工具只看冒烟过，不比数据。
4. `stop` `smoke`：这次必须失败；`down` 清掉。

写的时候注意：

- `up` 时库还是空的，应用要能在没有表时启动，健康检查等 `migrate` 之后再过。
- 退回旧版后数据还要读得出来，迁移只加不删：删字段放到下一版。

## 做完时

- `check 6` 过。
