# 一体包模型

> 目标：把 PRD 编译成**能一路 START 跑到系统完成的施工包**。
> 包阶段状态：`PREPARED_NOT_EXECUTED`；`CONTROL_PLANE_READY` 是 L6 达成后的状态；业务代码未实现，Acceptance 全部 `NOT_RUN`，计划、合同、验收、START/Task 上下文、状态、验证器齐全。

## 1. 包阶段 vs 施工阶段

**包阶段（本 skill）**

- PRD → 声明台账 → 有效计划（START / Task / DAG）；
- 合同（`CURRENT_SPEC` 或 `contracts/current`，按形态）；
- Acceptance / 覆盖矩阵（全部 `NOT_RUN` / `UNCOVERED`）；
- 每个 START/Task 的上下文文件；
- 状态、manifest、`START_HERE`、handoff；
- 包验证器 / START context generator / dispatch。

**施工阶段（vibe coding）**

- 写代码、跑测试、浏览器、UX/视觉、性能、A/B、部署、Release；
- 把 `NOT_RUN` 变成真实证据；
- 不要求用户在包阶段审图或做验收。

## 2. 包形态（v6 单一形态）

v6 只**生成**一种施工包：`EXECUTION/SOURCE_INDEX` → `build_plan` → `ONEPACK_PLAN` →
`build_onepack` → `construction/effective-plan.json` + `construction/starts|tasks` +
`EXECUTION/STARTS|TASKS`（执行 overlay）+ `state/STATE.json`。

历史形态只读，不迁移、不新建、不执行：

| 历史形态 | 读取方式 | 计划 |
|---|---|---|
| execution-ledger | `onepack verify/status` | `EXECUTION/STARTS.json` + `TASKS.json` |
| effective-plan(legacy) | `onepack verify/status` | `construction/effective-plan.json`（无 compiler） |
| state-tasks | `onepack verify/status` | `state/STATE.json` + `state/tasks/*.json` |

`onepack.py` 为只读取证适配这些历史形态；写/执行入口只接受 v6 编译包。

## 3. 包内必须有

```text
有效计划（START/Task/DAG）
合同（CURRENT_SPEC 或 contracts）
Acceptance / Coverage（全部 NOT_RUN/UNCOVERED）
START 上下文（每个 START 一个）
Task 上下文（每个 Task 一个）
状态/链状态/下一合法动作
运行时数据政策 / 外部 Provider 合同（有外部依赖时）
包验证器 / START context generator / dispatch
MANIFEST.*
START_HERE / PACKAGE_MANIFEST / HANDOFF
```

不要求：业务代码、真实测试、浏览器证据、UX 截图、A/B 回执、Release。那些是施工/发布阶段。

## 3.0 模型先行与反机械化门（MODEL + Anti-Mechanical）

生成包必须拒绝以下模板化产物，规则与错误码见 `references/anti-mechanical-construction.md`：

- 实体按 Task 1:1 生成、字段集合高度重复；
- API 按 Task 编号生成 `*.execute/read`，没有 `x-business-object` / `x-transaction` / `x-write-authority`；
- acceptance case 共用模板 positive，或 gate oracle 只是 `Statement <id>: ... assertions pass.`；
- Task 按固定 statement 条数切片，没有 `business_object` / `transaction_boundary` / `observable_readback`；
- UI Task 压到少量通用路由；
- gate FAIL 但 `HANDOFF.json` 的 blockers 为空或 next action 仍是 authorize。

这些是 P1，不能靠继续补 receipt 或 gate 数量绕过。

commerce/hardened 包还必须先有 `MODEL/`（objects/transactions/roles/journeys/pages/providers/ledger），由 `model_check.py` 校验；没有 MODEL 或 MODEL FAIL 时报 `MODEL_MISSING`/`MODEL_GATE_FAILED`。`model_index.py --write` 生成 `MODEL/COGNITION.json/.md`（F/R/A/S + source/index digest）；MODEL 改动未重生成即 `STALE`，旧 cognition receipt 失效。生成器只消费 MODEL 渲染，不自行决定业务对象或 Task 边界。生成包同时写 `EXECUTION/MODEL_CHECK_CONTRACT.json` 与 `EXECUTION/RUNTIME_CONTRACT.json`，绑定 `model_check.py`/`model_index.py` 及 runner/cognition/quality/team_audit/evidence_check/execution_gate/review_check/verify_work 运行时的字节哈希；`onepack verify` 对缺失或不一致报 `MODEL_CHECK_CONTRACT_MISSING`/`RUNTIME_TAMPERED`，并重算实际脚本哈希与 RUN 冻结值（`RUN_RUNTIME_CHANGED`）。任何 `AUDIT_STATUS.md`、团队 gate 或回执更新后，必须重跑 `build_manifest.py`；`HANDOFF.json` 的 blockers/next action 必须与当前 gate 一致。

