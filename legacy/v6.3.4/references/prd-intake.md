# PRD 准入与完整覆盖（从 PRD 到一体包）

> 规范 01 / 02 / 04 / 09。**PRD 是业务权威；skill 不是 PRD 解析器，也不会自动补全未写的业务事实。**
> 目标：让 Agent 在生成包之前完成一次可审的 **PRD Intake**，避免“读了标题就开始建包”。

## 1. 什么时候做

- 收到 PRD/需求包后，先做 PRD Intake；未完成不得生成 `CHAIN-PLAN`、Task/START 或业务代码。
- PRD 版本变化、附件变化、关键决策变化 → 重新 Intake；旧覆盖/证据标 `STALE`。
- 多来源（PRD、访谈、设计稿、旧系统）冲突 → `CONFLICTS.md`；不得静默选边。

## 2. 输入与身份

- PRD 文件清单、版本、行数、sha256、附件/链接、语言、许可/保密。
- HTML/Figma/截图附件的 `retention=RETAINED/NOT_RETAINED/EXTERNAL_REF/NOT_PROVIDED`；不保留时记 digest/observed_at，不复制源文件。
- 业务 owner、决策人、开放问题 owner。
- 缺失/不可读/冲突的输入：记录 `ABSENT/UNKNOWN`，不得用常识补成事实。

## 3. 声明台账（每条都有 ID）

逐条提取，不允许只写摘要：

| 字段 | 说明 |
|---|---|
| `statement_id` | 稳定 ID，如 `REQ-IAM-001` / `NG-001` / `OPEN-001` |
| `class` | `MUST / SHOULD / COULD / NON_GOAL / OPEN / ASSUMPTION / DECISION` |
| `text` | 贴近原文的陈述，不改变业务承诺 |
| `source_locator` | 章节/页码/行号/附件 |
| `user_job` | 谁在什么场景想完成什么 |
| `invariant` | 必须始终成立的事实 |
| `surface/command` | UI/API/CLI/事件/设备/数据 |
| `auth/data/event` | 权限、数据对象、事件/异步 |
| `observable` | 可观察后置 |
| `task_id / case_ids` | 后续覆盖，Intake 阶段可为空但必须显式 `UNASSIGNED` |
| `coverage` | `COVERED/PARTIAL/DEFERRED/UNCOVERED`；Intake 阶段通常 `UNCOVERED` |

## 4. 维度清单（逐项判 R/C/N）

- 角色/用户/外部系统；非目标与明确不做。
- 业务对象、生命周期/状态机、权限/对象级授权。
- 输入/输出、数据/持久化、迁移/保留/删除、备份恢复。
- 事件/异步/任务/幂等/重试/死信。
- 第三方/Provider/支付/邮件/存储/设备。
- NFR：安全/隐私/合规/性能/容量/可用性/可观测/成本。
- UX/设计方向/多端/i18n/a11y/内容。
- 运营/发布/回滚/退役。
- 每一项写 `REQUIRED / CONDITIONAL / N/A` + 事实理由；N/A 不能替代 `ENVIRONMENT_MISSING / NOT_RUN / BLOCKED`。

## 5. 冲突、开放问题与假设

- 影响资金、权限、不可逆操作、法律/合同义务的 `OPEN` 阻断 Task `ADMITTED`；必须由 user/owner 裁决。
- `ASSUMED` 必须写假设、影响、验证 case、Review 触发条件；不得把假设写成已确认。
- PRD 未写的字段不得由 Agent 编造；写 `OPEN` 或 `GAP`。

## 6. 覆盖门禁（生成包之前）

- 每个 `MUST` 至少有 `source_id → task_id → case_id`；没有则 `ASSIGNED` 但 `UNCOVERED`，不得称覆盖完成。
- `SHOULD/COULD` 有纳入/延后/拒绝的决定与 owner；不得静默丢弃。
- `NON_GOAL` 明确列出；`OPEN` 有 owner/到期；`UNCLASSIFIED=0`。
- `must_count` 与 PRD 的 Must 总数一致；重复/悬空 ID 为 P0。
- 每个关键 user_job/不变量至少映射一个可观察 oracle；无 oracle 不得进入 Task。

