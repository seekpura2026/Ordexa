# Ordexa 新版：设计

这份文件定三样东西：仓库怎么摆、包和记录长什么样、命令怎么用。写工具的人和写说明的人都照它做，两边才对得上。
目标见仓库外的《升级规划》。一句话：一个全新的 AI，只拿到这个 skill 和一份 PRD，就能做出有真实测试记录、能部署的系统。

## 1. 五条原则

1. **主干不能选。** 行为级 TDD、Playwright E2E、官方 axe、全量验证、部署演练，每个项目都跑；真不适用（例如没有页面）由计划里的事实决定，不由 AI 勾选。
2. **工具只管客观的事**：下一步、编号和漏项、真跑命令、读原始报告、比对、导出、查密钥。写得好不好由另一个会话评审。
3. **一份计划、一份日志。** 进度全部由日志算出来，不另存状态。给人看的进度页是生成的。
4. **每次拦人都说三件事**：哪里不行、在什么位置、怎么改。能不拦就只提醒。
5. **证据跟着代码走。** 记录和代码在同一个仓库里，关一张卡推一次。换一台机器，克隆下来就能接着做；记录断了，重跑一遍也能接上。

## 2. 仓库

```text
SKILL.md            入口，5,000 token 以内
guides/plan/        出包各步，一步一份：1-sources 2-explore 3-spec 4-model 5-pages 6-contracts 7-tasks 8-pack
guides/build/       施工各步，随包带走：0-setup 1-task 2-review 3-stage 4-release 5-audit 6-change
guides/audit.md     单独做一次审计时用；guides/fix.md 单独做一次整改时用
roles/              派给另一个会话的话术：product-explorer tech-explorer package-auditor implementer
                    reviewer-product reviewer-engineering final-auditor
templates/          包里各文件的空模板，带一小段填好的例子；each/ 是每页、每张卡的样子，只在 skill 里看，不复制
starters/           node-next、node-fastify-next：测试配置、axe 助手、compose、Dockerfile 的可用写法
tool/               ordexa.py 和它的模块；只用 Python 3.9 标准库
tests/              工具自己的测试
legacy/v6.3.4/      旧版原样，搬完再说；安装时不带
```

`tool/`、`guides/build/`、`roles/`、选中的起步模板和 `sources/` 会被 `ordexa.py pack` 复制进包里，所以没装 skill 的 AI 也能照着包施工，终审也能对照负责人的原话。

出包在一个工作目录里进行（`init` 只收不存在或空的目录，可以已有 `.git`；它只提交自己写的东西）：`sources/`（原始资料，只读）、`package/`（写出来的包）、`construction/`（这一段自己的日志和评审，不导出）。
导出的压缩包解开就是施工项目的起点：根目录有 `START.md` 和给各种 AI 工具看的 `AGENTS.md`（几行，指向 START.md），其余都在 `package/`；代码写在根目录。

## 3. 包

出包时在一个工作目录里写 `package/`。编号一经写入不再改号。

```text
package/
  START.md            给施工方：这是什么、从哪开始（一条命令）；导出时放到根目录
  DECISIONS.md        给负责人的一页：资料定了什么、要他定的几件事、要他给的东西
  decisions.json      requirements.json      acceptance.json      plan.json      commands.json      deploy.json
  explore/            product.md  technical.md  compare.json
  spec.md             完整的产品规格
  model.md            对象、状态、规则、权限、旅程
  design/             system.md  tokens.css  pages/P-01.md…  architecture.md  data.sql  api.json  external.md
  demo/index.html     能点的 Demo，用同一份 tokens.css
  tasks/T-01.md…
  guide/ roles/ tool/ sources/ starter/ MANIFEST.json      由 pack 放进来；starter/ 是 commands.json 里 starter 点名的那套
```

### 3.1 JSON 文件

```text
decisions.json     [{id:"D-01", topic, status:"written|code|proposed|conflict", choice, source:["PRD.md:12"],
                     reason, alternative, ask:bool, answer?}]
requirements.json  [{id:"R-001", text, source:["PRD.md:12-14"], origin:"written|added|assumed", scope:"in|later|out", note?}]
compare.json       [{id:"X-01", found_by:"product|technical|both", what, class:"must|enhance|base|configurable|future|unrelated",
                     goes_to:["R-012"] 或 [], decided:"D-05"?, why}]
acceptance.json    [{id:"B-001", title, requirements:["R-001"], layer:"<commands.json 里的一层>",
                     covers:["createOrder:201"]?, journey:"J-01"?, page:"P-02"?, states:["默认","库存不足"]?, given, when, then}]
plan.json          {starts:[{id:"S-0", title, goal, units:[{id:"U-01", title, journeys:["J-01"], tasks:["T-01"]}]}],
                    handoffs:[{id:"H-01", from:"T-03", to:"T-07", what, behaviors:["B-041"]}]?,
                    needs:[{id:"N-01", what, who, before:"T-12", until}]?}
```

