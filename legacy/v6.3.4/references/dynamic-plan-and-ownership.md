# 动态计划、所有权与执行授权

> 以下机制来自施工/规格包研究；只抽取机制，不复制规模。
> 这些机制是对规范 04/05/07/09 的项目化实现，不改变规范的生命周期与证据级别。

## 0. 概念边界（先分清，避免四个词互相冒充）

| 概念 | 定义 | 边界 |
|---|---|---|
| 多 Agent | 多个可独立执行的专业角色/子 Agent，可并行或顺序 | 写者数、独立双审需单独证明 |
| 多写者 | 同一时刻写同一候选/共享资源的执行体（Agent、子 Agent、进程、人、CI） | 按并发写者计数；只读 Reviewer 不计入 |
| 双 Review | 两次真实独立审查调用/上下文、同一冻结候选、各自独立发现 | 审查范围与角色标签单独记录；同一上下文自扮无效 |
| 安全主体隔离 | 独立账号/权限域/保护域/签名/审批 | 高于“上下文独立”，只在高风险/生产/组织安全审查要求 |
| 评审轴 | `SPEC/QUALITY/UX/SECURITY` 等检查范围 | 审查次数单独记录；一个 Agent 跑两轴不构成双审 |

## 1. 两层执行：用户级 Macro START 与内部 Task

- **Macro START**：用户输入一个 `START_XX`，覆盖一组 Task；内部 Task 仍逐一 RED/GREEN/REVIEW/Commit。
- **默认一个用户回合只做一个 START**；START 收口后 STOP + handoff，用户新对话再启动下一个。
- **连续 START** 只在显式 `CHAIN-PLAN` + 预算 + 高危边界下生效；不得把“一个 START”解释成“整条链”。
- **宏开关由宿主可信会话执行**：OPEN → 本宏租约 ADMIT；最后一个 Task 通过后同锁 CLOSE + handoff；跨宏不得直接 ADMIT。
- 记录：`macro_start_id / included_task_ids / opened_by / opened_at / prior_handoff / closed_at / next_user_command`。

## 2. 原子授权、租约与失败冻结

- 每个 Task：`ADMIT`（租约）→ `RED/GREEN` → 独立 Reviewer `REVIEW_PASS` → `CLOSE`；租约最小字段 `task_id / lease_id / holder / phase / expires_at / write_scope / fencing_token / lease_store_ref / prior_pass_receipt`。只登记 `holder` 而无任务、写范围与 fencing token 的租约不可执行。
- 失败写 `REVIEW_FAIL` 并释放租约、冻结当前 Task；经独立 PCR/恢复审查后原 Task 重开新租约。
- 不得跳 Task、复用旧证据、直接改写 `STATE.json` 越权推进；租约到期/持有者失联/`fencing_token` 落后 → 拒绝写入并 STOP。
- 执行账本/证据在源码仓库外的受保护目录；哈希链只帮助发现意外变化，不等于抗同权限篡改。
- 记录：`lease / prior_pass_receipt / failure_freeze / pcr_ref / chain_ledger`。

## 3. 并行阶梯

并行阶梯按隔离条件分级：

| 层级 | 条件 | 允许 |
|---|---|---|
| `READ_ONLY_AHEAD` | 依赖已满足的其他 Task | 只读分析、测试设计；不得改主工程 |
| `CROSS_TASK_ISOLATED_WORKTREE` | 依赖满足 + 独立 worktree + 写集不相交 + 独立 DB namespace/测试资源/端口/日志 | 不同 Task 并行施工；Commit/合并回到协调器串行 |
| `TASK_SCOPED_MULTI_WRITER` | 同一 Task + 文件独占认领 + 宿主真实隔离（文件/工作树、Git index、DB namespace、测试资源、端口、会话/租约、日志七类） | 同一 Task 内不同文件并行写 |
| `SERIAL_SHARED_RESOURCES` | 共享 Schema/锁文件/迁移/生产配置、Git index/Commit、共享测试写入、合并 | 必须串行 |
| `SINGLE_WRITER_FALLBACK` | 无法证明上述隔离 | 单写者 + 多只读 Agent |

- “Coordinator claim”仅是并发登记；宿主未落实隔离时自动降级。
- **Reviewer 只读**：可并行，不列为串行共享资源；审查窗口主 Agent 暂停写候选，否则候选漂移、回执失效。
- 共享 Schema/迁移/锁文件/测试 DB/端口/设备仍按规范 04.6 串行或隔离；跨主机不得用可随意修改的 JSON 文件假装分布式 CAS。
- 写者计数单位是“并发写同一候选/共享资源的执行体”；`max_parallel_writers=1` 是保守项目默认，规范默认由隔离条件决定。

