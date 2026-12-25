# 第 6 步：工程合同

读：`surfaces.json`、`spec.md`、`model.md`、`design/pages/`、`explore/technical.md`（归为 `base` 的做法在这里落地）。写：`design/architecture.md`、`design/external.md`、`commands.json`、`deploy.json`，补齐 `surfaces.json`；有库写 `design/data.sql`，有接口写 `design/api.json`，没有就删掉那份模板；有老数据要搬时再写 `design/migration.md`。

写到开发者不用再做选择。凡是有两种做法的地方，选一种，写上理由。

## 做

1. **技术栈。** 给人看的面，框架和组件库第 5 步已经定了，照它写。其余（服务端、库、测试工具）资料写了的照用，已有代码的沿用；没写的，看 `<skill>/starters/` 有没有对得上的：

   | 现成的 | 什么时候用 |
   |---|---|
   | `node-next` | 有登录、有库的网站，页面和接口一起部署 |
   | `node-fastify-next` | 同上，接口还要单独给别人用，或有长时间的后台任务 |
   | `weapp-native` | 微信小程序 |
   | `electron` | 装在电脑上的程序，数据存本机 |

   选了就把它的 `commands.json` 和 `deploy.json` 复制进 `package/`，写上 `"starter": "node-next"`，只改产品需要的地方；`pack` 会把整套带进包里。后台加小程序用两套，写成表 `{".": "node-fastify-next", "weapp": "weapp-native"}`，命令怎么接看 `<skill>/starters/weapp-native/README.md` 的“放进别的项目”。
   **没有库、没有登录的站，命令行，库，别的语言，都不套它们**：不写 `starter`，照下面的例子自己定。测试工具要能出 Playwright、Vitest 或 JUnit 报告。版本写到具体的号，记进 `decisions.json`。
2. **`architecture.md`**，按模板写，没有的那节写一句“没有”。页面用的类型从 `api.json` 生成，不手抄第二份；密钥只写名字、用途、缺了会怎样，不写值。
   - **几块业务都要登记的东西，一块一个文件，自动收集**：路由、菜单、演示数据、规则、文案、权限表、后台任务。在“目录”里写清放哪、叫什么、谁来收，例如 `lib/menu/requests.ts` 由 `lib/menu.ts` 按文件名收齐；用起步模板的照它的 `README.md`“加一块业务”那张表抄。写成一个大文件，每张卡都要改它，几路就只能排队。
   - **该不该只写一份**，问一句：明天改这一处，另一处不改，算不算错？算错就是同一条规则（“可用 = 在库 − 占用”，申请、批准、月报都算它），第二处就只留一份。不算错只是长得像（物品名和部门名都最多 40 字），第三处还一样再合。
   - **做成什么**，从小到大挑，第一个够用的就停：约束、对照表、函数、组件、类。类只用在三种情况：区分错误的种类；一直拿着状态或连接；现在就有两种做法。不许 `BaseService`、`RequestManager` 这种什么都装的。
   - **两块以上要用的**写进“共用的”，一样一行：签名、文件、哪张卡做、哪几块用、最容易弄错什么。都由样板块做完，别的路才开。只有一块用的留在自己目录，不进表。
   - 模型“不能破的规则”每条写明由谁守住：数据库约束、事务，还是代码。能用数据库约束的就用约束。
   - 每个“两个人同时做”写明具体手段，例如 `UPDATE … WHERE on_hand - reserved >= $1`，看影响行数。
