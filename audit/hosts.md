# CBCC 3.15.88｜Codex 与 Claude Code 通用安装实测（2026-12-14）

负责人要求（2026-12-14）：CBCC 是通用 skill，Codex 和 Claude Code 都要能装能用。

环境：macOS arm64；Claude Code 2.1.332；codex-cli 0.172.0；Node v22.11.0（项目内 `.work/node`）；Python 3.9.6。
全部在隔离配置里做（`CLAUDE_CONFIG_DIR`、`CODEX_HOME` 指向 `.work/hosts/` 下的空目录），负责人真实的 `~/.claude`、`~/.codex` 未改动（已 grep 核对）。
本轮只做本地安装与发现，**没有调用任何模型**；“装上后真的能用”需要开新会话实跑，见文末待定事项。

```sh
H=~/.local/.sys/.v2/ws/cbcc/.work/hosts   # plugin/ = 3.15.88 原样副本
export PATH=~/.local/.sys/.v2/ws/cbcc/.work/node/bin:$PATH
```

## 结论一览

| ID | 严重度 | 现象 | 状态 |
|---|---|---|---|
| HO-01 | P0 | 发行包不带任何 Claude Code 能识别的清单，按原样装不进 Claude Code | CONFIRMED |
| HO-02 | P0 | 只装 skills 目录（两种宿主通用的 skill 装法）时，正式构建器整个不能用 | CONFIRMED |
| HO-03 | P1 | `--runtime-check` 把安装目录里任何多出来的文件判为失败，宿主或系统随手写入的文件就会让它 `ready:false` | CONFIRMED |
| HO-04 | P1 | 正式生产必须有 Node + Python；负责人这台 Mac 原本没有 Node | CONFIRMED |
| HO-05 | P2 | Codex 默认沙箱是 read-only，写项目文件需要用户放开写权限；Skill 正文没有提示 | CODE_READ |
| HO-06 | 待测 | 交接说明里的“正文直接读取 0/10” | NOT_RUN |

已确认可用的部分：
- 补上一个 `.claude-plugin/marketplace.json`（指向原样的插件目录）后：
  - Claude Code 和 Codex 都能从同一个目录装上，10/10 个 Skill 都被发现；
  - Codex 直接读的就是 `.claude-plugin/marketplace.json`，所以一份市场清单能同时供两个宿主用；
  - 两个宿主装好后的副本里，`--runtime-check` 都是 `ready:true`（152/152）。

## HO-01｜P0｜Claude Code 按原样装不上

- 条款：负责人通用安装要求；PRD F08“原生HTML母版与真实生产器保留”的前提是插件能被宿主装上。
- 位置：发行根只有 `plugin.json`（agent-plugins.org schema）和 `.codex-plugin/plugin.json`，没有 `.claude-plugin/plugin.json`，也没有 `.claude-plugin/marketplace.json`。
- 复现：
  ```sh
  claude plugin validate --strict --json $H/plugin
  # → "manifest": null, "contents": []   （没认出插件，0 个组件）
  claude plugin validate --json $H/plugin/skills/cross-border-commerce-creative
  # → "No manifest found in directory. Expected .claude-plugin/marketplace.json or .claude-plugin/plugin.json"
  ```
- 对照：在包外加一个 `mkt-claude/.claude-plugin/marketplace.json` 指向原样插件，再装：
  ```sh
  export CLAUDE_CONFIG_DIR=$H/cc-home
  claude plugin marketplace add $H/mkt-claude
  claude plugin install cross-border-commerce-creative@cbcc-local
  claude plugin details cross-border-commerce-creative@cbcc-local
  # → Skills (10) …全部 10 个；Always-on ~291 tok
  export CODEX_HOME=$H/cx-home
  codex plugin marketplace add $H/mkt-claude && codex plugin add cross-border-commerce-creative@cbcc-local
  codex debug prompt-input hi   # 模型可见列表里 10/10 个 skill，带 SKILL.md 路径
  ```

## HO-02｜P0｜只装 skills 目录时，构建器失效