## 3.1 认知门（Cognition Gate）

生成包同时产出：

```text
EXECUTION/COGNITION_CONTRACT.json   brief_version、challenge_size、pass_percent、scope、plan_digest
EXECUTION/COGNITION_RECEIPTS.json   每 START 的 challenge/attestation 回执
state/cognition/                    brief、challenge、answers（运行期）
```

`COGNITION_CONTRACT.json` 由 `build_onepack` 从计划派生，不允许包生成器自动写 F/R/A/S 业务语义。每个 START 的 brief 由计划/Task capsule/Acceptance/合同派生，是 `DERIVED_PROJECTION_NOT_SOURCE`。`onepack start`/`dispatch` 只在存在该 START 的 `RELIABLE` 回执且 `plan_digest + brief_digest` 与当前一致时放行。计划/Task 改变后旧回执失效；上下文压缩后必须重载 brief 并重签。完整机制见 `references/cognition-gate.md`。

`ONEPACK_PLAN.json` 可显式声明：

```json
"cognition_contract": {
  "enabled": true,
  "mode": "PACKAGE",
  "challenge_size": 10,
  "pass_percent": 80,
  "max_identity_misses": 1,
  "core_f_similarity": 0.6
}
```

`mode=CODE` 用于已有真实代码、需要对象级代码索引的阶段；高风险 START 在 CODE 模式没有代码索引回执时报 `COGNITION_CODE_INDEX_REQUIRED`。

## 4. 新包的最小计划：`ONEPACK_PLAN.json`