3. **`data.sql`**（有库才写）：能在空库里直接执行。字段类型、非空、默认值、唯一、外键、检查约束、索引都写上。在真数据库里跑一次；都不行就在 `DECISIONS.md` 的“做法说明”写“data.sql 没有执行过”。表由 `T-01` 照它一次建全，所以这时就要写全。没有接口碰的表，上一行写 `-- internal: 谁在用`；谁都往里加、互不影响的表（操作记录、通知），上一行写 `-- append: 谁在写`。
4. **`api.json`**（OpenAPI 3.1，有接口才写）：
   - 每个操作写 `operationId`、`x-requirements`、`x-tables`、`x-roles`、`x-caller`，以及**所有**会返回的状态码。`x-caller` 只有三种：`page` 页面，`worker` 后台任务，`external` 别的系统、部署脚本和健康检查。
   - `x-roles` 写谁能调、看得到哪几条，照模型的权限表：`{"员工":"自己的","主管":"本部门的"}`。不登录也能调的写 `{"公开":"登录之前要用"}`。页面 `roles` 里的人，他用到的接口都要允许他。测试会拿每个角色和没登录的真的调一遍（`tryEveryRole`），发的是空内容、不存在的编号，没登录要 401，不该进的要 403。所以**身份和角色先查，参数和记录后查**，写进 `architecture.md` 的“一次请求怎么走”。
   - 报错统一一种结构，例如 `{code, message, details}`；每个状态码的 `description` 里列出它的 `code`；对应的原话在页面文件里。
   - 每个写操作都有被拒的情况；有登录的，每个读操作至少有没登录的情况。
   - 有登录的，不登录也能调的接口逐个列在 `architecture.md`，写明理由，一般只有登录和健康检查；其余一律 401，退出也算在内。
   - 会重复提交的操作写明怎么认出重复。
   - 有服务的要有 `getHealth`：`GET /api/health`，给部署和冒烟用；有库的查一次库，连不上返回 503。没有服务的不写它，成品要能报自己的版本。
5. **核对页面**（有接口的）：每页的 `operations` 都在 `api.json` 里；每个 `操作名.路径` 都能在返回（表单是请求）里找到；`examples/` 的字段都是表里有的；`x-caller: "page"` 的操作都有页面在用。
6. **`external.md`**：每个外部服务写用途、官方文档地址和版本、调哪个接口、超时多少秒、重试几次、结果不知道时查什么、费用上限、密钥放哪个环境变量、没配密钥时怎么拒绝。运行的系统里不许有“没配就假装成功”。测试用本机的假服务，验到哪一层写哪一层。没有外部服务就写一句“没有”。不确定的接口去查官方文档，不靠记忆。
7. **`commands.json`**：用现成的一套就从那里来，否则照模板。每个面要有一层拿做好的成品从头走到尾（`surfaces.json` 的 `walk`）；有规则要算的，再有不开浏览器的一层。浏览器跑得了的用 Node 的 `@playwright/test`（`kind: "playwright"`，和后端用什么语言无关），axe 和页面规则在里面顺着查，不另设一层。别的测试工具 `kind` 写 `junit`，给报告路径。用不到的命令（如 `services`）不写；写了 `services` 就要能重复运行。
   - `junit` 的层，不是 Python 的要多写一项 `exam`：一个文件，里面四个小测试，会过、会失败、跳过、崩掉，由 `T-01` 写，工具拿它考这一层读得准不准。它不能落在哪一层的 `files` 里。
   - 一层在子目录里跑的，写 `"in": "weapp"`，`files` 仍从仓库根写起。
   - 资料写了快慢的，另设一层，写 `"when": "stage"`：平时只有它自己那张卡跑，阶段收口和最后全量时单独跑，不和别的测试抢机器。
   - 都写 `open`，评审、终审和负责人靠它亲手用。有页面的：建自己的库、灌演示数据、起网站，打印网址和每个角色的账号；接口：起好的服务加一把试用的 key；命令行、库：一个装好了的干净 shell。
   - `run` 里不写测试目录，工具会把要跑的文件接在后面。`start` 的端口从环境变量来，测试时等于 `E2E_PORT`；起网站的脚本自己传端口也行。
8. **要从老系统搬数据的**，照 `<skill>/templates/each/migration.md` 写 `design/migration.md`：老字段逐个对应、怎么转、转不了的怎么办、搬完怎么对数。
9. **`deploy.json`**：第一次演练在样板块做完时，不在最后。十四步，每步一条命令，例子见下。每一版带着提交号（镜像的标签、文件夹的名字），这样才能升级和退回。没有的写进 `not_needed`，带上理由，照事实定：
   - `build` `up` `smoke` `stop` `down` `upgrade` `rollback` 哪种项目都要：打得出、装得上、用得了、停得掉、卸得掉、升得了、退得回。
   - 只要有一个面存东西，`mark` `read` `restart` `backup` `wipe` `restore` 都要。`migrate` 可以写“程序启动时自己做”。
