# Ordexa

Ordexa（原 engineering-delivery v7）：一个“需求 → 场景 → 任务 → 证据”的施工协调器 skill。
agent 只写语义；工具决定下一步、亲自跑测试、记录证据，并如实标注可信等级与评审来源。

- 状态：当前分支已到 P3（P1 + P2a–P2d-alt + P3-1/P3-2 + 嵌套 JSON/XLSX/Gherkin/YAML 特性 + P3-3 阶段 A/B +
  P3-live + P3-Node + `help pack` + P3-final2 适配器模板/`read_runs` 批量读取 + P3-final3 JUnit 过滤/alone +
  P3-tables ODS/HTML 表格导入 + P3-xls 旧版 `.xls` 导入与老格式收口）：**15 个命令、23 条阻断规则**；
  核心代码预算为 P3 上限 18,000 行（超过 18,200 行判定失败；当前 16,915 行）。版本记录见
  `docs/PLAN.md` 开头的版本记录（每一版一行，最新的在最后）；这里不重复写，免得过时。
- P3-live `env=live` 策略 v1（`docs/design/P3-live.md`）：每个执行阶段只跑 1 次（`repeat`、高风险默认 3
  与失败放大都不生效；RED/GREEN/L1 内环仍各跑一次），`DELIVERY.md` 写明每个 live 场景最近一次通过的
  收尾或里程碑重跑提交，规划卡片显示实际次数 `1（live 只跑一次）`；非 live 行为逐字不变。
- P3-3 通用 JUnit 适配器（`docs/design/P3-adapters.md`）：阶段 A 严格 JUnit XML 解析与卫生检查
  (`ordexa/junit.py`) 已交付；阶段 B 已接入 `runner`（`JunitRunner`）、`run red/green/refactor`、`submit`、
  `close`、里程碑 `everything`、`init --runner junit --junit-config <file>`、`doctor`/`next`/证据记录
  (`adapter` / `native_report`) 和 L2 `verifier/job.py`。配置示例：`{"runner":"junit","junit":{"command":
  ["npx","vitest","run","--reporter=junit","--outputFile={report}"],"report_env":"PLAYWRIGHT_JUNIT_OUTPUT_NAME",
  "token_pattern":"\\[\\s*sc[-_](\\d+)\\s*\\]","timeout":1800,"canary":{"command":["./scripts/junit-canary.sh",
  "{report}"]}}}`。每轮运行整条命令、每次用新的临时报告路径（16 MiB 上限、拒绝符号链接/DOCTYPE/ENTITY），
  `<failure>` 记为 ASSERTION、`<error>` 记为 ERROR，跳过/重复/缺失令牌报 E07；`tests/test_junit_adapter.py`
  覆盖真实 CLI 全流程与宿主机 L2 job 模拟。
- P3-Node（`docs/design/P3-node.md`）：L2 基础镜像加入 Debian `nodejs npm` 并设置
  `PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium`（不下载 Playwright 浏览器）。提交同时含
  `package.json` 与 `package-lock.json` 时，项目镜像在构建期以
  `npm ci --ignore-scripts --no-audit --no-fund` 安装依赖到 `/app/node_modules`（不执行 lifecycle scripts），并设置
  `ORDEXA_NODE_MODULES=/app/node_modules`；仅 `package.json` 无 lock 保持旧行为（不装 Node 依赖），只有 lock 无
  `package.json`、非法 JSON/UTF-8 或单文件超过 8 MiB 为项目镜像错误（可行动的 error statement）；缓存摘要无 Node
  文件时保持旧公式，有 Node 文件时包含基础镜像、requirements 行与原始 package 文件文本。`JunitRunner` 在
  checkout 与 canary 临时目录、`verifier/job.py` 在 probe 根创建指向依赖目录的 `node_modules` symlink
  （`ORDEXA_NODE_MODULES` 优先，其次项目根 `node_modules`；已有则不覆盖，清理不跟随链接），
  `resolve_executable` 按真实路径解析 `./node_modules/.bin/...`（npm/pnpm 软链）。限制：仅支持根目录单
  `node_modules`、仅 `package-lock.json`（不支持 pnpm/yarn lock）、不跑 package scripts、不下载 Playwright 浏览器。
  `tests/test_node_runtime.py` 覆盖单元行为，`tests/test_l2_container.py::DockerTests` 有真实 Node L2 端到端用例。
- P3-final2（`docs/design/P3-final2.md`）：构建/冒烟/P95 适配器模板在 `templates/adapters/junit_check.py`
  （仅标准库、Python 3.9+，复制进项目并提交后在 `junit.command` 调用，模板不计核心行数；说明与三个配置示例
  见 `templates/adapters/README.md`）；`evidence.read_runs` 改为一次 `for-each-ref` + 一次 `cat-file --batch`
  （200 条记录 git 调用 201 → 2；空 refs 只调 `for-each-ref`），返回结构、`_ref`、`prefix` 与错误行为不变。
- P3-final3（`docs/design/P3-final3.md`）：JUnit `junit.filter` + `ordered` alone 重跑（核心 +65 行，15,963 →
  16,028；P3 上限上调至 16,500/16,700，见 `docs/design/P3-adapters.md` §8）；README 剩余项如实收口。
