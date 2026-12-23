# Task Capsule — `<task_id>`

- **生命周期**：`PLANNED`
- **chain_id / start_id**：
- **shape_ref**：`SHAPE-...`（primary/secondary shape）
- **input_refs**：`INPUT-...`（PRD/原型/设计/代码/品牌/文案）
- **capability_plan_ref**：`CAP-...`（动态 Skill/组件/工具采用）
- **plan_digest / source_path / source_sha256**：计划与上游源身份；`source_path` 指向 PRD/plan，不是 capsule 自身；capsule 完整性由 `TASKS.json.capsule_sha256` 记录
- **test_paths**：本 Task 拥有的原生测试路径
- **product_status**：`NOT_STARTED / IN_PROGRESS / DEV_VERIFIED / ...`
- **execution_stage**：`CODE / STAGING / PRODUCTION`（`PRODUCTION_SMOKE` 是 ACCEPTANCE.layer，不是 Task 阶段）
- **acceptance_ids**：`A-...`（本 Task 负责的验收项）
- **design_baseline_id**：`DB-...` 或 `N/A`
- **na_register_refs**：`NA-...`（本 Task 的 N/A 项）
- **标题**：
- **source_requirements**：
- **product_discovery**（用户任务/风险/权限来源）：
- **system_discovery**：`PRESENT` / `ABSENT_GREENFIELD`；扫描范围/工具/覆盖率/盲区：
- **reconciliation**（两路差异、冲突、残留风险）：

## FRAS（认知 brief 的对象字段；借鉴 AOCI-CODE）

> 目的：Builder 在动手前先读“这个 Task 负责什么、必须一起读什么、会暴露/破坏哪些公开合同与不变量”。施工包阶段由 `onepack cognition brief` 从本 capsule/计划派生；有代码后按 `references/cognition-gate.md` 的 CODE 模式由模型读源码写对象级索引。

- **F — responsibility**：本 Task 的一个可观察结果（与 `observable_outcome` 一致，不写文件/层清单）。
- **R — read_with**：动手前必须一起读的 statement IDs、对象/状态、政策/合同、相邻 Task、测试与证据；列出 `source_locator` 或 `PRD_INDEX` ID。
- **A — public contracts**：本 Task 会新增/修改/必须保持的 API、命令、事件、页面、组件、SDK、数据库写主；标明消费者与版本。
- **S — invariants**：资金、权益、权限、租户、状态、幂等、审计等绝不能破坏的事实；每条绑定反例/账本断言。
- **receipt**：`onepack start`/`dispatch` 前必须完成 `cognition brief → challenge → attest`，回执绑定当前 `plan_digest + brief_digest`；无 `RELIABLE` 回执不执行。
- **refresh**：Task 重新切分、PRD/合同变更或上下文压缩后，先重读 brief 并重签；旧回执自动失效，不得用摘要代替。

## 来源与决策

| requirement_id | source_id | authority_digest | 陈述 | disposition |
|---|---|---|---|---|
| REQ-001 | SRC-001 | | | `保留/修复/新增/延期/退役` |

- **decisions / assumptions / open**：

| decision_id | 状态 | 内容 | blocking_scope | owner | 验证 case |
|---|---|---|---|---|---|
| DEC-001 | `DECIDED/ASSUMED/OPEN` | | | | |

- **user_jobs / observable_outcome**：
- **domain_objects / states / permissions**：
- **acceptance_invariants**（正常 / 拒绝 / 未知 / 恢复）：
- **dependencies**：
- **deferred_contract_dependencies / integration_expectations**（跨 Task 链接、消费者、到期 START）：
- **test_ownership**：`TASK_OWNED / CONSUMER_WAIT_FOR_OWNER / CANONICAL_WRITER`；canonical owner、consumer tasks、deferred readback、shared test targets
- **read_write_scope**：
- **design_and_architecture_decisions**：
- **affected_layers**：
- **external_capability_plan**（引用 `CAPABILITY_PLAN.json`；无外部资源写 `N/A` + 理由）：

## 机读 UX / 选测（必须与 `TASKS.json` 一致）

```yaml
impact_profile: {ui_surfaces: [], interactive_ui_change: false, visual_change: false, critical_user_journey: false, checkout_or_complex_form: false}
quality_selection: [{technique: "...", decision: "REQUIRED|CONDITIONAL|N/A", reason: "...", trigger: "...", case_ids: []}]
focused_e2e: {mode: "REQUIRED|N/A|DEFERRED", first_run_due: "TASK|START_CLOSE|STAGING|RC|PRODUCTION", reason: null, evidence: null, deferred_reason: null, approved_by: null, expires_at: null}
checks: [{case_id: "A-...", technique: "...", required: true}]
# 没有 profile/selection/focused_e2e/checks 不得 ADMITTED；N/A/DEFERRED 必须有事实理由与非 Builder 批准。
```

## 影响与选测

- `impact_profile`：`ui_surfaces / interactive_ui_change / visual_change / critical_user_journey / checkout_or_complex_form`
- `derived_impact`（从真实 diff 推导的路径→端/页面/API/DB/事件/AI）：

| changed_path | 影响面 | 推定技术族 | 与 Builder 声明冲突？ |
|---|---|---|---|
| | | | |

- `quality_selection`：