```json
{
  "schema_version": "1.0",
  "package": {"name": "demo", "version": "v0.1"},
  "starts": [
    {"start_id": "START_00", "objective": "底座", "task_ids": ["T00", "T01"],
     "depends_on": [], "regression_scope": [], "regression_na_reason": "root START",
     "integration_journeys": ["login", "bootstrap"],
     "shared_contracts": ["session"], "environments": ["local"],
     "risk": "medium", "out_of_scope": ["payments"],
     "stage_gates": ["bootstrap smoke", "auth contract"],
     "stop_boundary": "STOP after START_00"}
  ],
  "tasks": [
    {"task_id": "T00", "start_id": "START_00", "title": "Bootstrap",
     "status": "PLANNED", "source_requirements": ["REQ-1"],
     "user_jobs": ["start the app"], "observable_outcome": "app boots",
     "dependencies": [], "read_write_scope": ["src/bootstrap/", "tests/bootstrap/"],
     "write_paths": ["src/bootstrap/", "tests/bootstrap/"],
     "test_paths": ["tests/bootstrap/T00.spec.ts"],
     "acceptance_ids": ["A-T00-1"], "acceptance_invariants": ["positive", "negative"],
     "design_and_architecture_decisions": ["ADR-1"], "affected_layers": ["api", "data"],
     "external_capability_plan": "local runner", "provider_ids": [],
     "route_ids": ["/bootstrap"], "design_system_id": "DS-1",
     "tokens_ref": "CURRENT_SPEC/tokens.json", "component_refs": ["AppShell"],
     "TDD_or_equivalent_check": "RED/GREEN/REFACTOR",
     "formal_test_plan": ["tests/bootstrap/T00.spec.ts"],
     "focused_E2E_or_NA_reason": "N/A: no browser surface",
     "regression_risk": "low", "reviewer_independence": "two independent contexts",
     "environment_permission": "local", "rollback_or_recovery": "revert commit",
     "evidence_destination": "evidence/", "impact_profile": {"ui_surfaces": [], "interactive_ui_change": false,
     "visual_change": false, "critical_user_journey": false, "checkout_or_complex_form": false},
     "quality_selection": [{"technique": "API_CONTRACT", "decision": "REQUIRED",
     "reason": "bootstrap API", "trigger": null, "case_ids": ["A-T00-1"]}],
     "ux_journeys": [], "ux_decisions": [], "form_friction_contract": null,
     "depends_on": []}
  ],
  "coverage": [
    {"source_id": "REQ-1", "statement": "bootstrap", "start_id": "START_00",
     "task_id": "T00", "case_ids": ["A-T00-1"]}
  ],
  "acceptance": [
    {"acceptance_id": "A-T00-1", "task_id": "T00", "layer": "TASK_FOCUSED",
     "command": "pnpm test T00", "oracle": "bootstrap smoke",
     "required_artifacts": ["junit"]}
  ],
  "runtime_data_policy": {
    "mode": "REAL_ONLY", "runtime_mock": "FORBIDDEN",
    "demo_fallback": "FORBIDDEN", "final_commit": "NO_DEMO_RECORDS",
    "test_fixtures": "TESTS_ONLY_ISOLATED", "seed_data": "REFERENCE_ONLY",
    "external_unconfigured": "FAIL_CLOSED"
  },
  "provider_contract": [
    {"provider_id": "resend", "capability": "email",
     "development_mode": "REAL_CLIENT", "client_status": "REAL_CLIENT_IMPLEMENTED",
     "credential_source": "ABSENT", "configuration_status": "NOT_CONFIGURED",
     "production_mode": "NOT_CONFIGURED", "runtime_fallback": "FAIL_CLOSED",
     "mock_in_runtime": false, "contract_test": "tests/providers/resend.contract.test.ts",
     "task_ids": ["T00"], "probe": {"command": "pnpm probe:resend", "oracle": "accepted message id"},
     "probe_receipt": null}
  ],
  "ux_design_contract": {
    "applicability": "REQUIRED",
    "design_inputs": [{"input_id": "UX-1", "kind": "PRD_UX", "source": "PRD §3",
                        "authority": "AUTHORITATIVE", "status": "USED"}],
    "design_system": {"design_system_id": "DS-1", "tokens_ref": "CURRENT_SPEC/tokens.json",
                      "components_ref": "CURRENT_SPEC/components.json",
                      "themes": ["light"], "locales": ["zh-CN"],
                      "breakpoints": ["mobile", "desktop"], "a11y": "focus/keyboard/contrast"},
    "baseline": {"baseline_id": "DB-1", "status": "PROPOSED",
                 "source": "design pass + PRD", "review_role": "UX_DESIGN"},
    "skill_adoption": [{"candidate_id": "existing-design-system", "problem_id": "ui-foundation",
                         "source": "repo", "decision": "REUSE_EXISTING"}],
    "no_external_skill_reason": "existing design system is sufficient",
    "gaps": []
  }
}
```

`build_onepack.py` 生成（04.3/04.4/04.5 字段会进入 effective plan、TASKS/STARTS、Task/START 上下文；生成的包缺失时 `onepack verify` 报 P2/P1，不报运行 PASS）。gate 声明 `db_assertions` 时，`build_onepack` 自动追加 `db_snapshot` 必需产物；`db_snapshot.assertions[]` 必须逐条报告同一断言且为 PASS，缺条或失败即拒绝；裸字符串不算断言（无法报告状态），任何一条 FAIL 即拒绝。`build_plan` 把该要求写入计划，`build_onepack` 同步投影到 ACCEPTANCE，二者不得漂移。页面 `viewports` 可使用标签（`mobile`/`desktop`），但 axe gate 必须同时声明 `viewport_px` 映射到 `WIDTHxHEIGHT`；没有映射的标签不能签收真实扫描。`discovery`/`delta`/证据槽的字段与检查见 `references/discovery-delta-evidence.md`：两路发现来源必须不同、CHANGE 要保留五类变更、Task 必须是一个可观察结果、acceptance gate 必须有 oracle/artifacts；`evidence_check.py` 是可选施工期证据检查。