- 出处写 `文件:行` 或 `文件:起-止`，行号从 1 数。出包时对 `sources/` 查，施工时对 `package/sources/` 查。
- 每份 JSON 的字段类型在 `tool/plan.py` 的 `SHAPES` 里，读进来先照它核对；类型不对时只报类型，别的先不报。写成 `null` 的当没写。
- `class` 对应总规范第 05 条的六类。归到 future、unrelated 的不进范围，但要留在表里。
- 行为（B-…）是最小的验收单位：一次输入或操作，一个能看见、能读回的结果，值要写死。同一条规则的几组数据是一条行为的几个测试，不拆成几条。
- `states` 是这条行为依次走过、要扫 axe 的页面状态。写了它就要写 `page`，层必须是 playwright 的。
- `model.md` 里每条旅程的标题写成 `### J-01 名称`。
- `handoffs` 是一块业务做出来、另一块业务接着用的东西：`from` 做出它，`to` 是第一张用它的卡，`what` 写清交的是什么、约定是什么。`to` 要直接或间接依赖 `from`；`behaviors` 至少一条，归 `to` 或排在它后面的卡管，证明真的接得上。`depends` 跨了 Unit、却没有一条交接写到这两张卡，`check` 只提醒。
- `needs` 是要别人给的东西：代码仓库、账号、密钥、域名、真实数据。`before` 是第一张没有它就做不成的卡，`until` 是拿到之前拿什么顶着（本地替身，协议照官方文档）。没拿到的，`status` 一直列着；离 `before` 不到三张卡时，`next` 每次提醒。拿到了运行 `got N-01 "放在哪"`。到最后还没拿到的，`status` 和终审请求写明“只用替身测过，没有真的接过”。

### 3.2 页面和任务卡的表头

放在两行 `---` 之间，一行一个 `键: 值`，多个值用逗号隔开。

```text
页面：id, route, title, roles, requirements, operations, states
任务：id, title, depends, requirements, pages, operations, tables, behaviors, files, risk(normal|high)
```

- 页面的 `states` 是这页真会出现的状态，第一个是默认状态。每个状态至少有一条行为的 `states` 带着它；每页至少一条页面测试。
- 任务卡正文按这个顺序：结果；要读的（文件和小节）；要改的文件；做的顺序；容易错的规则（写死的值）；不做的。
- 任务的 `files` 是这张卡会动的文件，写路径或通配，测试也算。出包时必填；施工时缺了只提醒（旧包没有它）。关卡时工具拿这张卡真正改过的文件和它比，多出来的只提醒，写进日志和评审请求。以后几路同时写，也靠它看哪几张卡不会撞车。

### 3.3 接口和数据库

- `design/api.json`：OpenAPI 3.1。每个操作有 `operationId`、`x-requirements`、`x-tables:{read:[],write:[]}`、`x-caller:"page|worker|external"`（external 也包括部署脚本和健康检查），写明所有会返回的错误。
- `design/data.sql`：能直接执行。没有接口碰到的表，上一行写 `-- internal: 谁在用`。

### 3.4 commands.json

```json
{
  "starter": "node-next",
  "install": "pnpm install --frozen-lockfile",
  "services": "docker compose -f compose.dev.yml up -d --wait",
  "check": "pnpm typecheck && pnpm lint",
  "build": "pnpm build",
  "start": "pnpm start",
  "open": "node scripts/open.mjs",
  "code": ["src/**", "app/**"],
  "test": {
    "unit": {"run": "pnpm exec vitest run", "kind": "vitest", "files": ["tests/unit/**/*.test.ts"]},
    "api":  {"run": "pnpm exec vitest run --config vitest.api.ts", "kind": "vitest", "files": ["tests/api/**/*.test.ts"]},
    "e2e":  {"run": "pnpm exec playwright test", "kind": "playwright", "files": ["tests/e2e/**/*.spec.ts"]}
  }
}
```