- 规划：`docs/PLAN.md`（唯一依据）。初版规则目录：`docs/rules.p1.json`；各阶段详细设计在 `docs/design/`。
- 测试数据：`examples/` 下的示例 PRD（只用于测试，不是文档示例）。
- 约束：Python 3.9+ 标准库，零依赖；不使用 POSIX 专用 API；单行 ≤ 120 字符。

## P1 包含什么（之后各段加的内容见 `docs/PLAN.md` §8 和 `ordexa help`）

- 15 个命令（P1 的 13 个加 `handoff`、`amend`）：`init`、`intake add|blocks`、`add --from|--list`、
  `plan [--scope|--check]`、`review scope|task|milestone`、`next`、`verify [--quick] [--all]`、`help`、`doctor`、
  `begin`、`run red|green|refactor`、`submit`、`close`、`handoff`、`amend`。
- 源文档切块（段落 / 列表项 / 表格行 / 代码块），块 ID 由标题文本路径 + 内容哈希组成；覆盖检查、排除、外部引用。
- 台账（需求、场景、任务、OPEN / 假设 / 决定 / 冲突 / 外部依赖 / 外部引用、评审、排除），批量写入、别名、撤回。
- 负责人语言（`lang`，默认 zh）的 SCOPE.md 与任务卡，范围确认绑定页面哈希，并显示自上次评审以来的变化。
- 施工循环：RED / GREEN / REFACTOR 提交协议（区间按开工时记下的文件分类，不计入的文件：工具文件、源文件）、
  pytest 插件（JSON 报告）、失败分类（ASSERTION 按最内层项目帧）、令牌清册、repeat、金丝雀（按环境指纹）、
  证据存在 `refs/ordexa/runs/*`、进度只看 HEAD 历史上的运行、`submit` 在 HEAD 的干净检出里复跑得 L1（自验证）、
  关闭时在干净检出里回归（E23）并记下测试身份基线。
- 返工（第 4 版 S1 表）：GREEN 之后随时可以再跑 RED / GREEN；被拒的运行不写 Run，每个拒绝都给出现在走得通的命令；
  反例（`run red --against`）、`--unproven`、改测、钩子检测、评审触发项、评审包（`.ordexa/local/review/`）和
  算数的批准（`review task … --commit --answers --dispose`）。格子清单在 `docs/statemachine.p1.json`。
- 规划侧（第 4 版 S0 / S2 表）：任务风险由需求推出、只能调高；工具在任务上写“依据”，依据变了任务转为需重新规划
  （`add` 写 `replan`）；决定分范围类和过程类，只追加、用 `corrects` 更正，过程类决定可以 HOLD；任务撤下
  （理由必填、不可撤销）和场景退役；WAITING 只看没 DONE 的依赖；陈述与原文的对照标记（节选 / 另引 / 改写）。
- 运行时检测：钩子和 autouse fixture、被替换的写范围函数（导入后绑定快照）、测试身份（解包后的代码、闭包、
  参数和标记）、文件摘要按 AST；所有运行都在提交的干净检出里做（直接写原始 blob）。
- 23 条阻断规则（E01–E23），观察项 O01、O03–O12；每个代码都有 `ordexa help <code>`。
- 里程碑（P2c-1）：任务的 `milestone`（默认 M1）；成员全部 DONE 以后 `close <M>` 在干净检出里重跑全部收集到的测试
  （E22），记录在 `refs/ordexa/milestones/`，再由 `review milestone` 评审；`verify` 和 `next` 给出交付状态。
- 交付（P2c-2）：`ordexa handoff` 写 `plan/DELIVERY.md` 和 `HANDOFF.md`；`handoff --export <目录>` 导出 git bundle
  和 HEAD 的 zip，并从导出包克隆自检（E20：密钥和指向仓库外的符号链接）；DEMO profile 只在负责人要求时使用。
- profile 有 DELIVERY 和 DEMO（只在负责人要求时）；修订、里程碑、交接与 L2 验证者已在 P2 / P2d-alt 完成。

## P2d-alt：Linux 容器 L2 验证者

- 验证者侧独立组件 `bin/ordexa-verifier-linux`（`install --base <dir> --source <repo> --commit <id>`、
  `serve [--once]`、`start`/`stop`、`status --base <dir>`）：`start`/`stop` 单机后台管理 `serve`（`<base>/serve.pid`
  与 `log/serve.out`，无 systemd/自动重启）；`serve` 扫描队列里的 `task`/`suite` 请求，校验 git bundle 与内容键，
  在一次性 Docker 容器内（`--network none`、只读验证者代码、独立 `/tmp` 与 `/work`）用固定工具链重跑测试，
  再用 ed25519（`ssh-keygen -Y sign`）把结论签成 `results/<id>.json` + `.json.sig` 并追加 `log/results.log`；
  `audit` 请求只在宿主机只读验证者自己的已签结果与日志，不运行仓库代码。