| technique | 判定 | 理由 / 触发条件 | 触发评估（CONDITIONAL 必填） | case_ids |
|---|---|---|---|---|
| `E2E_BEHAVIOR` | `REQUIRED/CONDITIONAL/N/A` | | | |
| `A11Y_AUTOMATED` | | | | |
| `KEYBOARD_FOCUS` | | | | |
| `LAYOUT_GEOMETRY` | | | | |
| `VISUAL_PROFESSIONAL_REVIEW` | | | | |
| `VISUAL_REGRESSION` | | | | |
| `BUSINESS_ORACLE` | | | | |
| `TOUCH_INPUT` | | | | |
| `ZOOM_REFLOW` | | | | |
| `I18N_RTL` | | | | |
| `MOTION_REDUCED` | | | | |
| `FORM_FRICTION` | | | | |
| `API_CONTRACT` | | | | |
| `DB_MIGRATION` | | | | |
| `CONCURRENCY_IDEMPOTENCY` | | | | |
| `EVENTS_ASYNC` | | | | |
| `CLI_CONTRACT` | | | | |
| `SDK_COMPAT` | | | | |
| `PACKAGE_INSTALL` | | | | |
| `DEVICE_MATRIX` / `PROTOCOL_HIL` | | | | |
| `AI_EVAL` | | | | |
| `DATA_QUALITY` / `RECONCILIATION` | | | | |
| `PERFORMANCE` / `SECURITY` / `RECOVERY` | | | | |

> 只填适用族；不适用的写 `N/A` + 事实理由并登记 `NA_REGISTER`。UI 12 族不是所有项目的默认集；纯 API/CLI/数据/设备/AI 按形态选对应族。

- **N/A 批准**（高风险项）：`approved_by / source / scope / compensation / expiry`
- `ux_journeys / ux_decisions`（引用 `templates/ux-decisions.md`）：
- `prototype_refs`（引用 `CURRENT_SPEC/prototype_refs.json`，或 `INPUTS.retention` + `PROTOTYPE_OBSERVATION`；无输入写 `NOT_TRIGGERED`）：
- `form_friction_contract`：

## UI 交付（仅 UI 形态；非 UI 写 N/A）

- **entry / return / breadcrumb**：
- **状态覆盖**：empty / loading / error / partial / conflict / denied / unknown / success
- **a11y / keyboard / focus**：
- **真实 UI→API→DB 对账**：
- **no_placeholder**：`true`（禁止假按钮、Mock 数据、静态 Toast 当完成）
- **design_baseline_id / prototype_refs / retention**：

## 业务 Oracle

| invariant_id | case_id | 权威真源 | 查询路径 | object_id | 期望后置 | correlation/idempotency |
|---|---|---|---|---|---|---|
| INV-001 | | DB/账本/事件/Provider | | | | |

## 执行

- `TDD_or_equivalent_check`：RED（命令/退出码/断言/候选/测试数据/失败类型与消息，必须是行为失败）→ GREEN（同上）→ REFACTOR（同上，或 `refactor_reason`）；非行为任务写 `EQUIVALENT_CHECK` 及理由。
- `formal_test_plan`：
- `focused_E2E_or_NA_reason`：
- `failure_class`：`CODE/ASSERTION/ENVIRONMENT/PROVIDER/SECURITY/DESIGN_CONFLICT/FLAKY/UNVERIFIED`
- `bounded_retry`：未合并候选最多 N 次；已合并失败 → 新修复 Task
- `regression_risk`：
- `reviewer_independence`（默认 A / B 两次独立子 Agent 调用；无原生子 Agent 时用不同执行上下文的独立审查调用/获授权主体；同一上下文自扮无效）：
- `review_requirements`：`review_mode / minimum_reviewers / required_roles / required_axes / fresh_specialist_required / start_review_independent / signature_required / host_receipt_kind`
- `focused_e2e`：`mode / scenario_ids / test_files / browser_projects / command / deferred_to / reason / evidence_required`
- `environment / permission`：
- `rollback_or_recovery`：
- `evidence_destination`：

## 多路工作流（无多路写 `N/A` + 事实理由）

| workstream_id | kind | owner_role | objective | write_scope / file_claims | isolation_ref | capability_plan_ref | status | returned_evidence |
|---|---|---|---|---|---|---|---|---|
| | `RECON/IMPLEMENTATION/TEST/REVIEW/INTEGRATION` | | | | | | | |

- 一个 Task 仍是一个可观察结果、一个最终候选 Tree、一个最终 Commit、一组正式 A/B；子 Agent 只返回工作流产物，不写 `STATE`/计划/账本、不自审。
- 并行写必须证明七类隔离 + 文件认领；否则单写者。`PARALLEL_RECON`/`REVIEW_PARALLEL` 只读。
- 动态 Skill/工具：每个 workstream 用 `CAPABILITY_PLAN` 记录 `缺口→候选→真实调用→产物→运行证据`；前端 UI、后端 API/DB、数据、AI、设备同链；安装/读到≠采用。

## 候选身份

- `git_tree`：
- `build_inputs_digest[]`（生成物/配置/模型/seed）：
- `runtime_file_manifest`（Runner 实际读取的文件及摘要）：
- `build_digest(tested)`：
- **声明**：仅 `git write-tree` 不足以构成候选；未跟踪/生成输入必须在 manifest 中。

## 门禁记录

| 门禁 | 状态 | run_id / evidence | 备注 |
|---|---|---|---|
| RED_VERIFIED 或 EQUIVALENT_CHECK | | | |
| 正式测试 | | | |
| Review A（host_call_ref / context_id） | | | |
| Review B（host_call_ref / context_id） | | | |
| 最终 Commit / Tree 核对 | | | |
| done_adjudication | | | |

- **candidate_tree**：
- **commit_tree**：
- **未处置 findings**：
- **声明**：未真实运行、未独立双审、Tree/构建身份不一致、未完成 adjudication，不得写 DONE。