- `starter` 可以不写。写了，`pack` 就把 skill 里那套起步模板（连同点开头的文件，不含它的 `commands.json`、`deploy.json`）放到 `package/starter/`；S-0 从那里抄骨架。没有这个名字的模板，第 6 步查漏时就拦。
- `open` 可以不写，有页面却没写时只提醒。它给人打开系统自己用：建一个自己的库，执行迁移，放演示数据，在 `E2E_PORT`（没设就挑一个空的）上起正式构建，打印网址和每个角色一个账号；收到 Ctrl-C 或 SIGTERM 就停下网站、删掉库。评审和终审请求里写着它。
- `push` 可以不写，负责人定了推到哪再写，例如 `git push origin HEAD:refs/heads/ordexa-build`。写了，工具在关卡、收口、送评审、收评审、全量、改包、换工具之后运行它，代码和记录一起推走。没定之前列在 `needs` 和 `DECISIONS.md` 里问（建议私有仓库里单独一个分支，不碰会触发上线的分支）；工具不会因为有 `origin` 就自己推。推之前先查新提交里有没有真的令牌或私钥，有就不推，说出在哪。推不上去只提醒，下次一起推。没写 `push`，`status` 和每次收口都说“记录只在这台机器上，机器坏了就接不上”。
- 层的名字由项目定；有页面就必须有 playwright 的 `e2e` 层。另设一层 playwright 的也行，规则一样：工具看 `kind`，不看名字。
- `kind`：`vitest`、`playwright` 由工具自己加报告和“不重试”的参数；别的测试工具写 `junit`，另给 `report`（报告路径）。
- 工具把要跑的文件加在命令后面。每次跑测试前先跑 `services`（要能重复运行）。
- 工具给命令加这些环境变量：`COMPOSE_PROJECT_NAME`（按主仓库定，干净克隆和主仓库共用同一套开发用数据库容器）、`E2E_PORT`（每次一个空闲端口）、`E2E_PORTS`（几个空闲端口，逗号隔开，第一个就是 `E2E_PORT`）、`ORDEXA_RUN`（每次一个新名字，测试拿它建自己的库，跑完删）。评审请求里也写着它们。
- 测试分几路同时跑，几路由 `ORDEXA_WORKERS` 定；没设就是 4，但不超过处理器个数的一半，至少 1。`playwright` 的层照它给 `E2E_PORTS`：第一个端口等到有为止，其余的当场有空才拿，少了就少跑几路；别的层只有一个端口，路数看 `ORDEXA_WORKERS`。
- 一个测试进程就是一次自己的运行：在它里面，`E2E_PORT`、`DATABASE_URL`、`ORDEXA_RUN`（后面加 `_w<n>`）说的都是它自己的网站和库。
- `code` 是业务代码的位置。red 的时候动了哪些业务代码、各加了几行，写进评审请求；屏幕上不说。

### 3.5 deploy.json

```json
{"steps": {"build": "…", "up": "…", "migrate": "…", "smoke": "…", "mark": "…", "read": "…", "restart": "…",
           "backup": "…", "wipe": "…", "restore": "…", "upgrade": "…", "rollback": "…", "stop": "…", "down": "…"},
 "not_needed": {"migrate": "没有数据库"}}
```

命令里可以用 `{name}`（这次演练独有的容器前缀）、`{port}`、`{dir}`（放备份的临时目录）、`{prev}`（上一版的提交号，见第 7 节）、`{here}`（当前提交号）。
`mark` 从正式入口写进一个对象，`read` 把它读出来打印；前后两次 `read` 的输出必须一样。

## 4. 测试怎么对上行为