- 容器基础镜像：`python:3.12-slim` + git + chromium + fonts-liberation + Debian `nodejs npm` + pytest 等，
  并设置 `PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium`；项目 `requirements.txt` 与 Node
  `package.json`+`package-lock.json` 在带网络的构建期装入按依赖摘要缓存的项目镜像层（npm 用
  `npm ci --ignore-scripts --no-audit --no-fund`，见 P3-Node）。浏览器 E2E 在项目 `requirements.txt` 里声明
  `playwright`，测试用 `/usr/bin/chromium`（或 `PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium` /
  `executable_path`）；Node Playwright 测试同样通过该环境变量使用系统 Chromium。离线容器不包含 Playwright
  自带浏览器下载路径，也没有网络或宿主机 Docker daemon；运行期依赖目录以 `node_modules` symlink 暴露。
- 构建者侧：`ordexa init --verifier <dir>` 读取 `<dir>/verifier.pub`，写入
  `config["verifier"] = {"key","dir"}`（未给 `--verifier` 时，`ORDEXA_VERIFIER_DIR` 下存在 `verifier.pub` 也会采用）；
  DELIVERY profile 下，`close <T>` 成功后自动请求该 close 提交的 `task`，`close <M>` 成功后请求 HEAD 的
  `suite`，交付只差 L2 时 `next`/`handoff` 也会请求 suite。构建者读取 `results/*.json`、核对日志 sha256，用
  `ssh-keygen -Y verify -f <dir>/allowed_signers -I ordexa-verifier -n ordexa-l2@1` 验签；
  验签结果与 L2 状态显示在 `DELIVERY.md`、`HANDOFF.md`、`next`、`verify`、`doctor`。
  验证者 `serve` 写 `<base>/heartbeat`（JSON：schema/pid/state/updated/processed/last_id），`status` 与 `doctor`
  显示最近心跳状态/年龄（仅最近活动，不证明进程存活）。
  E18 阻断把评审/确认记录写成 `verified: true`，E21 要求 profile 或 verifier 配置变更必须走 amendment。
  `ordexa verify --audit [--audit-timeout <秒>]` 读取 HEAD 内容键上已验签的 audit（没有则请求一次、默认最多等
  600 秒），打印 statement、签名/verifier 来源、delivery verdict 与 failed/missing tokens、每个任务的 verdict
  与失败令牌；已验签结论打印即退出 0（verdict 为 fail/pending 也明确显示失败，不冒充通过），未配置/未验签/
  error/超时退出 1，未验签时只列 advisory；需要验证者 `serve` 在运行。
- 历史任务级 L2 失败的 superseded 展示：任务在某次 close 内容键上的 L2 结论为失败，而 HEAD 内容键上已验签的
  `suite` 让该任务全部 live 令牌通过时，显示 `DONE@L2 (superseded)`（`DELIVERY.md`/`HANDOFF.md` 等级列同样为 L2）；
  旧失败保留在 `superseded_fail`，不重开任务、不改台账/历史。未验签、同内容键、HEAD 无通过 suite 或仍有令牌
  失败/缺失时保持原行为。
- L2 请求去重：builder 按内容键 + git 祖先关系去重（同 `kind`/`name`/`key` 且在队列中，或已有非 error 结论，
  且其提交是当前提交的祖先时不再请求；同 key 的 error 结论达到两次后停止请求）；验证者 `serve` 仍按
  `(kind, name, commit)` 精确去重/跳过。
- 如实限制：只有一个拥有免密 `sudo` 的 `user` 的单用户沙箱不是密码学强 L2（构建者可取得 root），强外部锚
  （另一台主机/CI）未接入；L2 失败不会自动重开任务；无守护进程/自动重启/崩溃恢复（`start`/`stop` 只做单机
  后台进程管理，`serve` 写心跳文件）；
  `init` 不自动探测默认 `/var/lib/ordexa-verifier`（用 `--verifier` 或环境变量）；`verify`/`next` 的 L2
  摘要仍是 advisory（不改变退出码）；`serve` 假定单进程顺序运行，无跨进程锁。详见 `docs/design/P2d-alt.md`。

## P3 结构化资料导入器