## 7. 独立复核

- PRD Intake 完成后，至少一次独立需求复核（Review B/独立子 Agent）：核对原文、遗漏、冲突、不可测陈述、过度推断。
- 只有 `PASS` 或带明确 `OPEN` 的 `PASS_WITH_LIMITATIONS` 才能进入 `CHAIN-PLAN`；未复核只能 `DRAFT/ASK_USER`。
- 设计稿/原型不能替代 PRD 业务事实；用户研究不能替代已确认业务规则。
- 临时 HTML/原型不默认进包：`NOT_RETAINED` 时只做 `PROTOTYPE_OBSERVATION`（digest/observed_at/coverage），不把观察写成合同；`PROTOTYPE_ONLY` 进 `OPEN/DECISIONS`，`PRD_ONLY` 独立设计。

## 8. 输出

1. `docs/00_项目真源.md` 的 PRD Intake 段与声明台账；
2. `EXECUTION/COVERAGE.json`（Intake 阶段可全 `UNCOVERED`，但必须全归属）；
3. `EXECUTION/SHAPE.json`（由 surface 证据分类，不默认全栈）；
4. `DECISIONS.md` / `OPEN_QUESTIONS.md` / `CONFLICTS.md`；
5. `CHAIN-PLAN` 与 Task/START 草案；
6. `build_source_index.py --check` 与 `onepack.py verify` 的 STATIC 结果。

**结论**：skill 能保证“按这套合同完整走”；不能保证“Agent 自动理解任意 PRD”。语义完整性由 Agent 的原文提取 + 独立复核 + 覆盖门禁共同证明，不由模板本身证明。


> v3.4.1 起，生成包的 `onepack verify` 把本台账纳入包门禁：章节未 READ/EXTRACTED/REVIEWED、`processed_ranges` 有空洞、MUST 未绑定 Task/case、coverage 总数不一致、或缺少独立 review 回执，都会 P0/P1 失败。legacy 形态不追溯。

## 9. 大 PRD（数万到数十万字）的分层解析协议

**不要**把整份 PRD 一次塞进上下文后用摘要代替原文。必须先建索引，再分块读取，最后用台账证明覆盖。

### 9.1 先建章节地图

读取 PRD 的标题层级/目录/表格/附录/附件，生成 `EXECUTION/PRD_INDEX.json` 的 `sections[]`：

- `section_id / title / start_line / end_line / digest / status`
- `status` 只能 `UNREAD / READ / EXTRACTED / REVIEWED / NON_GOAL / NA`
- 每个章节都必须有归属；不存在“没读但默认不重要”。
- 附录、术语表、状态码表、权限表、验收样例、变更记录也是章节，不得跳过。

### 9.2 分块读取（chunk ledger）

- 按章节或 20–60k 字符分块，允许 10–20% 重叠；每个 chunk 记录 `section_ids / start_line / end_line / digest`。
- 每读完一块，立即把原子声明写入 `statements[]`，并更新章节 `status` 与 `processed_ranges`。
- 长表格按行/组读取；不得只读表头。
- 任何 `UNREAD` 章节存在 → 不得生成 `CHAIN-PLAN`。
- 分块只是上下文策略，不是省略依据；`source_locator` 必须能回到原文行。

### 9.3 两遍提取

1. **宏结构**：目标、角色、领域、对象、生命周期、权限、数据、事件、集成、NFR、UX、法律、运营、非目标、开放问题。
2. **微声明**：逐条抽取 MUST/SHOULD/COULD/NON_GOAL/OPEN/ASSUMPTION/DECISION；保留原文位置和否定/条件/例外。
3. **归并**：重复声明合并到稳定 ID；冲突写 `CONFLICTS`；不得为了减少条目丢掉“同义但条件不同”的 Must。

### 9.4 大 PRD 覆盖门禁

`PRD_INDEX.coverage` 必须满足：