- **编号写进测试标题**：`test('B-012 库存不够时下单被拒', …)`。工具在原始报告的完整标题里找编号，不用选择器，也不猜文件名。
- 一条行为可以有几个测试（多组数据、多个浏览器），要全过才算过。
- 跳过、没跑到、重试才过，都不算过。Vitest 读它的 JSON 报告（显示通过但留着失败信息的，是重试过的），同时看退出码；Playwright 读 JSON 报告（`flaky` 是重试过的）；`junit` 读 JUnit。退出码不是 0，报告里又找不到对应的失败，算没通过。
- **什么算 red**：断言失败。浏览器里等不到要的元素也算。找不到模块、语法错误、连不上网站、钩子里出错、一条测试都没跑到，不算。
- 一张卡的行为可以一条一条做，也可以几条一组。`green` 只要求点名的行为通过；同一文件里还没轮到的行为可以继续红着，别的测试不能红。
- **axe 并在页面测试里**：走到一个状态、断言看到了它，就在原地扫。助手在起步模板的 `tests/support/axe.ts`：`expectNoA11yViolations(page, testInfo, '库存不足')`，状态名必填，用官方 `@axe-core/playwright`。它附上两份：`axe`（`{state, …axe-core 的完整结果}`）和 `page`（`{state, url, status}`）。
- 工具照 `states` 逐个核对：扫过、是 axe-core 的原始结果、是这一页、状态码小于 400、`passes` 不为 0、违规为 0。少扫一个状态、名字对不上，都不算过，并说出缺哪一个。`close S-…`、`verify` 的输出和日志、`status` 都写明“axe 扫了 N 页 M 个状态，违规 0”。
- **一条行为有几个情形时**，`red` 的日志记下每条几个失败、共几个；有一上来就过的，提醒里列出来，也写进评审请求，不拦。
- **哪些文件算一条行为的测试**，看它最近一次 `red` 或 `proof` 跑到的；测试文件认可的内容整个项目只有一份，每次 `red`、`proof`、`done` 成功时更新（`done` 认可那一刻的全部测试文件）。改了测试没有再 `red`，一律拦，几张卡共用的文件也一样；改名、拆分之后重新 `red` 就行。
- 开工先考测试工具（`exam`）：工具往每一层放一个会过、一个会失败、一个跳过、一个重试才过的小测试，看读出来的对不对，再删掉。有页面的项目还要考 axe：用项目自己的助手（测试目录里导出 `expectNoA11yViolations` 的那个文件）扫两页，一页没毛病，要过；一页有个没名字的按钮，助手要让测试失败，工具自己读原始结果也要读得到这条违规。读不对就不能开工。
- 换了机器、重新克隆、挪了目录、换了工具，都要重考。这几种情况 `exam` 先跑 `install` 和 `services`，再考。

### 4.1 页面检查

负责人的真实项目里，接口做得快，最费时间的是页面最后的收尾：文案、格式、对齐、漏掉的状态，来回很多次。所以能由机器查的，每走到一个状态就查，不留到最后。

测试里走到一个状态、断言看到了它，就调用 `checkState(page, testInfo, '库存不足', {role: '主管'})`，一次做完三件事：扫 axe；在 390、768、1280 三种宽度各跑一遍页面规则；各截一张图。规则在 `tool/page_rules.js`，纯浏览器代码，不依赖框架，随包走，施工方不能改；助手在起步模板的 `tests/support/page.ts`。

| 规则 | 拦 |
|---|---|
| `overflow` | 整页能左右滚 |
| `tiny-text` | 看得见的字小于 11px |
| `touch` | 390 宽时，按钮、输入框、下拉、图标按钮的高或宽小于 40px；正文里的链接不算 |
| `clipped` | 按钮、标签、标题、表头的字被截掉，又没有别的办法看到全文 |
| `one-char-lines` | 字被挤成一行一两个；按钮的字折行 |
| `overlap` | 两段字叠在一起 |
| `raw-id` | 露出 UUID 一类的内部编号，或 `undefined`、`null`、`NaN`、`[object Object]`、`Invalid Date` |
| `raw-time`、`raw-enum` | 露出没格式化的时间；露出 `PENDING_REVIEW`、`orders.status.paid` 这类代码里的写法 |
| `placeholder` | 没写完的占位字 |
| `broken-image` | 图片没加载出来 |
| `dialog-focus` | 弹窗开着，焦点不在里面 |
| `lost-input` | 换了宽度，填过的内容没了 |
| `first-screen` | 标了 `data-main` 的主内容，390 和 1280 宽时不在第一屏 |
| `console`、`requests` | 控制台报错；请求失败，又不在这个状态声明的 `fails` 里 |
| `words`、`date-format`、`money-format` | 用了项目的禁用词；日期、金额不是项目定的写法 |

只提醒的：字小于 12px；触控 40 到 44px；没标 `data-main`；页头超过 4 个按钮；一行超过 2 个动作；筛选超过 6 个；说明文字单段超过 80 字；手机上弹窗宽过 85%；不能点的按钮没说原因；表格里的字被截掉却没给看法；同一个入口在导航里出现两次。

规则宁可漏，不可错拦：拿不准的放进提醒。每条报出：哪条规则、多宽、哪个元素、看到的字。

项目自己的部分在 `package/design/rules.json`：