- `intake add` 按扩展名分派（`docs/design/P3-importers.md`，`ordexa help intake`）：`.md`/`.markdown` 保持原
  Markdown 切块；`.csv`/`.tsv` 按 RFC 4180 每行一个块；`.json` 支持对象数组或含唯一对象数组字段的包装对象，
  每条记录一个块（嵌套对象按源顺序展开为点分字段名，数组保留为紧凑 JSON 字符串，空对象/数组为 `{}`/`[]`；
  点分字段冲突、超过 32 层嵌套、重复键、非有限数等报 I02）；`.yaml`/`.yml` 以及顶层为 OpenAPI 的 `.json`
  按 OpenAPI 3.x 解析，每个 operation（身份取唯一 `operationId`，否则 `METHOD path`）和 `components.schemas`
  下每个 schema（身份取名字）各一个块，支持 `ident` 重锚定；YAML 子集解析用标准库：
  支持锚点/别名（深拷贝、重复锚点/未知别名 I02）、合并键 `<<`（显式键优先、多别名先出现优先、非 mapping I02）、
  核心标签 `!!str`/`!!int`/`!!float`/`!!bool`/`!!null`/`!!map`/`!!seq`（类型不合法 I02、未知标签 I02）与多文档
  （`yaml_load_all`；OpenAPI 多文档顶层 key 按顺序合并，重复顶层 key I02 指明文档/行，空文档/非 mapping I02，
  锚点不跨文档），仍拒绝 `?` 显式键、`- -` 行内嵌套、`%` 指令、inline `--- {...}` 和多行标量；`$ref` 原样保留。
  `.feature` 由 Gherkin 导入器解析（`docs/design/P3-importers.md` §13）：英文 `Feature`/`Rule`/`Background`/
  `Scenario`/`Example`/`Scenario Outline`/`Scenario Template`/`Examples`/`Scenarios`、步骤、标签、docstring、表格；
  每个 Scenario/Scenario Outline 一个可引用 `paragraph` 块（原文保留、字段含 title/tags/rule/steps、场景名或标签
  开头的 ID 作 `ident`），每个 Feature 一个合成 heading；坏输入 I02 带行号且不写登记表；脱敏/E05/排除一致。
- `.xlsx` 使用零依赖标准库（`zipfile` + `xml.etree.ElementTree`）基础导入：每个工作表按顺序成为一个独立表
  （标题/表头为工作表名），首条非空行为表头，后续每行一个 `kind:"row"` 块；支持共享字符串/富文本、内联字符串、
  公式缓存字符串、数字（原样文本，不做样式/日期转换或公式求值）、布尔、错误、空单元格、稀疏列和缺失单元格；
  身份/脱敏/转义/E05 与 CSV/JSON 行一致。ZIP 限制：文件 ≤32 MiB、单条目 ≤16 MiB、解压总量 ≤64 MiB、≤512 条目；
  拒绝加密、路径穿越、绝对路径、XML DOCTYPE/ENTITY 与外部工作表；`.xlsm` 不支持，坏文件 I02 且不写登记表。
- `.xls`（旧版 Excel 97–2003，OLE2/CFB + BIFF8）使用零依赖标准库（`struct`）基础导入：校验 CFB 头（v3/v4、
  512/4096 扇区、mini 扇区 64、cutoff 4096、FAT/DIFAT 与 DIFAT 链及扇区上限），从 FAT 或根 mini stream +
  miniFAT 读取 `Workbook` 流（仅 `Book` 的 BIFF5/7 I02 明确不支持），忽略宏/VBA/外部链接存储且不执行任何内容；
  BIFF8 全局子流解析 `BOUNDSHEET`（只导入 worksheet，跳过 chart/macro sheet，隐藏表导入；表名压缩 8-bit/UTF-16LE，
  空/重复表名 I02）、`SST`/`CONTINUE` 完整共享字符串（富文本 runs/ext 跳过，跨 `CONTINUE` 的字符段处理 option
  flags 字节），工作表子流读取 `LABELSST`/`LABEL`/`RSTRING`/`NUMBER`/`RK`/`MULRK`/`BOOLERR`/`FORMULA`（缓存
  数值/字符串/布尔/错误/空结果，字符串取后续 `STRING`），忽略 `BLANK`/`MULBLANK` 与未知记录；同一坐标后者覆盖。
  每个非空工作表成为独立表（标题/表头为工作表名，哈希 `xls
<工作表名>`，空工作表跳过），首条非空行为表头，
  后续非空行一个 `kind:"row"` 块；行号为 Excel 行号（1 起），数字整数且安全范围显示无 `.0`、否则最短表示，
  日期/样式不转换，不做公式重算；身份/脱敏/转义/E05/排除与 CSV/XLSX/ODS 一致。限制：文件 ≤32 MiB、≤4096 目录项、
  ≤2048 流、≤1,000,000 条 BIFF 记录、单串 ≤32,767 字符、≤500,000 单元格；加密（`FILEPASS`）、BIFF5/7、损坏/
  越界链/畸形记录均 I02 且不写登记表。`.xls` 实际为 HTML 表格（含 `<table`）时回退 HTML 导入器；XML Spreadsheet
  2003（`.xls` XML）、`.xlsm` 与其他格式明确 I02 不支持。
- `.ods`（OpenDocument 电子表格）使用零依赖标准库（`zipfile` + `xml.etree.ElementTree`）基础导入：`content.xml`
  的 `office:spreadsheet` 表按顺序各自成为独立表（标题/表头为工作表名，含 `table:display="false"` 隐藏表；标题哈希
  `ods\n<工作表名>`），首条非空行为表头，后续每行一个 `kind:"row"` 块；支持 `number-rows-repeated`/
  `number-columns-repeated`（空尾行重复跳过；异常重复 >1,048,576 或超限 I02）、`covered-table-cell`、多段
  `text:p`（换行连接）、字符串/富文本/数字/百分比/货币/布尔/日期/时间/公式缓存值（`office:value`/
  `office:string-value` 原样文本，不计算公式/样式）；身份/脱敏/转义/E05 与 CSV/XLSX 一致。ZIP/XML 安全与
  XLSX 同级（文件 ≤32 MiB、单条目 ≤16 MiB、总解压 ≤64 MiB、≤512 条目；拒绝加密/路径穿越/DOCTYPE/ENTITY）；
  限制：≤16,384 列、≤1,048,576 行、≤100,000 展开行、≤500,000 单元格；坏文件 I02 且不写登记表。