10. **补齐 `surfaces.json`**，照 `<skill>/templates/surfaces.json`：
   - `first` 平时先在哪一层看到红；`walk` 用成品从 `enter` 进去走到尾的那一层，不许直接调内部函数。两个面共用一层，`sizes` 要一样，不一样就分两层。
   - `a11y`：浏览器跑得了的写 `axe`；跑不了的写一条真行为的编号，第 7 步写它。命令行查：不只靠颜色、`NO_COLOR` 管用、转圈能换成一行静字、每个提问都有对应的参数。没人看也没人敲的写“没人看”。
   - `keeps` 存什么、存在哪；什么都不存的，以“不存”开头。`ship` 怎么装上、升级、退回。
   - **`not_run`：该做、这里没条件做的**（真机、签名、提审、真发布、真模型），一样一句，`needs` 指到要负责人给的 `N-01`。没条件是“没跑”，事实上没有才是“不适用”，以后做的是范围外，三样不混。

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

有服务、有库的 `deploy.json`，照 `<skill>/starters/node-next/deploy.json` 改；要补的是 `mark` 和 `read` 两个脚本。`mark` 把对象编号存进 `{dir}`，`read` 从那里取；`read` 只打印业务内容，不打印时间，前后才能一字不差。

没有服务的，“部署”就是装到一个干净地方，静态网站也照这个意思。例如把领用表转成月报的命令行 `report`，测试的一层和部署：

```json
{"run": "python3 -m pytest --junitxml=reports/cli.xml", "kind": "junit", "report": "reports/cli.xml", "files": ["tests/cli/test_*.py"]}
```

```json
{"steps": {"build": "sh scripts/build.sh dist", "up": "sh deploy/install.sh {dir} {here}", "smoke": "sh deploy/smoke.sh {dir}",
           "upgrade": "sh deploy/install.sh {dir} {here}", "rollback": "ln -sf ../versions/{prev} {dir}/bin/report",
           "stop": "rm {dir}/bin/report", "down": "rm -rf {dir}/bin {dir}/versions"},
 "not_needed": {"migrate": "没有库", "mark": "什么都不存", "…": "read restart backup wipe restore 同 mark"}}
```

冒烟先看装的是不是这一版，再做成一件真事，再看一件该拒绝的真被拒。

工具在命令里替换五个词：`{name}` 这次演练独有的容器前缀；`{port}` 空闲端口；`{dir}` 放备份的临时目录；`{here}` 当前提交号；`{prev}` 上一个 START 收口时的提交号。演练的次序，和每步期望看到什么：

1. `build` `up` `migrate` `smoke`：从空的起，冒烟过。
2. `mark` 写一条，`read` 读出来；`restart` 之后、`backup` `wipe` `restore` 之后，读出来都一样。
3. 从头起 `{prev}` 那一版，`mark`，`upgrade` `smoke` `read`，`rollback` `smoke` `read`：都一样。
4. `stop` `smoke`：这次必须失败；`down` 清掉。

写的时候注意：

- `up` 时库还是空的，所以应用要能在没有表时启动，健康检查等 `migrate` 之后再过；或让 `up` 只等数据库。
- 退回旧版后数据还要读得出来，所以迁移只加不删：删字段放到下一版。
- `wipe` 真的清空数据，不然 `restore` 什么也没证明。

## AI 常犯的错

- **接口只写 200。** 逐条状态表的“不满足时”对过去，每个都要有状态码。
- **先查后改。** “查库存够不够，再扣”中间会被人插进来。写成一条带条件的更新，或在事务里锁行。
- **有表没人用，有接口没人调。** 补上使用者或删掉，不要加 `internal` 混过去。

## 做完时

- 随便挑一条旅程，能顺着说出每一步从哪进、调什么、存到哪、失败时回什么。
- 每个面六件事写全；写了“没跑”的，都说得出差什么。
- `check 6` 过。