```json
{"words": [{"no": "后端", "use": "系统", "from": "负责人 12-24"}],
 "formats": {"date": ["YYYY-MM-DD", "YYYY-MM-DD HH:mm"], "money": ["¥#,##0.00"]},
 "rules": [{"id": "G-01", "text": "引用别的对象，显示它的名字，不显示内部编号", "check": "raw-id", "from": "默认"}],
 "except": [{"rule": "touch", "page": "P-07", "state": "默认"?, "why": "…", "by": "负责人 12-24：“原话”", "until": "2027-01-31"}]}
```

- `rules` 是全站规则。模板里带一套默认的，负责人每提一条意见就加一条，查所有页面，同一句话不用说第二遍。`check` 写机器规则的名字、行为编号，或 `review`（每次页面评审逐页看）。
- `except` 只有负责人能批，写上原话和到期日；到期那天起重新拦。

## 5. 命令

都写成 `python3 package/tool/ordexa.py <命令>`；出包时用 skill 里的那一份，加 `--root <工作目录>`。只有 `next` 需要记住。

| 命令 | 做什么 |
|---|---|
| `next` | 说清现在在哪、下一步做什么、读哪份说明、做完运行什么。永远只给一件事 |
| `init <资料目录>` | 建出包的工作目录：把资料复制进 `sources/`，放好模板。目录不空就拒绝，不动里面的东西 |
| `check [步骤]` | 查漏：格式、断链、没归属、没覆盖、出处不存在。默认查到当前这一步为止。第 1 步过了，就打印要负责人定、还没答复的决定，现在就发出去，不等答复 |
| `pack` | 全部 `check` 过了才成包：放进工具、说明、话术、原始资料、选中的起步模板，写清单，查密钥，压缩；再解到空目录里重查一遍。评审通过之后又改过的文件，打印出来，写进日志和清单的 `after_review`。压缩包用工作目录的名字 |
| `show T-05` / `show U-02` | 打印一张卡（或一块里全部卡）要用的：行为全文、接口（连同它引用到的每个组件）、库表的 SQL |
| `exam` | 考测试工具，见第 4 节。换了地方就先装依赖、起服务 |
| `red T-05 [B-021 …]` | 跑这些行为的测试，要看到它们因为断言失败；成功后把测试提交 |
| `green T-05 [B-021 …]` | 测试文件和 red 时一字不差，全过；成功后提交 |
| `refactor T-05 [--none "理由"]` | 整理之后再跑这张卡的全部测试；成功后提交 |
| `proof B-021 --break <补丁>` | 行为早就成立、看不到 red 时用：工具打上弄坏它的补丁，看到测试失败，再还原 |
| `review S-1`（或 `review model`、`review package`） | 一个 START 的每块都收口了才能评。写出评审请求，每份备好一个干净克隆给评审动手；评审交回结果后再运行一次，核对并记下。不用干等，照 `next` 接着做 |
| `done T-05 [--tests-changed "理由"]` | 代码和最近一次 `refactor` 一字不差，工作区干净，再跑全部非浏览器测试，都过才关卡。这张卡的浏览器结果引用那次 `refactor`，日志的 `browser_from` 写明是哪次。动过已关任务的旧测试要写理由 |
| `close U-02` / `close S-1` | 收口。U：卡都关了，跑这块业务的旅程。S：评审过了（S-0 不用），在干净克隆里从安装开始跑全部，再打标签 |
| `verify` | 最后的全量：干净克隆，安装、检查、构建、全部测试，逐条对计划。前面的 START 都收口了才能跑；过了就替最后一个 START 记收口、打标签 |
| `rehearse` | 部署演练，见第 7 节。有一个 START 收口了就能试演 |
| `audit` | 一次写出终审的几份请求，核对结果；有 must 就变成新卡，或者重开原来的卡 |
| `change begin "为什么"` / `change end` | 施工中改包的唯一办法：改完查漏，列出受影响的卡，已关的重开；看不出影响谁的文件也列出来。改过包，之前的 `verify`、`rehearse` 就不算数 |
| `reopen T-03 "为什么" [--tidy]` | 已关的卡有毛病：先有一条能重现它的失败测试（同一个编号，或用 `change` 加新行为），再走一遍。`--tidy`：行为没错只改写法，不用新测试，测试也不许动，直接 `refactor` |
| `recover "为什么"` | 记录断了、代码还在：全部重跑一遍，把真的做完的卡接上，见第 6 节 |
| `got N-01 "放在哪"` | 要别人给的东西拿到了，记一笔，不再提醒 |
| `upgrade` | 施工中途换新版：用新版 skill 里的那一份工具，加 `--root <项目>` 运行。换掉包里的工具、说明、话术，重写清单，记下新旧版本。已关的卡不动；测试工具重考，`verify`、`rehearse` 重来 |
| `status` | 打印进度，生成 `construction/PROGRESS.md` |