- `.html`/`.htm` 使用标准库 `html.parser.HTMLParser` 导入 UTF-8 文本（≤8 MiB，非 UTF-8 I02）：提取所有顶层
  `<table>`（嵌套 `<table>` I02；`script`/`style`/`template`/`noscript` 内容忽略）；`<caption>` 作标题，无 caption
  时单表为 `table`、多表按序 `table 1`/`table 2`，重复标题追加 ` (2)` 等；标题哈希 `html\n<标题>`。支持
  `thead`/`tbody`/`tfoot`/`tr`/`th`/`td`、实体解码（`&amp;`、`&#...;`、`&nbsp;` 等）、大小写不敏感、容错未闭合标签；
  `colspan`/`rowspan` 展开（原格保留文本、跨格补空串，span 1..1000）；HTML 空白折叠为空格，`<br>` 变换行；
  `line`/`end` 取 `<tr>` 的源行号。首条非空行为表头（空表头/重复表头/只有表头无数据/空表/无表/超宽额外非空格
  均 I02），行块语义/字段/首列 ID/行号列/脱敏/转义/E05 与 CSV/XLSX/ODS 一致；限制 ≤100,000 行、≤16,384 列、
  ≤500,000 单元格；坏文件 I02 且不写登记表。
- 导入块使用合成标题（`table` / `openapi` / XLSX、XLS 或 ODS 工作表名 / HTML caption 或 `table N`），支持按块或标题排除、E05 覆盖检查、`intake blocks`、
  脱敏（块文本/字段/ident 不保留密钥形状）；新导入器不改源文件，坏文件失败 I02 且不写登记表。
- 测试规格可用 `.feature`（Gherkin，见上）或 Markdown/CSV/TSV/JSON；
  观察项 O12（非阻断，`docs/design/P3-final.md`）：活动需求陈述命中权限/角色/访问控制/拒绝措辞、已有场景但不是
  任何场景标 `negative: true` 时，提示“建议为权限/拒绝路径补负例场景（guard negative）”；无场景、暂缓/撤回需求或
  已有负例场景不提示，每个需求只报一条；不改变阻断规则数。仍是保守提示，没有角色 × 操作表。
  P3 剩余未做（如实收口）：
  - 旧版 `.xls`（BIFF8）已由 P3-xls 支持；仍不支持 XML Spreadsheet 2003（`.xls` XML）、`.xlsm`、BIFF5/7 与
    加密 `.xls`（均明确 I02）；旧的其他二进制表格格式未支持（Markdown 多表、XLSX/XLS/ODS 多工作表、HTML 多表格、
    JSON 多记录均已支持；`docs/design/P3-importers.md`）。
  - 强外部 L2 锚（独立 CI 适配器/发布证明）属 P5，未做；当前 GitHub Actions 已真实通过 `unit` 与手动
    `verifier-docker` 端到端测试（见 `docs/PLAN.md` 与下文 CI）。
  - JUnit 适配器：`junit.filter` 可选节点过滤 + `ordered` alone 重跑已由 P3-final3 实现；设计限制仍如实保留——
    通用 JUnit 无法可靠源码定位，测试身份检查不可用（`identity: null`、`around: []`），`own` 静态断言检查
    记 observation（`missing-test-function:<token>`），无 hooks/导入来源/AST 检查，`<failure>` 仅记
    ASSERTION、`<error>` 仅记 ERROR；无 `filter` 时每轮运行整条命令且不做 alone；`filter` 依赖项目测试
    runner 自身的过滤参数（如 `vitest -t`、`playwright -g`、`pytest -k` 或自定义脚本）。
  - 构建/冒烟/P95 适配器已由 P3-final2 模板（`templates/adapters/junit_check.py`，
    `docs/design/P3-final2.md`）补齐，性能优化已由 `evidence.read_runs` 批量读取（`git cat-file --batch`）完成。
  - L2 容器 Node/Playwright 运行时已由 P3-Node 实现（基础镜像含 `nodejs npm`、项目锁安装与 `node_modules`
    暴露），但仅支持根目录 `node_modules`、`package-lock.json`、无 lifecycle scripts 且不下载 Playwright
    浏览器。
  - `env=live` 策略已由 P3-live v1 实现（`docs/design/P3-live.md`）；配置 `filter` 时 live 不进入 alone，
    后续过滤轮只包含需重试的选中 token（live `repeats=1` 只随首轮完整命令运行一次）；未配置 `filter` 时
    JUnit 整条命令仍会在其他令牌需要多轮时多次调用命令。

## P3-final2：适配器模板与 `read_runs` 批量读取