- 位置：`skills/cross-border-commerce-creative/scripts/build-workspace.mjs:33-40`。
  - 发行根写死为 `path.resolve(HERE,'../../..')`；
  - 必须在那里同时读到 `plugin.json`、`RELEASE_INVENTORY.json`、`.codex-plugin/plugin.json`。
  - `--author-route` / `--author-read` 同样用 `../../..`（`:26-28`）。
- 现象：只把 `skills/*` 拷进 `~/.claude/skills/` 或 `~/.codex/skills/` 时（这是两种宿主都支持的通用 skill 装法）：
  - `--runtime-check` 报 ENOENT；
  - 连只读的 `--author-route` 也以退出码 2 失败。
- 复现：
  ```sh
  mkdir -p $H/skills-only/.claude/skills && cp -R $H/plugin/skills/* $H/skills-only/.claude/skills/
  cd $H/skills-only
  node .claude/skills/cross-border-commerce-creative/scripts/build-workspace.mjs --runtime-check
  # → "error": "ENOENT: … .claude/plugin.json", "ready": false
  node .claude/skills/cross-border-commerce-creative/scripts/build-workspace.mjs --author-route
  # → ENOENT: … .claude/plugin.json
  ```

## HO-03｜P1｜runtime-check 容不下多出来的文件

- 位置：`build-workspace.mjs:45-46`（遍历发行根，凡不在库存里的成员都记为 `unlisted release member`）。
- 现象：
  - 补一个 Claude 清单，判失败；
  - macOS Finder 写入的 `.DS_Store`，判失败；
  - 宿主可能写入的其他元数据，同样会判失败。
  - 一旦 `ready:false`，Skill 正文就要求走降级路线。
- 复现：
  ```sh
  cp -R $H/plugin $H/extra && mkdir -p $H/extra/.claude-plugin && echo '{"name":"cross-border-commerce-creative","version":"3.15.88"}' > $H/extra/.claude-plugin/plugin.json
  node $H/extra/skills/cross-border-commerce-creative/scripts/build-workspace.mjs --runtime-check
  # → ".claude-plugin/plugin.json": "unlisted release member", "ready": false
  cp -R $H/plugin $H/extra2 && touch $H/extra2/skills/.DS_Store
  node $H/extra2/skills/cross-border-commerce-creative/scripts/build-workspace.mjs --runtime-check
  # → "skills/.DS_Store": "unlisted release member"
  ```
- 另外，`.codex-plugin/plugin.json` 是 runtime-check 的必需项（`:39-40`），在通用发行里不应只认 Codex 的清单。

## HO-04｜P1｜Node 是硬前提

- 现象：
  - 正式构建、预检、读回、双 Excel 和 ZIP 都要靠 `node`，验收还要 `python3`。
  - 负责人这台 Mac 上 `which node` 为空；Claude Code 2.1.x 本身是原生二进制，不附带 Node。
  - 主 SKILL.md 写了没有 Node 时改走“完整母版装载”路线；按正文的写法，“取得完整模块时”才走同发行原生验收、双 Excel 和正式归档，所以降级路线下这三项都没有保障。
- 状态：缺 Node 是 CONFIRMED（本机实况）；降级路线的实际产物只读了正文（CODE_READ），没在宿主里跑过（NOT_RUN）。

## HO-05｜P2｜Codex 默认只读沙箱

- 现象：`codex debug prompt-input` 渲染出的权限说明是 `sandbox_mode is read-only`。
  - 在这种模式下，初始化项目、登记原稿、构建工作台都写不了；
  - Skill 正文和 `18-host-execution.md` 都没有告诉用户需要用 workspace-write。
- 状态：CODE_READ（权限文字已实际渲染；未在 Codex 会话里实跑写入）。

## HO-06｜待测｜“正文直接读取 0/10”

- 交接说明写的是另一个宿主（`/mnt/data`、个人 Library 一类环境）里的现象。
- 本机两个宿主都能列出 10/10 个 Skill，并给出 SKILL.md 的真实路径；但正文到底读不读得到，要在真实会话里让模型去读才能确认。
- 状态：NOT_RUN，见下方待定事项。