退出码：0 成，1 不行（会说怎么改），2 用法不对或环境缺东西。

顺序由 `next` 管：
- 出包：1 对齐真源 → 2 双轴探索 → 3 定规格 → 4 建模（范围内的需求超过 60 条才要 `review model`，不到就由 `review package` 一起看）→ 5 页面、设计系统、Demo → 6 工程合同 → 7 任务和验收 → 8 `review package`，然后 `pack`。
- 施工：第一个 START 固定是 `S-0`，只搭环境：工程骨架、测试工具、数据库、一条健康检查和一个能打开的首页，先过 `exam` 再做第一条 red。之后一张卡一张卡走：red → green（可反复）→ refactor → done；一个 Unit 的卡都关了就 `close U-…`。各个 START 收尾不一样：

  | 哪一段 | 块都收口以后 |
  |---|---|
  | S-0 | `close S-0`，不评审；它的代码跟下一个 START 一起评 |
  | 中间的 | `review S-…` → 没有 must → `close S-…` |
  | 最后一个 | `verify`（替它收口）→ `rehearse` → `audit` → 完成。终审就是它的评审 |

- `next` 从上往下看，命中就停。包改到一半、包被悄悄改了、这个地方还没考过测试工具，都排在最前面：
  1. 手上有一张做到一半的卡：先做完它。评审这时交回来的，只多说一句“这张关了就处理”。
  2. 计划里最早的、没收口的 START：有没关的卡就做卡，块没收口就收口，该评审就 `review`，结果都交回了就再运行一次 `review` 收，有 must 就重开卡，过了就 `close`。
  3. 它在等评审：去后面的 START 照第 2 条找事做，同时写明在等哪几份请求。
  4. 都没有了：前面的在等评审，就说“等评审”；都收口了，就是最后的全量、演练、终审。
- 过了就直接给下一步，从不说“等人确认”。要负责人定的事集中在 DECISIONS.md；没答复的先按建议做，在进度页上列着。

`next` 会指到说明里的某一节，所以小节标题是固定的，两边都照这张表：

| 文件 | 小节 |
|---|---|
| `guides/plan/1-sources.md` … `8-pack.md` | 整份读，不指小节 |
| `guides/build/0-setup.md` | 搭骨架、考测试工具、第一张卡、换一台机器接着做、记录断了 |
| `guides/build/1-task.md` | 开始一张卡、先失败、再通过、整理、页面的测试、看不到失败时、关卡 |
| `guides/build/2-review.md` | 派评审、处理发现、有分歧时 |
| `guides/build/3-stage.md` | 收口一块业务、收口一个阶段 |
| `guides/build/4-release.md` | 最后的全量、部署演练、交付说明 |
| `guides/build/5-audit.md` | 派终审、处理终审的发现 |
| `guides/build/6-change.md` | 改包、重开一张卡、换新版工具 |

`next` 的样子：

```text
现在：S-2 › U-04 › T-05「库存不够时不能下单」 第 2 步，共 4 步
做什么：写业务代码，让 B-021、B-022 通过。测试文件不要再动。
读：package/tasks/T-05.md，python3 package/tool/ordexa.py show T-05 打印的内容，package/guide/1-task.md 的“再通过”
另外：S-1 在等评审：construction/reviews/S-1/1-product/REQUEST.md，交回来后运行 python3 package/tool/ordexa.py review S-1
做完运行：python3 package/tool/ordexa.py green T-05
```

拦人的样子：

```text
不行：B-021 的测试没有因为断言失败，是找不到模块。
在哪：tests/api/orders.test.ts，报告 construction/runs/0007-T-05-red/report.json.gz
怎么改：先写一个空的 createOrder（返回 undefined），让测试走到断言，再运行 red。
```

## 6. 施工记录

```text
construction/
  log.jsonl                         唯一的日志，只追加；写的时候加文件锁
  runs/0007-T-05-red/               record.json  report.json.gz  output.txt（大就截断，写明截了多少）
  reviews/S-1/1-engineering/        REQUEST.md  RESULT.json（不同意时施工方写 DISPUTE.md；裁决在 1-engineering-ruling/）
  audit/1-final-auditor/            同上；还有 1-product/  1-engineering/
  verify/1/  rehearse/1/
  PROGRESS.md                       生成的
```