- 构建/冒烟/P95 适配器模板：`templates/adapters/junit_check.py`（仅标准库、Python 3.9+、无 shell）与
  `templates/adapters/README.md`。复制进项目并提交（如 `scripts/ordexa_junit_check.py`），用
  `ordexa init --runner junit --junit-config <file>` 配置 `junit.command` 调用：
  `python3 junit_check.py <build|smoke|p95> --token SC_0001 [--token ...] [--report <path>] [选项] [-- <命令...>]`。
  `build` 跑构建命令（`--timeout` 默认 1800；退出 0 通过，非 0/超时失败）；`smoke` 对 `--url`（可重复）
  发 GET（`--expect-status` 默认 200，支持 `2xx`/`3xx` 等；使用 urllib 默认重定向策略，匹配最终状态；
  单请求 `--timeout` 默认 10）；`p95` 顺序运行命令 `--samples` 次（默认 10，`--timeout` 单次默认 300）测墙钟
  毫秒，按最近秩 `ceil(0.95*N)-1` 求 P95 并与必填 `--max-ms` 比较。每个 token 生成
  `<testcase classname="check" name="<kind> [SC_0001]">`，全部 token 同结果；失败用
  `<failure type="AssertionError">`（超时也是 failure，不是 error）；命令输出只保留末尾约 500 字符并先做
  密钥样式脱敏；`--report` 缺省读 `ORDEXA_REPORT`。退出码 0 通过、1 检查失败（写报告）、2 坏参数/报告写失败
  （不写报告，JUnitRunner 报 D02）。局限：模板不自动安装依赖/启动服务/重试；L2 容器无网络，外部 smoke URL
  不可达；p95 只测提交命令在纯净检出里的耗时；外层 `junit.timeout` 需覆盖内层超时与多 URL/多采样总时长；
  详见 `templates/adapters/README.md` 与 `docs/design/P3-final2.md`。
- 性能：`evidence.read_runs` 由每条记录一次 `git cat-file blob`（N+1 次 git 进程）改为一次
  `git for-each-ref` + 一次 `git cat-file --batch`（任意非空前缀固定 2 次；200 条记录 201 → 2 次；空 refs
  只调用 `for-each-ref` 并返回 `{}`）。按 `<oid> <type> <size>\n<content>\n` 精确按字节数读取，支持内容含
  换行/Unicode；按 ref 排序、task 分组、`_ref`、`prefix`/`MILESTONES` 语义与 `write_run` 的 seq 行为不变；
  坏输出（missing/截断/坏 JSON/空输出）抛 `S01` 可行动错误。测试 `tests/test_perf_read_runs.py` 用 200 条
  `refs/ordexa/runs/...` 记录断言语义一致与 git 调用计数。

## `help pack`：完整开发包清单

`ordexa help pack` 是完整开发包（complete development pack）的交付完整性清单，不是新的工具检查规则；
按项目实际范围裁剪，但不得编造文档、结果、签名或引语：

- 文档层：逐页 UI/UX 规格、架构与工程合同、独立审计报告、文档索引与基线（至少三份文档 + 索引）。
- 真实浏览器 E2E 与证据：真实 Chromium 跨角色核心旅程（不是 `test_client`；固定时钟/确定性数据/无外网），
  绑定提交的截图、axe 扫描 JSON（`serious`/`critical` = 0）、旅程报告、可复现命令与 README，`evidence/` 留最终
  全量测试输出与产物。
- L2 独立重跑证据：已签名的 suite/task 结果 JSON + `.sig`、`allowed_signers`/指纹、`results.log` 摘要与
  `VERIFY.md`；交付状态以最终 HEAD 的已签 suite 为准。
- 打包与导出：`ordexa handoff --export <folder>` 产出 zip 与 git bundle；`input/` 放 PRD/资料副本；
  顶层 README 说明状态、HEAD、验证结果、目录树、复检命令与残余风险；跑常规密钥检查。
- 测试与环境契约：运行/测试依赖（含 Playwright 等测试依赖）写入 `requirements.txt`；离线 L2 容器无网络、
  无宿主机 Docker daemon，依赖它们的部署冒烟只能算宿主发布证据；浏览器用 `/usr/bin/chromium` 或
  `PLAYWRIGHT_CHROMIUM_EXECUTABLE`；测试/README 不绑定某台机器的工具版本或路径；令牌 `__SC_XXXX` 与
  `@pytest.mark.sc`，如实标注层级（`test_client` 集成测试不等于真实浏览器 E2E）。

- 模板与自检：可复制模板在 Skill 的 `templates/pack/`（顶层 README、docs 文档层、e2e 与 evidence 索引、
  `VERIFY.md` 及真实浏览器测试骨架），复制后替换 `{{...}}` 占位符；交付前运行
  `python3 tools/check_pack.py <pack-dir>`（`--json` 可选）检查结构、占位符残留与基础证据（截图非空、
  axe serious/critical = 0、l2 JSON + `.sig` 配对、测试输出非空等）。它只做结构与基础一致性检查，
  不验证业务内容真伪、测试是否真实运行、证据绑定或签名有效性。

Ordexa 本身提供清单、证据记录与检查；文档层、浏览器 E2E 和证据产物仍由按该清单工作的 agent 生成，Skill
没有内置自动生成这些文档/E2E/证据的流程。

## 基准验证（事实摘要）