- `construction/effective-plan.json`
- `EXECUTION/STARTS.json` / `TASKS.json`（execution-ledger 兼容）
- `EXECUTION/COVERAGE.json` / `ACCEPTANCE.json`（全部 `UNCOVERED` / `NOT_RUN`）
- `EXECUTION/SEMANTIC_OWNERS.json`（commerce/hardened 包：逐 statement 的 owner Task、理由、PRD locator、独立 review；缺文件/缺条目/编造理由/收口 Task 未声明 clusters 都是 P1）
- `EXECUTION/DATA_POLICY.json`（`REAL_ONLY/STATIC_CONTENT/EXPLICIT_DEMO`；禁止 runtime mock/demo fallback）
- `EXECUTION/PROVIDER_CONTRACT.json`（每个外部 Provider 的真实 client/凭据状态/fail-closed/LIVE 槽）
- `EXECUTION/UX_CONTRACT.json` / `UI_CONSTRUCTION_POLICY.json` / `UX_GATES.json`（设计源、Token/组件/基线、外部 UI Skill 采用、G0–G12 槽）
- `EXECUTION/TEST_OWNERSHIP.json`（`rows`；共享测试唯一 canonical owner + canonical START/integration owner，或事实性 `no_shared_tests_reason`）
- `PLAN_DECISIONS.md`（agent 写；可用 `plan_decisions_path` 改名；hardened 包缺失/为空是 P2）
- `construction/starts/*.md` / `construction/tasks/*.md`
- `state/STATE.json`
- `START_HERE.md` / `PACKAGE_MANIFEST.md`
- `PACKAGE_INDEX.md` / `DOCUMENT_GRAPH.json`：阅读路径与机器文档图
- `CURRENT_SPEC/PRD_INDEX.md`（有 PRD_INDEX 时）：逐条 PRD → Task → gate 追溯
- `construction/PRD_DERIVATION.json` + `CURRENT_SPEC/PRD_DERIVATION.md`（`derivation_required`/commerce）：PRD → 行为义务 → Task/gate 的转印合同
- Task `behaviors` / `EXECUTION/TASKS.json`：每条 reviewed DER 一个行为；一行为一 gate、一测试节点、一轮 RED/GREEN/REFACTOR（见 `references/tdd-behavior.md`）
- `scripts/onepack.py`（包内自带 runner）
- `MANIFEST.sha256`

## 4.0 PRD 转印合同

`PRD_INDEX` 只负责抽取原文；`PRD_DERIVATION` 负责把叙述型 PRD 转成可施工的行为义务（DER-*）：来源句子/locator、class/type、actor/object/trigger/outcome、given/when/then、负例、readback/oracle、MODEL 引用、Task/acceptance 绑定、rationale/confidence，以及 exclusions/questions/conflicts。`derivation.py --draft` 只生成待复核草稿；`status=REVIEWED` 且 `review.verdict=PASS` 后才能编译。`derivation_required: true` 或 commerce profile 缺少 reviewed 合同是 P1；UNCLASSIFIED 句子必须被转印或显式排除。详见 `references/prd-derivation.md`。

## 4.1 文档图与追溯

`build_onepack.py` 同时生成 `PACKAGE_INDEX.md`、`CURRENT_SPEC/PRD_INDEX.md`、`DOCUMENT_GRAPH.json`、`STARTS.md`、`PACKAGE_STATUS.json`。`DOCUMENT_GRAPH.json` 的节点是文档/START/Task/gate/PRD statement，边是“原文定位、分配、验收、证据、阅读链接”；`onepack verify` 的 `document_graph` 检查节点文件、边端点、PRD locator 行号、Task 来源、gate 绑定与入口指针。PRD/TECH_DESIGN 源在包外时必须复制到 `CURRENT_SPEC/source/<kind>/` 并把 locator 改写为包内相对路径；否则 P1 `DOC_SOURCE_UNRESOLVED`/`PRD_SOURCE_MISSING`。

## 5. 命令

```bash
python3 -I checks/build_onepack.py --root . --write
python3 -I checks/build_onepack.py --root . --check
python3 -I checks/onepack.py verify --root .
python3 -I checks/onepack.py status --root .
python3 -I checks/onepack.py start START_00 --root .
python3 -I checks/onepack.py dispatch START_00 --root . --write
python3 -I checks/onepack.py doctor --root .
```

`verify` 只证明包/链可执行：