## 负责人决定（2026-12-14）

“只用 Claude Code”：
- Claude Code 可以开新会话实测；
- Codex 只做本地检查，不调用 OpenAI 模型。

## Claude Code 实跑 1｜加载自检（2026-12-14）

会话配置：
- 插件用原样副本，以 `--plugin-dir` 挂载；
- `--setting-sources project,local`，不读负责人的用户设置；
- `--no-session-persistence`；
- Bash 跑在沙箱里；
- 禁用 WebSearch 和 WebFetch。

会话情况：模型 claude-opus-5-5，26 轮，花费 $0.77。原始记录在 `.work/hosts/live1/run1.jsonl`。

| 检查 | 结果 | 证据 |
|---|---|---|
| 10 个 Skill 被发现 | 10/10 | 会话 init 的 skills 列表 |
| 10 个 Skill 正文读取 | 10/10 | 每个都调用了 Skill 工具，回报的首个标题与原件一致 |
| 随包参考文件读取 | 能读，但要授权 | Read 工具读插件目录被拒：“Claude requested permissions to read from …/references/18-host-execution.md, but you haven't granted it yet.” 改用单条 grep 才读到 |
| `--runtime-check` | ready:true，152/152 | 原样输出与本地一致 |

所以交接说明里的“正文直接读取 0/10”在 Claude Code 上不成立：Claude Code 能读到 10/10 个正文。

### HO-07｜P2｜Claude Code 默认读不了插件里的参考文件

- 条款：通用安装要求；主 Skill“按包内相对路径读取当前发行专业方法”。
- 现象：
  - 插件目录在当前工作区之外，Read 工具每读一个随包文件都要授权；
  - 在非交互模式（`-p`）下没人批准，读取直接被拒；
  - 多步 Bash 复合命令也会被拦下待审。
  - CBCC 正文要按需读几十份方法文件，交互模式下就是一连串授权弹窗。
- 状态：
  - CONFIRMED（`--plugin-dir` 挂载）；
  - 正式 marketplace 安装下的表现 NOT_RUN（隔离配置没有登录）。
- 可选修法：
  - 发行说明里告诉 Claude Code 用户给插件目录授予读取权限（`--add-dir`，或在 permissions 里加 Read 规则）；
  - 或者把作者读取都走 `build-workspace.mjs --author-read`，这样一次 Bash 授权就够了。

### HO-08｜P3｜cbcc-product-strategy 正文开头没有标题

- 位置：`skills/cbcc-product-strategy/SKILL.md:6`。
- 现象：frontmatter 之后先是一段没有标题的正文，一级标题 `# CBCC Product｜…` 排在后面；其余 9 个 Skill 都以一级标题开头。不影响加载。
- 状态：CONFIRMED。

## Claude Code 实跑 2｜最小 FULL 冒烟（2026-12-14，通过）

会话配置：
- 同上隔离；
- 用 `--add-dir` 授予插件目录读取权限；
- Node 在 PATH 上；
- 预算上限 $20。

任务：授权的模拟商品“Lumo 500ml 保温杯”，1 个 SKU，马来西亚 Shopee，英语，不联网，作品 2–3 件。要求用正式构建器产出 HTML、双 Excel 和 ZIP。

会话情况：
- 83 轮，10.7 分钟，花费 $3.94。原始记录在 `.work/hosts/live2/run2.jsonl`。
- 工具调用：Bash 46 次、Write 29 次、Read 5 次、Skill 1 次。

结果：
- 构建器回执：
  - `technicalClosure: accepted`
  - `professionalClosure: not_evaluated`
  - `chain_status: accepted`，findings 0
  - `archiveStatus: published`
- 产物：
  - `BUSINESS_READER_CN.html`
  - `LISTING_上架编辑工作簿.xlsx`
  - `OPERATIONS_经营测算工作簿.xlsx`
  - `lumo-full.zip`（60 个成员）