两套自编基准（不随本仓库/Skill 分发；这里只记流程结果，不引用测试内容或验收答案）：

- 基准 1（community-repair）：175 块 → 32 需求 / 46 场景 / 13 任务全部 DONE@L1，M1 全量重跑 46/46；
  整改后最终 L2 suite 46/46 验签通过，产出完整开发包（docs/e2e/evidence/L2 签名/export）。
- 基准 2（青禾图书馆）：新导入器实测 5 源 191 块（PRD 84 / CSV 矩阵 9 / JSON 日历 27 / OpenAPI 6 /
  品牌规范 65），21 MUST 需求 / 38 场景 / 10 任务、38 tests；L2 suite 38/38 验签通过；并在其上验证了
  历史 L2 失败 superseded 展示（请求去重由单元测试覆盖）。

## 分发 / Skill 包

- 生成：`python3 tools/package_skill.py --out <目录或 .zip 路径>`（默认 `/tmp/ordexa-skill-<version>.zip`，
  输出在仓库外；`--out` 给目录时写入 `<目录>/ordexa-skill-<version>.zip`；同名文件存在时原子替换，并打印
  zip 路径、文件数和大小）。脚本只用标准库，打包前校验清单（必需文件存在，含模板与 `tools/check_pack.py`；
  拒绝 tests/其他 tools/examples/.git/.pytest_cache/__pycache__/密钥/临时文件；JSON 可解析），写完后重新
  打开 zip 校验条目。
- 包内顶层目录 `ordexa-skill/`：`SKILL.md`、`README.md`、`bin/ordexa`、`bin/ordexa-verifier`、
  `bin/ordexa-verifier-linux`、`ordexa/**`、`ordexa_runtime/**`、`help/**`、`rules.json`、`omissions.json`、
  `docs/**`（含 `docs/design/**` 与 `docs/PLAN.md`）、`templates/pack/**`（完整开发包模板）、
  `templates/adapters/**`（构建/冒烟/P95 JUnit 检查模板与说明）、`tools/check_pack.py`（开发包结构自检
  工具）。不含 `tests/`、其他 `tools/`（仅带 `tools/check_pack.py`）、`examples/`、`.git`、缓存/字节码文件、
  密钥/私钥文件或基准私有材料。
- 使用：解压后从任意项目目录运行 `python3 -I <解压目录>/ordexa-skill/bin/ordexa <command>`；
  启动器自行把解压包顶层加入 `sys.path`，`rules.json`、`help/`、`ordexa_runtime/` 都从包内解析，不需要仓库或
  绝对路径。例如：

  ```
  unzip -q ordexa-skill-2026-12-22.zip -d /tmp/ordexa-dist
  cd /path/to/project
  python3 -I /tmp/ordexa-dist/ordexa-skill/bin/ordexa init --python <带 pytest 的 python>
  python3 -I /tmp/ordexa-dist/ordexa-skill/bin/ordexa doctor
  # 完整开发包结构与基础证据自检（模板在 /tmp/ordexa-dist/ordexa-skill/templates/pack/）
  python3 -I /tmp/ordexa-dist/ordexa-skill/tools/check_pack.py /path/to/pack-dir
  ```

- 验证者组件 `bin/ordexa-verifier` 与 `bin/ordexa-verifier-linux` 也在包内。

## 运行

- `python3 -I bin/ordexa <command>`（在项目目录里）。`-I` 会把当前目录移出 `sys.path`，
  所以 `python3 -I -m ordexa` 只有在 ordexa 已安装到 `sys.path` 上时才可用；启动器 `bin/ordexa` 自己补路径。
  从分发包运行时，把 `bin/ordexa` 换成解压后的 `<解压目录>/ordexa-skill/bin/ordexa`。
- 从 `ordexa next` 开始。默认 runner 是 pytest：项目的 Python（需带 pytest）由 config `python` 指定；
  `ordexa doctor` 检查并给出修法。要改用通用 JUnit 命令适配器：`ordexa init --runner junit --junit-config
  junit.json`（`junit.json` 是 `junit` 对象），`ordexa doctor` 显示 `runner  junit <执行文件或 MISSING>
  command: <argv>` 与 parser-only / 命令 canary；可选 `junit.filter` 模板（至少含一个 `{pattern}`）用于多轮
  与 alone 时只运行选中的 testcase，无 filter 时每轮运行整条命令。L2 容器的
  Python+pytest 之外还带 Debian `nodejs npm`；Node 项目提交 `package.json`+`package-lock.json` 即由项目镜像
  安装并在运行期暴露 `node_modules`（`ORDEXA_NODE_MODULES`）；Playwright 浏览器不下载，使用系统 Chromium
  （`PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium`）。
- pytest 插件在 `ordexa_runtime/`，只加到子进程的 `PYTHONPATH` 上；JUnit 适配器每次运行使用新的临时报告路径
  （`{report}` 占位符、`ORDEXA_REPORT` 或 `report_env`），并在解析前拒绝 DOCTYPE/ENTITY。

## 测试

```
ORDEXA_TEST_PYTHON=<带 pytest 的 python> python3 -m unittest discover -s tests
```