- 一条日志：`{"n":7,"time":…,"event":"red","task":"T-05","behaviors":{"B-021":"failed:assertion"},"ok":true,"commit":…,"run":"runs/0007-T-05-red"}`。没过的也记。
- `red`、`green`、`refactor` 成功后由工具提交，信息写 `T-05 red: B-021 B-022`。这样先有失败的测试、后有代码，从提交记录就能看出来。运行前后工作区的内容必须一样。
- 日志随每次提交进 git，不另做防伪。要不要相信，看别人在干净克隆里跑 `verify` 的结果。
- 记录要小到推得动。axe 的原始结果里，通过的和不适用的规则只留名字和个数，违规和拿不准的原样留着（上次试跑 895 份报告，35.6 MB 变 3.1 MB）。`done` 的日志只记和上次不同的测试文件，不每次抄全部。评审截的图，`RESULT.json` 里没提到的不进 git。
- 命令超时要连子进程一起停掉；Playwright 用 SIGINT，不然网站会留在端口上。

### 换一台机器，或者记录断了

负责人的真实项目里出过：证据只留在本机，那台机器的数据丢了，后面只能手工接。所以两种情况都要接得上。

- **换机器**：克隆，运行 `next`。`.git/ordexa-here` 记着“在这个位置考过测试工具”，它不会跟着克隆走，所以新地方一定先 `exam`。还没交回的评审请求里写着旧机器的临时目录：干净克隆不在了，`review` 就照同一个提交重新备一份，改写请求里的路径。没推上去的要重做，最多一张卡。
- **记录断了**：`construction/` 丢了，或者有人没用工具、直接写了代码。`recover "为什么"` 在干净克隆里从安装开始跑全部，逐张卡看：行为全部通过的记成已关，注明“没有先失败的记录”；没全过的留着照常做。`risk: high` 的卡不自动关：每条行为用 `proof` 弄坏代码，证明测试抓得住，再照常关。收口、评审、全量、演练、终审一样不少。进度页和终审请求列出这些卡，终审每张至少挑一条行为，弄坏代码看测试会不会失败。
- `next` 走到一张什么记录都没有的卡，发现它的测试已经提交在仓库里，就提示有 `recover`。

### 评审

评审按 START 做，请求写出去以后做的人不等，接着做后面的卡。这个 START 的卡里有页面的两路（product、engineering），没有的只要 engineering；`risk` 不决定几路，`high` 的卡在请求里排在最前，要评审亲手攻击。`model` 和 `package` 用 package-auditor 一路。

- **第 1 轮**的请求列出这个 START 的全部块、卡、旅程，和提交范围：第一次评审从“收到的包”那次提交开始，把 S-0 也算进来；以后从上一次评审第 1 轮的提交开始。还写明：话术文件、改了哪些文件、测试里被改掉或删掉的旧行、红灯时一上来就过的情形、干净克隆在哪、怎么把项目跑起来、结果写到哪。
- **第 2 轮起**只派上一轮有 must 的那几路，只核对那些 must 和为它们改的地方；另外的新发现，只有会丢数据、越权、算错、用不了的才能写 must。改动按提交列（以这几张卡的编号开头的，加上没写卡号的），不混进别的 START 的。要重开过或新加的卡关上了，才能再送。
- **过了就是过了。** 之后卡重开、代码再改，都不用再评，块和 START 也不用重新收口。这些“评审之后又改过的”（卡、原因、文件）列进终审请求。
- **终审**三路一起：product、engineering 看最后这个 START 和没有哪次评审看过的（没有页面就没有 product），final-auditor 看整个系统，三份都带上“评审之后又改过的”。有 must：改完重新 `verify`、`rehearse`，再只派那几路核对。过了以后代码又变：`verify`、`rehearse` 重来，再只请 final-auditor 看改动。终审请求写出以后加的都不另评，由终审的下一轮看：往评过的 START 里加卡，照上面的走；加了整个 START，就在要派的几路之外再加 engineering（它的卡里有页面，再加 product），请求里对新 START 写第 1 轮那种内容，范围从上一次终审请求的提交算起；这一路正好也有 must 要核对，两段写在同一份里。
- **建议（should）不拦。** 工具把它们记进日志，`status` 列一份清单；该跑最后的全量时，`next` 提醒值得改的一次改完，其余写进 README 的“已知问题”。
- 出包的评审也一样：没有 must 就是过了，之后还能改字，`pack` 如实列出；有 must 就改，再开第 2 轮只核对。

`RESULT.json`：