## 4. 有效计划、稳定 ID 与计划迁移

- **单一有效计划**：`effective-plan.json` 含 `plan_digest`、START/Task、`source_path/source_sha256`、`write_paths`、`test_paths`、`depends_on`、`product_status`。
- **计划迁移是正式事件**：`PLAN_MIGRATION.json` 记录 `from_plan_digest / to_plan_digest / added / modified / removed / preserved_task_ids / affected evidence / approval / rollback / migration_log`。
- **稳定 ID**：旧 Task ID 不重编号；新增义务原子分配，禁止把多个结果塞进“巨型 Task”；删除/重命名要重算消费者与旧证据。
- **迁移校验**：迁移前后 plan digest、Task 集合、依赖 DAG、写入/测试路径、语义范围 digest；中断可从 journal 恢复；已应用迁移不得静默覆盖。已冻结计划的重建必须带 `plan_migration`；`build_onepack` 拒绝无迁移的重写，`onepack` 拒绝 digest 冲突或未重绑的迁移。
- **语义基线**：核心负例/字段/页面/SDK/旅程变化必须显式更新 `semantic-invariants` 基线并复核消费者；不得为了让测试变绿自动重算。

## 5. 测试所有权与有效写范围

- **Task-owned tests**：Task 自己的测试路径，Task 可写。
- **Shared / cross-START exclusive tests**：有唯一 canonical owner；消费者只读执行，不得写；后续 canonical owner 负责真实断言与证据，并回跑消费者测试。
- **角色**：`CONSUMER_WAIT_FOR_OWNER`（本地消费者测试，等待 owner）/ `CANONICAL_WRITER`（共享测试唯一写者）；`deferred_readback_owner_start` 记录延后回读。
- **有效写范围**由计划计算：源码写路径 + 自有测试路径 + 只读共享测试；禁止目录通配。`write_paths ∩ shared_test` 必须为空；审计必须能拒绝交集（含 glob 展开/大小写/符号链接逃逸）。
- 消费者必须完成 POSITIVE / NEGATIVE / RECOVERY 三种本地证明；不能以“共享测试以后有人做”跳过本地负例。
- 所有权记录至少含 `owner_task / owner_start / owner_evidence_ref / consumer_tasks / consumer_evidence_refs / deferred_readback_owner_start`；只有“owner 已声明”而无真实断言与运行证据，不算共享测试完成。

## 6. UI 施工策略与交付交接

- **UI 施工策略文件**：`UI_CONSTRUCTION_POLICY.json` 定义 authority、页面→owner Task、必需 UI 检查、tokens、主题/变体/locale、组件复用顺序、外部 Skill 可选性、验收与“never assume PASS”。
- **外部 UI Skill 按采用链记录**：由用户或已授权 Agent 在项目级安装，并记录 `installed_by`/`authorization_ref`；仅在宿主可调用且当前 UI Task 确有价值时参考。业务权威来自 PRD；组件在包内安装/引用，运行时不拉取。
- **交付交接**：`DELIVERY_HANDOFFS.json` 把 `page/route → owner Task → UI file → authorized API/SDK → browser test` 串起来；SDK 候选需 `openapi / typed contract / generated client / consumer test`，未证明不得登记已实现。
- **视觉真源**：QA 批准的高保真按页面族/视口保存（如 Desktop1440 / Mobile390），记录 `visual_truth_id / viewport / page_family / source / digest / approved_by`；视觉真源是设计输入，运行证据需同候选截图与 Review A。
- **UI 验收**：组件复用、真实 API/SDK、角色/字段授权、正/反/恢复、浏览器 E2E、响应式、键盘/焦点、自动 a11y、locale/theme/RTL、loading/empty/error、无 demo 业务副作用。

## 7. 评审轴与宿主信任

- **评审轴与审查次数分开记录**：`SPEC_REVIEW`（需求/合同/业务语义）与 `QUALITY_REVIEW`（源码质量/静态/安全/可维护性）是检查范围；两组独立审查单独计数。规范 A/B 的角色仍是 A=产品/体验、B=工程/安全；每份回执可声明 `axes[]`；一个原生子 Agent 跑两个轴不构成双审；`SPEC/QUALITY` 轴不能替代 A/B。
- **Exact Commit**：Task 必须有精确、非空 Commit；Task Commit 与已审候选 SHA 一致。START 收口使用最终集成 Tree/Commit；不得把 Task HEAD 当 START 结项证据，也不得为凑阶段审查重复启动子 Agent。
- **宿主信任分级**：
  - 日常 Task/START：`HOST_RETURNED_RECEIPT` 即可，至少含真实 `host_call_ref`（或真实 `agent_run_id`）、`context_id`、`candidate_tree`、真实工具返回；**不要求签名**。
  - 高风险/生产/组织安全审查：才要求 `SIGNED_OR_PROTECTED_EVENT`、独立账号/保护域/审批；`SELF_REPORTED` 一律无效。
  - 无真实回执时可继续编码/测试，但对应 Task/START 结项 `HOLD`；不得用本地自签或会话 ID 伪造宿主回执。