- `must_total == must_assigned == must_with_case`（进入 CHAIN-PLAN 前）
- `should_total == should_disposition`（纳入/延后/拒绝都有 owner）
- `unclassified == 0`，`orphan == 0`
- 所有 `sections[].status != UNREAD`
- `processed_ranges` 覆盖全部章节；允许重叠，不允许空洞
- 每个 MUST 的 `source_locator` 可回查，非摘要代替

### 9.5 声明定位与表格完整性（机器可校验）

- `source_locator` 不得落在 Markdown 表格分隔行（`|---|`）；表行应指向数据行。提取后做相似度检查：statement 文本与所引行/下一行的匹配度，下一行显著更高时修正。
- 表格必须保留列语义，不能把“角色/写主/正式操作/异常恢复/数据真源”等列压成一段散文；至少每个数据行一个 statement，或按列组合并但保留全部列值。
- 同一行同文不得同时标 MUST 和 NON_GOAL/COULD/SHOULD/DECISION；保留一个权威 class，其余删除或写 alias。
- `case_ids` 全局唯一；不要用同一个 case ID 绑定多个不同 statement。
- 提取完成后冻结 `PRD_INDEX`（记录 digest），再生成 per-domain input；冻结后重编号视为计划变更，需 alias map 与 `PLAN_MIGRATION.json`。

### 9.5.1 独立复核（按块）

- 至少一名独立 reviewer 对 100% MUST 做原文抽样/逐条核对；对非 MUST 按风险抽样。
- 大型 PRD 可按章节分派多个独立 review 上下文，但主 Agent 必须汇总为一份 `review` 记录；不得用“多个摘要”替代同一份覆盖台账。
- `review.verdict` 为 `PASS / PASS_WITH_LIMITATIONS / REJECT`；未复核不得进入 CHAIN-PLAN。

### 9.6 与包生成的关系

`PRD_INDEX` 是 PRD 到包的中间真源：

`PRD 原文 → sections/statements → dimensions/coverage → SHAPE → CURRENT_SPEC → CHAIN-PLAN → TASKS/COVERAGE → 包审计`

`build_source_index.py --check` 与 `onepack.py verify` 只能检查结构/覆盖声明；**语义是否完整仍由 Agent 的原文抽取和独立复核负责**。

`build_prd_index`（当前 `block_parser` 1.3）冻结的 `blocks[]` 是机器真源，块与 statement 的 ID 只由章节、出现次序与文本决定，原文平移不改变既有分派：`build_plan` / `build_onepack` / `onepack` 会按 `block_parser` 从 PRD 源重新推导并逐块比对（`PRD_BLOCK_SOURCE_MISMATCH`），并复核块的 `text`/`text_truncated`/`source_locator`。评审只能通过 `assignments.exclusions` 把块标为 `EXCLUDED`（MUST/SHOULD/COULD 需 owner + decision），不能先裁剪台账再编译；把 `schema_version` 改成 1.0 不能关闭校验（`PRD_INDEX_VERSION`）；非 legacy 包的源文件必须在包根内（`PRD_SOURCE_OUTSIDE`）。每个 statement 恰好对应一个块（`PRD_BLOCK_ONE_TO_ONE`）；`processed_ranges` 的 `digest`/`section_ids` 由门禁重算（`PRD_PROCESSED_RANGE_MISMATCH`）。没有业务声明时用 `empty_review` 记录 owner/reason；它是 intake 记录，该 PRD 仍不可执行（`build_plan`/`onepack` 要求至少一个业务 statement）。

## v6
- The canonical index is `EXECUTION/SOURCE_INDEX/<source_id>.json`; `PRD_INDEX` is an in-memory/derived view only.
- A source round is admitted only by `intake_rounds.py` with independent `INTAKE_REVIEWS` bound to the index content digest.
- PDF/DOC/DOCX/HTML/XLSX must go through a conversion receipt; direct reads are rejected.
- `SOURCE_REGISTRY` v6 records current_round, source authority/version/retention and conflicts; OPEN conflicts block admission.