```json
{"role":"engineering","commit":"…","verdict":"pass|changes",
 "checked":[{"what":"同时下 20 单","command":"…","result":"正好 1 单成功"}],
 "findings":[{"id":"F1","level":"must|should","where":"src/orders.ts:41","what":"…","repro":"…","expected":"…"}]}
```

工具核对：提交对得上；`checked` 至少三条，每条有命令或操作和结果；每条发现的位置真的存在；有没解决的 must 就不能是 pass。施工方不同意某条发现，写明理由，由另一个新会话裁一次。
工具证明不了评审真的是另一个会话，说明里要写明这一点；它只保证评审确实动手查过。

## 7. 部署演练

`rehearse` 从干净克隆开始，按固定顺序跑，任何一步不对就停，全部原始输出留档：

1. `build` → `up`（空的数据卷）→ `migrate` → `smoke`
2. `mark` → `read` 记下输出
3. `restart` → `read` 要一样
4. `backup` → `wipe` → `restore` → `read` 要一样
5. 用 `{prev}` 从头起一套旧版 → `mark` → `upgrade` → `smoke` → `read` 要一样 → `rollback` → `smoke` → `read` 要一样
6. `stop` → `smoke` 这次必须失败（证明冒烟真的在看网站）→ `down`

上一版不取计划里最后一个 START 的收口，取它前面各 START 收口时和每次送评审时的提交，从最近往前找，第一个代码和现在不同的（等评审时后面的卡都做完了，收口时的代码就和现在一样，送评审时的还不一样）。输出、日志和终审请求都写明用的是哪一个，例如“上一版：S-1 第 1 轮送评审时的提交”。所以有两个以上 START 的项目都能演练升级和回滚。没有时第 5 段写“没有上一版”，不算过也不算没过，如实列出。`not_needed` 里的步骤要有理由，进报告。

每个 START 收口后都可以先试演一次，记录里标明试演；要到全部收口、改包之后再跑的那次才算数。

## 8. 会拦人的事

| 名字 | 什么时候 |
|---|---|
| 缺文件、格式不对 | 这一步该有的文件没有、读不出来、字段类型不对，或还是没动过的模板 |
| 断链 | 用到的编号或起步模板不存在，或任务互相等 |
| 没归属 | 在范围内的需求、页面、接口、表、行为没有任务；一条行为有两张卡 |
| 没覆盖 | 需求没有行为；页面没有页面测试；页面的某个状态没有行为扫 axe；接口没有成功和被拒两种；旅程没有从头走到尾的 e2e |
| 出处不对 | 写的行不存在或是空行 |
| 包被改了 | 施工中动了包，又没有走 change |
| 没先失败 | 测试没有因为断言失败 |
| 测试变了 | red 之后又改测试；或者改掉、删掉了已关任务的测试，又没有写理由 |
| 没通过 | 失败、跳过、没跑到、重试才过、报告里找不到；refactor 之后代码又变了；前面的 START 没收口就跑最后的全量；这个地方还没考过测试工具 |
| 无障碍 | `states` 里有一个状态没扫、名字对不上、不是 axe-core 的原始结果、扫的是别的页或错误页、什么都没扫到，或有违规 |
| 评审没过 | 没评、有没解决的 must、有 must 却什么都没改就想再送、没有动手查的记录 |
| 没提交 | 工作区不干净 |
| 复验不一致 | 干净克隆里结果不同 |
| 演练失败 | 某一步出错，或读回来的不一样 |
| 有密钥 | 导出时查到。JSON 转义后面的、Word 和 Excel 这类压缩文件里面的、没有 BOM 的 UTF-16 都查；压缩文件读不了也拦，说出名字 |

其余一律只提醒：像没写完的字样（待定、待补、TODO、TBD）；一张卡超过 20 条行为；一个 START 超过 10 张卡；行为超过范围内需求的 2 倍、又超过 40 条；超过 3 轮评审。

## 9. 从旧版搬什么

去向以 `docs/step0/DISPOSITION.md` 为准。内容照搬或改写进新说明的，优先是那份清单里“旧版最好的十样”和第 4 节“没人会走到的好内容”。工具里直接搬的：安全写文件（`path_safety.py`）、查密钥（`export_package.py`，先修误报和漏扫）、真跑命令时的记录方法（`host_evidence.py`）。旧文件一律不删，留在 `legacy/`。

说明里的例子不许用会议室预订，也不许用业主的产品；统一用“办公用品申领”：员工提申请，主管审批，仓库发货，库存不能变负数。