- **START 协议**：Task 全部关闭 → 原生 START 测试/构建预检 → 阶段闭合核查 → 按风险决定 `STAGE_AB_REQUIRED` 或 `REUSE_VALID_TASK_REVIEWS` → 最终集成 Tree/Commit → finish 重新验证并关闭；单 Task 且无新增集成风险时不得强造第二组阶段双审。

**专项审查/批准单独记录**：只在风险触发时增加，记录 scope/evidence/owner/decision；不设固定 Review C/D/E，不做常设 Panel。

| 风险 | 触发 | 额外动作 | 不能替代 |
|---|---|---|---|
| 安全/AppSec | 认证、上传、支付、PII、外部集成、高危权限 | 专项审查/威胁模型/独立账号或保护域（按组织要求） | B 的基线审查、A/B、真实负例 |
| 隐私/法务 | PII、保留/删除、同意、媒体授权、合同 | 法务/隐私 Owner 批准与保留期限 | 代码 Review、A/B |
| 数据/迁移 | 不可逆迁移、回填、删除、回滚/前滚 | 数据 Owner/DBA 放行、dry-run/恢复演练 | Task 单测、A/B |
| UX/视觉专项 | 公开高 stakes 页面、复杂工作台、a11y 高风险 | 专业 UX/视觉/a11y 复核（可含真实 AT） | axe 自动结果、A/B |
| 性能/SRE | SLO、容量、降级、备份/DR | 性能/DR 专项门禁 | 单元测试、A/B |
| 供应链/发布 | SBOM、签名、provenance、同制品 | Release 门禁/独立 RC | Task DONE、CI 绿 |
| 独立 RC | 发布候选 | 独立环境/上下文复现 + 高风险抽样/全量核对 | Task A/B、Staging 自测 |
| 业务 Owner | 价格、权益、责任、退款、合同 | 业务批准 | A/B、代码 Review |

**审批 ≠ Review**：A/B 是独立发现；安全/法务/数据是批准；RC/生产是发布门禁。专项不可用 → `BLOCKED/HOLD`，不得由主 Agent 自扮。

## 8. 多轴状态与发布案例

`PACKAGE_STATUS` 不应是一个布尔值，至少分轴：

- `product_implementation`（NONE / FOUNDATION / PARTIAL / ...）
- `product_e2e`（NOT_RUN / ...）
- `verified_completed_starts` / `starts_total` / `task_total`
- `real_product_tests_run`
- `sdk_generation`（NOT_STARTED / ...）
- `provider_live_connections`（NOT_CONFIGURED / ...）
- `design_contracts`（READY_FOR_CONSTRUCTION_NOT_PRODUCT / ...）
- `active_proof_contract`
- `production`（NO_GO / ...）

**发布案例绑定**：`RELEASE_CASE_BINDINGS.json` 为具名业务案例记录 `positive / negative / recovery`、owner Task、test path、source SHA、consumer；发布门禁按案例核验，不用聚合测试替代。

## 9. 通用原则

机制按 PRD 形态与风险启用；固定数字、固定链形状、手工签字与否都不作为模板。

## 10. skill 落点

- `templates/package/EXECUTION/PLAN_MIGRATION.json`：计划迁移记录。
- `templates/package/EXECUTION/TEST_OWNERSHIP.json`：测试所有权/消费者/回读。
- `templates/package/EXECUTION/UI_CONSTRUCTION_POLICY.json`：UI 施工策略。
- `templates/package/EXECUTION/DELIVERY_HANDOFFS.json`：页面/SDK 交付交接。
- `TASKS.json` / `task-capsule.md`：`source_path/source_sha256/test_paths/product_status/execution_stage/test_ownership/review_requirements/acceptance_ids`。
- `STATE.json` / `AGENT_PROTOCOL.json`：`macro_start / lease(task_id/write_scope/fencing_token/lease_store_ref) / parallelism_ladder / review_policy / review_axes / host_trust`。
- `PACKAGE_STATUS.json`：多轴状态。
- `ux-and-prototype.md`：UI policy / delivery handoffs / visual truth。