- 计划可解析，START/Task ID 唯一；
- 每个 Task 属于一个 START，依赖存在、DAG 无环；
- 每个 START/Task 有上下文文件（缺失是 P2，不是包失败）；
- Acceptance/合同/状态/manifest 存在；
- 不要求 `COVERED`、不要求 `CURRENT_SPEC`（合同可在 docs）；生成包每个 Task 至少绑定一个真实 acceptance gate；
- 包内存在 `CURRENT_SPEC/domains/*/manifest.json` 时，实时运行 `audit_domains.py --no-legacy --deep`；域门 FAIL 是 P1，WARN 是 P2。

## 6. 质量选择已编译进 Task（vibe coding 不需要读规范）

`quality_rules.py` 把 06.1/06.5/06.7 的默认选择编译进 Task：

| Task 影响 | 默认必须考虑的质量族 |
|---|---|
| `ui_surfaces` / `visual_change` | `A11Y_AUTOMATED`, `VISUAL_PROFESSIONAL_REVIEW` |
| `interactive_ui_change` | 再加 `E2E_BEHAVIOR`, `KEYBOARD_FOCUS`, `LAYOUT_GEOMETRY` |
| `critical_user_journey` | `BUSINESS_ORACLE` |
| `checkout_or_complex_form` | `FORM_FRICTION` |
| 有批准视觉基线 | `VISUAL_REGRESSION`（没有基线不默认） |
| `affected_layers` 含 api/service/domain | `API_CONTRACT` |
| 含 db/data/persistence/migration | `DB_MIGRATION`, `BUSINESS_ORACLE` |
| 含 event/async/worker/provider | `EVENTS_ASYNC`, `RECOVERY` |
| 含 concurrency/idempotency | `CONCURRENCY_IDEMPOTENCY` |
| 含 ai/model/llm | `AI_EVAL` |
| 含 security/auth/permission | `SECURITY` |
| 含 performance/slo | `PERFORMANCE` |
| 含 deploy/release/install | `PACKAGE_INSTALL` |

hardened 包的 `quality_selection` 由 agent 决定；`build_onepack` 只在 `quality_autofill: true` 或 legacy 非 hardened 包中补 `SPEC_DEFAULT`。`onepack verify` 对缺失必需族报 **P1 `TASK_MISSING_QUALITY`**；required 族不能标 `NOT_APPLICABLE`，`N/A` 必须有事实理由，`ENVIRONMENT_MISSING` 不是 N/A。Task 的 `impact_profile` 与 `ui_surfaces`/`affected_layers`/表单/UX 旅程必须一致；矛盾报 P1。legacy 包没有 `impact_profile`/`affected_layers` 时不做该检查，避免误杀。SYSTEM gate 的 `quality_selection` 与 `environment` 由项目声明，缺失报 P2（`SYSTEM_GATE_QUALITY_UNDECLARED`/`SYSTEM_GATE_ENVIRONMENT_UNDECLARED`）；不再从固定模板猜浏览器/环境。

Task 上下文（`construction/tasks/<id>.md`）不是字段摘要：它必须包含本 Task 的 **Source clauses**（PRD statement 原文与包内 locator）、**Acceptance gates**（gate id、layer、due、command、oracle、required/conditional artifacts、PRD trace）和 **Task close**（RED/GREEN/REFACTOR、证据目录、review、rollback、更新 TASKS/不越过 START handoff）。START 上下文必须链接成员 Task、integration gate、PRD 索引、计划、验收与 handoff。gate artifact 只跟随 `REQUIRED` 质量族；`CONDITIONAL` 单独列出，未触发时不压到每个 gate 上。

每个质量族同时带 Q01–Q12 维度与 V01–V16 视觉面（`quality_rules.TECH_DIMENSIONS/TECH_VISUAL_FACES`）；acceptance 用 `TASK_FOCUSED/START_INTEGRATION/STAGING_FULL/RC_INDEPENDENT/PRODUCTION_SMOKE` 与 `first_run_due` 绑定，映射见 `references/quality-and-visual.md`。`onepack` 检查 layer/due 与 metadata；仍不运行。