- 临时项目建在 `TMPDIR` 下（本机用 `~/.local/.sys/.v2/ws/ordexa/.work/tmp`）。
- 不设 `ORDEXA_TEST_PYTHON` 时，施工类测试（build、tamper、S1、路径、E09）带说明跳过。
- 篡改语料的 P1 子集在 `tests/test_tamper.py` 和 `tests/test_tamper_v4.py`，按 `test_T04_…` 等命名；
  S1 格子测试在 `tests/test_s1.py`（`test_S1_A1_…`），路径测试在 `tests/test_paths.py`（`test_S3_Q01_…`）。
- 打包脚本测试在 `tests/test_package_skill.py`（运行脚本到临时 zip，检查布局/排除项和解压后启动器；必需
  文件含 `templates/adapters/junit_check.py` 与 `templates/adapters/README.md`）。
- 适配器模板测试在 `tests/test_adapter_templates.py`（build/smoke/p95 CLI、本地 HTTP 服务、退出码、
  `ordexa.junit.parse_report` 解析与 token/outcome、脱敏/截断、`--report`/`ORDEXA_REPORT`）。
- `read_runs` 批量读取测试在 `tests/test_perf_read_runs.py`（200 条记录语义、git 调用 ≤2、prefix/里程碑、
  空仓库、坏输出错误与 `write_run` 序号）。
- JUnit 过滤/alone 测试在 `tests/test_junit_filter.py`（filter schema/I02、指纹变化、`{pattern}` 转义与单参数、
  后续过滤轮、argvs/native_report 汇总、过滤轮缺失/跳过/重复、空选中跳过、ordered alone、single/live 排除、
  无 filter 回归与 L2 `junit_files` 扫描）。
- 完整开发包校验工具测试在 `tests/test_pack_tools.py`（有效/缺失/空文件/占位符/坏 JSON/`--json`/坏路径）。

## CI（GitHub Actions）

`.github/workflows/ci.yml`（workflow 名 `CI`）在 `push`（所有分支）、`pull_request` 与 `workflow_dispatch` 触发，
权限仅 `contents: read`：

- `unit` job（ubuntu-latest，Python 3.12，`pytest==8.4.2`，`timeout-minutes: 15`）：设置
  `ORDEXA_TEST_PYTHON=python`，运行 `tests/test_p3_importers.py`、`tests/test_p3_openapi.py`、
  `tests/test_p3_xlsx.py`、`tests/test_p3_xls.py`、`tests/test_p3_ods.py`、`tests/test_p3_html.py`、
  `tests/test_p3_gherkin.py`、`tests/test_p3_yaml_features.py`、
  `tests/test_guards_observation.py`、`tests/test_adapter_templates.py`、`tests/test_perf_read_runs.py`、
  `tests/test_pack_tools.py`、`tests/test_package_skill.py`、`tests/test_junit.py`、
  `tests/test_junit_adapter.py`、`tests/test_junit_filter.py`、`tests/test_node_runtime.py`、`tests/test_live_policy.py`、
  `tests/test_l2_builder.py` 与
  `tests/test_l2_container.py -k "not DockerTests"`（Unit 子集）。不需要 Docker、私有服务或额外网络
  （除安装 pytest），也不依赖固定的本机 venv 路径。
- `verifier-docker` job（仅 `workflow_dispatch` 手动触发，ubuntu-latest，`timeout-minutes: 30`）：设置
  `ORDEXA_TEST_PYTHON=python`、`ORDEXA_DOCKER=docker`，运行 `tests/test_l2_container.py` 全量（含 DockerTests：
  构建 `python:3.12-slim` 基础镜像/安装 Chromium、容器内重跑与签名等）。它会拉镜像、装包并运行真实容器，
  较慢且依赖 runner 的 Docker 与网络；在真实 GitHub runner 上验证前不要改成自动触发。
- 状态：该 workflow 已在 GitHub Actions 上真实通过 `unit`（Python 3.12）与手动触发的 `verifier-docker`
  端到端测试；`verifier-docker` 仍仅在手动 `workflow_dispatch` 时运行，不改为自动触发。

## 预算（`python3 tools/check_budgets.py`，测试里也会跑）

上限以 `docs/PLAN.md` §9.1 与 `docs/design/P3-importers.md` §8 为准；`python3 tools/check_budgets.py` 打印每一项的
当前用量和上限：核心代码行数（`ordexa/`、`ordexa_runtime/`、`bin/ordexa`、`bin/ordexa-verifier`，非空行，不含测试、
工具与 `templates/`；P3 上限 18,000 行，超过 18,200 行才失败，见 `docs/design/P3-importers.md` §8；
当前 16,915 行）、
SKILL.md（≤ 2,500）和单个说明页
（≤ 1,200）的 token 数（近似：ASCII 字符 / 3.5 + 每个非 ASCII 字符 1）、15 个命令、23 条阻断规则、单行长度 ≤ 120。

规则目录：`python3 tools/build_rules.py [--check]`，由 `docs/rules.p1.json` 生成 `rules.json`。
遗漏清单：`python3 tools/build_omissions.py [--check]`，生成并校验 `omissions.json`。