- 原稿：
  - 13 份专业原稿；
  - 3 件图形作品，各有导演稿和中英文模型稿；
  - 未知事实都标成了 UNKNOWN / HOLD，没有编造。
- 第一次 `--full --close` 失败，原因都在输入。会话自己读插件源码定位到原因，改正后通过：
  - `production_method` 写成了 `ai_generation`，应为 `ai`；
  - Listing 原稿只登记了一个章节；
  - 选片顺序与合同不一致；
  - A/B 实验没有单独登记；
  - 归档路径以 `./` 开头。

### 我在干净副本上的复测（CONFIRMED）

```sh
T=~/.local/.sys/.v2/ws/cbcc/.work/retest-lumo   # plugin/ = 仓库原样 3.15.88；project/ = 会话产出的项目副本
python3 -B $S/scripts/verify_delivery_chain.py $T/project --json-out $T/verify.json
# → exit 0；chain_status accepted；findings 0
node $S/scripts/build-workspace.mjs $T/project --full --archive $T/out/rebuild.zip --close
# → exit 0；technicalClosure accepted；professionalClosure not_evaluated；archive=published；HTML 336 KB
```

- ZIP 完整性校验通过（`testzip` 为 None）。
- 项目里的回执和 ZIP 里的回执一致，都是 accepted / not_evaluated。
- HTML 的交互（桌面、移动、复制）没有在浏览器里打开验证：NOT_RUN，本机没有无头浏览器。

### HO-09｜P3｜`--archive ./x.zip` 被判为不安全路径

- 位置：`references/file-production.mjs:1104` 的 `parts()`。路径里任何一段是 `.` 都会被拒；含 `:` 或 `\` 的也会被拒。
- 复现：
  ```sh
  cd $T/project && node $S/scripts/build-workspace.mjs . --full --archive ./dot-prefix.zip
  # → exit 1；"unsafe relative path: ./dot-prefix.zip"
  ```
- 归档失败时的状态是如实的，符合 PRD F08“归档失败时技术状态不冒称成功”：
  - `technicalClosure: pending`
  - `archiveStatus: failed`
  - `fileExportState: no_archive`
- 但项目里的 `DELIVERY_CHAIN_RECEIPT.json` 会被这次失败覆盖成 pending，而上一次成功的 `lumo-full.zip` 仍在目录里。
- 状态：CONFIRMED。

### HO-10｜P2｜报错不给合法取值，作者只能去读源码

- 现象：
  - 构建失败时，报错只给代码，例如 `selection_question_missing`、`选片与当前作品规格或参考不一致`。
  - 不说明合法取值，例如 `production_method` 应为 `ai`。
  - 会话为定位原因，用 grep、sed 读了 `file-production.mjs`、`verify_delivery_chain.py` 和 `verify_listing_work_consistency.py` 的内部实现，前后约 15 次调用。
  - 最后它直接用 Python 改了 `ASSET_MANIFEST.csv` 里的两个字段，没有走登记入口。
- 状态：
  - 现象 CONFIRMED（见 run2.jsonl）；
  - “绕过登记入口直接改清单是否应被拦下”待作者读取那一路审计结论。

### 观察｜Claude Code 的命令安全检查

4 条 Bash 被 Claude Code 拦下：
- 含大括号和引号的 heredoc；
- 带变量的 for 循环；
- 重定向到变量路径。

会话改成先写脚本文件再执行，绕过去了。这是宿主行为，不算 CBCC 缺陷；不过 CBCC 文档里的示例命令最好都用单条命令加文件输入。

## 小结（3.15.88 在 Claude Code 上）

- 装上（用 `--plugin-dir`，或者手工补一个 marketplace 清单）后能用：10/10 个正文读到，FULL 冒烟通过，产物在干净副本上复测通过。
- 不通用的地方要在升级版里改：HO-01、HO-02、HO-03、HO-07、HO-09、HO-10。
- “我自己”这一路的实测，放到升级版上做。