Task 的 E2E 所有权由 `e2e_binding` 表达（`REQUIRED_FOCUSED / DEFERRED_TO_SURFACE / NOT_APPLICABLE / ENVIRONMENT_E2E / FULL_SYSTEM / INDEPENDENT_RECHECK / PRODUCTION_SMOKE`），P0 journey 由包级 `journey_registry` 绑定 focused/full/independent/smoke owner；有浏览器用例时还必须有包级 `e2e_harness`（harness Task、runner、config、fixture namespace、browsers），并且每个 journey 必须被至少一个 Task 或部署阶段实际执行，Staging/RC 必须跑全部 P0 journey（或逐 journey 批准例外）。部署/发布由 `deployment_contract` 表达，生成对应 system gates/SYSTEM Task/证据槽；`onepack` 检查阶段完整性、同制品、RC/授权/Inventory/Provider，不执行部署。详见 `references/e2e-and-deployment-model.md`。

这仍然只是**计划**：E2E/axe/键盘/几何/视觉/Oracle 的真实运行属于 Task 施工，`onepack verify` 不执行、不冒充 PASS。

运行时数据与外部依赖是单独的合同：`runtime_data_policy` 规定交付运行时不得加载 mock/demo，测试 fixture 只在隔离测试命名空间；`provider_contract` 每个 Provider 独立声明真实 client、凭据来源、`FAIL_CLOSED`、probe/回执。无凭据时包可以完成真实可调用封装，但不能返回假成功，也不能把 live 验收写成 DONE。详见 `references/runtime-data-and-external-dependencies.md`。

UX/UI 同样是合同：`ux_design_contract` 规定设计源、设计系统/Token/组件、基线、外部 UI Skill 采用决策；没有设计输入时必须做设计 pass，不能自动生成假页面。详见 `references/ux-and-prototype.md`。

## 7. 验证拓扑：Task / START / System 三层

验证按可观察层级放置：

| 层 | 放在哪 | 典型内容 |
|---|---|---|
| Task-focused | 每个 Task 的 `quality_selection` / `formal_test_plan` | UI 的 E2E/axe/键盘/几何/视觉、API 合同、DB、事件、AI 等最小纵切 |
| START-integrated | 每个 START 的 `integration_journeys` / `required_stage_tests` | 本能力簇的组合行为；复用同一候选的 Task 证据；必要时阶段 A/B |
| System / Release | **独立的晚期 START/Task**，不是每个 Task 重复 | Fresh local/remote、Staging full E2E、独立 RC、Production smoke、迁移/恢复、跨域/安全/可观测 |

系统级门用 `system_gates` 表达，不复制任何参考包的 START 编号：

```json
"system_gates": [
  {"gate_id": "SYS_LOCAL", "title": "Fresh local/remote", "layer": "LOCAL_FRESH",
   "required_stage_tests": ["tests/e2e/fresh.spec.ts"], "required_evidence": ["trace"],
   "command": "pnpm test:e2e", "oracle": "fresh install works", "environment": "local"},
  {"gate_id": "SYS_STAGING", "title": "Staging full E2E", "layer": "STAGING_FULL",
   "required_stage_tests": ["tests/e2e/staging.spec.ts"], "required_evidence": ["trace"],
   "command": "pnpm test:e2e", "oracle": "staging journeys work", "environment": "staging"}
]
```

`build_onepack` 会生成一个独立的 `START_SYSTEM_VERIFY`（名字可改）和每个 gate 一个 SYSTEM Task，依赖领域 START 链；`onepack verify` 检查：
- SYSTEM Task 有 `acceptance_layer`、tests/acceptance；
- 系统 START 依赖领域链；
- 有 `system_gates` 但没生成 SYSTEM Task → P1；
- shape 声明 release/deployment 但没有任何系统门 → P1；
- 不要求每个领域 Task 重复 Staging/RC/Production。

## 8. 状态

- 包状态：`PREPARED_NOT_EXECUTED`；`CONTROL_PLANE_READY` 需 L6 条件；
- 业务代码：`NOT_IMPLEMENTED`；
- Acceptance：`NOT_RUN` / `UNCOVERED`；
- Release：`NO_GO` / `HOLD`；
- 授权：`AUTHORIZATION=PENDING` 只是“尚未开工”，不是包失败。

生成包的 effective-plan 形态有三层状态，职责不同：

- `construction/effective-plan.json`：编译后的计划（初始状态）；
- `EXECUTION/STARTS.json` / `EXECUTION/TASKS.json`：执行状态 overlay（START/Task 真实状态）；
- `state/STATE.json`：当前指针、下一动作与 handoff 依据。

`onepack` 读取计划后会用 execution overlay 覆盖状态；`start`/`dispatch` 只允许当前或依赖已闭合的 START，非当前 START 需 `--force` 仅作只读预览。`verify_work` 的 `--scope current` 指 `state.current_start`，不是“第一个未完成 START”；查看全系统用 `--scope all`。`onepack verify` 会拒绝 stale 指针：`current_start` 已 `CLOSED_DONE` 但仍有 next eligible，或 `current_task` 已 `DONE` 而 START 未闭合，都会报 P1，要求先推进 state/HANDOFF。

每个 START 都有 `handoff_contract`，并汇总到 `EXECUTION/START_HANDOFFS.json`：

- `close_requires`：纳入 Task 完成、integration acceptance、阶段测试/回归、START verdict、state/HANDOFF 推进；
- `entry_requires`：前置 START 已闭合 + 本 START 的用户授权；
- `next_legal_entry` / `to_start`：下一个合法入口，最后一个 START 为 `RELEASE_OR_HOLD`；
- `resume_point`：固定为 `state/STATE.json`，不另立第二真源；
- `stop_boundary` / `no_auto_advance`：完成后 STOP，不自动进入下一个 START。

`HANDOFF.json` 是机读当前交接；`HANDOFF.md` 是同一内容的视图；`EXECUTION/HANDOFF.json` 是参考包兼容视图；`EXECUTION/RUN_STATE.json` 是只读运行摘要。所有这些都从 `state/STATE.json` 派生，`onepack` 会检查 START handoff 契约、registry 覆盖和视图一致性。

## 9. 施工期协议（可选）

`execution-contract.md`、`dynamic-plan-and-ownership.md`、`ux-and-prototype.md`、`deployment-and-full-system-verification.md` 是施工/发布参考；不进入 `onepack verify`，也不要求用户做视觉/测试验收。

## 10. 旧模式

`audit_package.py` 与 `legacy_migration.py` 已删除；早期 `PACKAGE_PLAN/build_package/package_check` 也不存在。新包只走 `SOURCE_INDEX → build_plan → ONEPACK_PLAN → build_onepack → onepack verify/start/dispatch`。历史包只读，由 `onepack verify/status` 读取，不迁移、不生成草稿、不作为 v6 验收输入。

## v6
- Plan and package inputs are compiled from canonical `SOURCE_INDEX`, not separate PRD/TD ledgers.
- `EXECUTION/GATES/SPEC.json` is the G-SPEC admission gate; `legal_gate` blocks missing/stale/bypass and compares the fresh status/findings, not only the stored fields. Its material includes the plan bytes.
- `EXECUTION/ROUND_LEDGER.json` is the only round ledger; `ROUND_STATE.json` is its projection. Export reads both and refuses a newer FAIL or a final-round epoch that binds another plan.
- `state/packets/<start>.json` and `RUN_PROTOCOL.md` are part of the export control plane.
- The compiler binds `derivation_sha256`; `onepack verify` revalidates semantic promotion targets/reviews and the source-ledger identity of every present source.
- Old package shapes are read-only; v6 does not migrate or reproduce byte-identical legacy output.

## v6.2 包内新增证据文件

`build_onepack.py` 为每个新包写入：

```text
EXECUTION/EVIDENCE_V620.json      # 能力标记；旧包没有该文件
EXECUTION/TEST_HISTORY.json       # 空历史，执行期追加
EXECUTION/RUNTIME_SURFACE.json    # 默认 NOT_APPLICABLE + 理由；HTTP/API/UI 改为 REQUIRED
EXECUTION/OWNERSHIP_MATRIX.json   # 可选；plan.ownership_matrix_required=true 时强制
scripts/execution_journal.py
scripts/test_history_check.py
scripts/runtime_surface_check.py
scripts/build_receipt.py
scripts/ownership_check.py
```

`EXECUTION/RUNTIME_CONTRACT.json` 的 `files` 摘要覆盖这些运行脚本；`onepack verify` 的 `v620_evidence` 检查在标记存在时执行，缺文件按 P1 报告。`EXECUTION/` 前缀不进入 `MANIFEST.sha256` 的未列文件检查，因此执行期追加的 journal/evidence 不会让包清单漂移。包阶段允许 journal 为空；Task/START 执行后由命令自动追加。`state/RUN.json` 的 `journal_head`/`journal_seq` 只是投影，不是第二份事件源。
