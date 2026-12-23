# 机读执行层合同

> **包阶段核心见 `references/package-model.md`。** 本文件是施工/执行期账本参考；包阶段门禁以 `package-model.md` 为准。

> 目标：任意 Agent 不解析长文，就能回答「包在哪、当前在哪、下一合法动作、每个 Task 怎么验收」。
> **状态真源按包形态：** execution-ledger 形态以 `EXECUTION/STATE.json` 为唯一可变状态源；生成包（effective-plan / state-tasks 形态）以 `state/STATE.json` 作当前指针，`EXECUTION/STARTS|TASKS` 作执行 overlay。其余文件是视图或派生物。
> `construction/effective-plan.json` 是编译计划，其中允许出现构建器为重建保留的执行字段（`commit_candidate`、`done_receipt`、`start_commit_*` 等），这些字段随 `state/STATE.json` 指针解释。计划需求（scope、acceptance_ids、quality_selection、review_roles）必须与原始 `ONEPACK_PLAN.json` 一致；`onepack verify` 报 `PLAN_CONTENT_DRIFT`/`TASK_PLAN_FIELD_DRIFT`。

## 0. 状态枚举映射

| 维度 | 枚举 | 规范归属 |
|---|---|---|
| START 生命周期 | `AUTHORIZED / IN_PROGRESS / CLOSED_DONE / CLOSED_CLAIMED / CLOSED_BLOCKED` | 05.1（`PLANNED` 可在链计划中存在，进入授权后 `AUTHORIZED`；`CLOSED_CLAIMED` 表示包内声明，不是证据闭合） |
| RUN 生命周期 | `ADMITTED / FROZEN / COMMITTED / CLOSED / CLOSED_CLAIMED / CLOSED_LEGACY / ABORTED` | 协调器；`CLOSED` 必须有 `closure_basis=EXECUTION_EVIDENCE` 与 START 闭合回执；`CLOSED_LEGACY` 是迁移标签 |
| Task 生命周期 | `PLANNED / READY / ADMITTED / RED_VERIFIED / EQUIVALENT_CHECK / IMPLEMENTING / TESTED_CANDIDATE / REVIEWING / REVIEW_ACCEPTED / COMMITTED / DONE` | 05.1 |
| 门禁结果 | `PASS / FAIL / BLOCKED / ENVIRONMENT_MISSING / NOT_RUN / NOT_APPLICABLE(reason)` | 07.2 |
| 证据级别 | `STATIC / SIMULATED / INTEGRATED / LIVE / UNVERIFIED` | 07.2 |
| 交付状态 | `SPECIFIED / IMPLEMENTED / DEV_VERIFIED / STAGING_VERIFIED / DEPLOYED / LIVE_VERIFIED(capability) / DISABLED_BY_DESIGN` | 07.2 |
| 新鲜度 | `CURRENT / STALE / REVERIFY_REQUIRED` | 05.5/07.4 |
| 包级状态 | `PRD_REVIEWED / SHAPE_READY / CHAIN_PLAN_DRAFTED / CONTRACTS_READY / DOMAIN_PACKS_REVIEWED / CAPSULES_READY / TASKS_READY / CONTROL_PLANE_READY / SKELETON_RUNNING / PILOT_USABLE / PACKAGE_DELIVERED` | package-contract（不是证据级别；按 L0→L8 单调推进） |

`ENTRY_GATE_PASSED` 不是 START 生命周期；它是 `STATE.current.gate = entry_gate` 的**门禁结果**。

### TDD 阶段证据

`ADMITTED → RED_VERIFIED` 记录 RED；`IMPLEMENTING` 内完成 GREEN，随后在同一状态内执行 REFACTOR；进入 `TESTED_CANDIDATE` 前必须有三阶段证据，或记录 `EQUIVALENT_CHECK` 及其理由与独立 reviewer。REFACTOR 在 GREEN 之后、同一冻结候选上执行；若重构改变源码，必须先重新 freeze 再重跑 GREEN/REFACTOR。每个阶段保留命令、退出码、具体断言、候选身份与测试数据，不能只写阶段标题。RED 必须有 `failure_type`/`failure_message`，且只有行为失败（ASSERTION/EXPECTED_FAILURE/NOT_IMPLEMENTED）算 RED；编译、外部缺包、权限、服务未启动不算。本地待实现模块缺失属于 NOT_IMPLEMENTED，外部依赖缺失记 MISSING_DEPENDENCY 并拒绝 RED。

非 legacy 包用 `onepack evidence tdd --phase red|green|refactor` 捕获真实阶段（GREEN/REFACTOR 只是 TDD 证明，不是正式验收；必须再对同一冻结候选运行 `evidence run`）：RED 在 Task ADMITTED、实现写入前运行，完整 host capture 写入 `EXECUTION/TDD_RED/` 并在 state 中绑定 digest；GREEN/REFACTOR 在 Task FROZEN 后运行，**当前工作树必须仍等于冻结候选**，测试文件字节哈希必须与 RED 一致，嵌套 RED/GREEN 必须带 invocation/命令与输出哈希/时间/cwd/候选树。正式 `evidence run` 必须在 Task 已 begin 后执行；在 Task FROZEN 时绑定冻结候选，在 Task COMMITTED/DONE 时绑定当前 HEAD tree；未 begin、ADMITTED 或 ABORTED 状态拒绝正式验收证据。`task-precommit` 在 Git commit 前运行完整 Task 门禁并写 precommit 回执；`task-commit` 消费该回执后才登记真实 commit。`task-rework` 从 FROZEN 或 COMMITTED 回到 ADMITTED 并保留 history；从 COMMITTED 返工要求 HEAD 仍等于该 Task 的 commit；ABORTED 后重新 begin 要求 HEAD 仍等于中止时的 baseline；`task-abort` 标记未提交 Task 为 ABORTED；已提交 Task 用 rework 保留 Git 历史。START close 重新核验 Task 提交链是线性的，插入的未审查 commit 不能进入集成树。`task-done` 要求 HEAD == Task commit 且候选无未提交源码。

### 执行期可选检查（不是包门禁）

- `evidence_check.py`：证据/Oracle/TDD 记录。
- `verify_work.py`：对照 coverage/acceptance/tasks/starts/evidence 输出 `CONVERGED` 或 `GAPS_FOUND`；`--write` 写 `EXECUTION/CONVERGENCE.json`，只给建议 Task，不改第二套账本。
- `review_check.py`：每 Task 的 SPEC_COMPLIANCE + CODE_QUALITY 两阶段独立回执；同候选、不同 context/run、无未关闭 CRITICAL。`--strict` 要求两阶段齐全。
- `execution_gate.py`：执行期证据一致性门禁。
  - `task --task <id>` 检查 Task DONE/COMMITTED、candidate_tree、commit_tree、evidence_refs、TDD RED/GREEN/REFACTOR（或 equivalent）、所有 acceptance gate 的 PASS/evidence/artifacts、A/B 双审同候选。A/B 回执必须有 `reviewer_role`：A=产品/UX，B=工程/安全；`SPEC_COMPLIANCE/CODE_QUALITY` 两个轴不能替代 A/B 角色；还必须带 `host_call_ref`/`agent_run_id`，否则只是自报。计划需求（acceptance_ids/quality_selection/review_roles/scope）以 `construction/effective-plan.json` 为准，`EXECUTION/TASKS.json` 只提供执行事实。Task 若改变计划/Task capsule/合同，先重跑 `cognition brief → challenge → attest`；旧回执随 brief 改变失效。
  - v5.23.2 能力决策：UI/安全/性能 Task 必须有 `capability_decision`（`applicability=REQUIRED`；host_inventory/candidates/decision/reason；ADOPTED 绑定包内 artifact，`VERIFIED_IN_RUNTIME` 绑定 case/run/evidence）；安全/性能 Task 还要有 `specialist_review_plan`（reviewer_role/checklist），reviewer_role 在计划中仅取 `SECURITY/PERFORMANCE/UX/ACCESSIBILITY`；执行期 receipt 以 `role`（缺省回退 `reviewer_role`）做精确匹配，并按计划 checklist 校验；角色同时加入 `review_roles`。`task-review` 接受上述专项角色；A/B 仍必需，专项 review 是额外轴。
  - `start --start <id>` 检查全部 included Task DONE、计划成员集与 `STARTS/TASKS` 一致、integration gate 覆盖参与者、integration evidence 的 case 必须等于 `integration_acceptance_id` 且含 `required_artifacts`、`case_run_refs` 必须解析到 PASS/同候选证据、`integrated_tree`、`start_commit_sha`/`start_commit_tree`、included_task_commits、`REUSE_VALID_TASK_REVIEWS` 的 no-new-risk/task_refs 或 `STAGE_AB_REQUIRED` 的 A/B 回执、handoff/STOP。
  - **候选与提交身份**：`candidate_tree`/`start_commit_candidate` 是内容候选（RUN manifest digest），`start_commit_tree` 是 Git tree；两者由协调器分别绑定。RUN 模型默认 `commit_scope=START`（一个 START 一个提交，所有成员 Task 共享），不再要求 START 复用 Task commit 报错；其他包可用 `start_commit_may_reuse_task_sha`。
  - `run task-done --task <id>` 是 Task DONE 的唯一合法入口：重新派生本门禁并写 `EXECUTION/GATES/TASK-<id>.json`；`run close` 重新派生 Task/START 门禁，`CLOSED` 必须 `closure_basis=EXECUTION_EVIDENCE` 且有 `EXECUTION/GATES/START-<id>.json`。`--claim-only` 只写 `CLOSED_CLAIMED`/`PACKAGE_CLAIM`，不推进 state，chain 拒绝；旧 `CLOSED` 可用 `run close --claim-only --reason ...` 标为 `CLOSED_LEGACY`/`LEGACY_CLAIM`。
  - `deployment` 检查部署阶段独立性：每个 stage 的角色名由项目声明（skill 不固定 T34/T35/T36 或任何角色名）；必须覆盖 `CONFORMANCE/ENGINEERING` 与阶段能力 `DEPLOYMENT/RELIABILITY/E2E/AUDIT/RELEASE`。RC 不得复用 Staging 的 principal/session/seed/run；Release/Production 不得复用 RC 的同类身份；所有阶段必须同一 artifact digest。
  - `--write` 把结果写入 `EXECUTION/GATES/TASK-<id>.json` / `START-<id>.json`；它是 close 前的前置门禁。
  - 结果仍是 `gate_eligible:false`/`can_close_*:false`；它证明记录一致，不证明真实进程/Reviewer 身份，最终 DONE/CLOSED 仍需宿主 Runner、Git 和独立回执。
- START 的 `regression_scope`：列出本 START 完成后必须回跑的已完成 START；包阶段只检查引用合法，执行期由协调器实际回跑。`execution_gate start` 还要求逐项 `regression_results`：`{start_id, result: PASS, evidence_refs: [...], reuse_basis?}`。`evidence_refs` 解析到 `EVIDENCE_INDEX` 的 PASS 记录且候选等于 `integrated_tree`；复用旧候选时必须写 `reuse_basis`（`reviewer`、`reason`、`accepted_candidate`）。只有“前序 START 已 CLOSED_DONE”不满足回归要求。

## 1. 状态真源（按包形态）

```json
{
  "schema_version": "1.0",
  "revision": 1,
  "as_of": "2026-11-23T00:00:00Z",
  "package": {"name": "<package>", "version": "<v0.1>", "phase": "CONTROL_PLANE_READY", "digest": "sha256:..."},
  "authorization_ref": "AUTH-001",
  "chain": {"id": "CHAIN-...", "plan_version": "v1", "plan_digest": "sha256:...", "status": "PAUSED", "stop_reason": "..."},
  "current": {"start_id": "S1", "task_id": null, "task_state": null, "gate": "entry_gate", "gate_result": "PASS"},
  "resume_point": {"last_completed_gate": "entry_gate", "first_incomplete_gate": "T-S1-000", "candidate_tree": null, "evidence_refs": []},
  "next_legal_action": {"id": "ACT-001", "type": "ASK_USER", "target": "approve_package", "preconditions": [], "command": null, "owner": "user"},
  "budget_consumed": {"starts": 1, "tasks": 0, "commits": 0, "wall_clock_days": 0},
  "blockers": [],
  "open_findings": [],
  "scope_changes": [],
  "last_writer": "...",
  "last_updated": "..."
}
```

`next_legal_action.type` 只能是：`ASK_USER / RUN_TASK / RUN_START_ENTRY / RUN_START_CLOSE / HANDOFF / STOP`。没有授权、审计失败、状态冲突时只能是 `ASK_USER` 或 `STOP`。

## 1.1 形态 / 输入 / 能力 / N/A

| 文件 | 关键字段 | 约束 |
|---|---|---|
| `SHAPE.json` | `primary_shape / secondary_shapes / absent_surfaces / surfaces / artifacts{status,reason_code,owner_task} / tests{status,runner,case_ids} / task_slicing / start_planning / release / na_register / negative_checks` | 形态由 surface 证据判定；不得默认全栈 Web；R/C/N 逐项 |
| `INPUTS.json` | `source_id / kind / source / digest / license / security / authority / can_prove / cannot_prove / extracted_artifacts / retention / observed_at` | 原型/截图/设计稿不是业务真源；`retention` 决定是否保留；外部脚本低信任 |
| `CAPABILITY_PLAN.json` | `host_inventory / gaps / candidates / selection / invocations / adoption / governance` | 安装/选择/阅读≠采用；`VERIFIED_IN_RUNTIME` 需运行证据 |
| `NA_REGISTER.md` | `item / reason_code / factual_basis / impact / compensation / approved_by / expires_at / review_b` | 环境缺失/未运行/阻断/模拟不得写成 N/A |

规则：
- `STATE.shape_digest` 必须等于 `SHAPE.json` digest；`TASKS.json` 每个 Task 引用 `shape_ref`。
- `SHAPE.tests` 中 `REQUIRED` 必须有 runner/case_ids；`N/A` 必须在 `NA_REGISTER` 有记录。
- `CAPABILITY_PLAN.adoption` 到 `ADOPTED_IN_ARTIFACT` 必须有产物路径；`VERIFIED_IN_RUNTIME` 必须有 case/candidate/run/evidence。
- 新 surface/持久化/模型/设备/数据源/迁移 → `SHAPE` 重分类 + 受影响证据 `STALE`。

## 2. `EXECUTION/AUTHORIZATION.json`

```json
{
  "authorization_id": "AUTH-001",
  "granted_by": "user",
  "granted_at": "2026-11-23T00:00:00Z",
  "source_ref": "thread/message id",
  "quote": "用户原话或工单摘要，不改写",
  "evidence_sha256": "sha256:...",
  "scope": {"starts": ["S1","S2"], "must_ids": ["REQ-..."], "exclusions": ["production_release"]},
  "budget": {"max_starts": 8, "max_tasks": 70, "max_commits": 70, "max_wall_clock_days": 21, "max_retries_per_gate": 1, "max_parallel_writers": 1},
  "high_risk": {"default": "DENY", "allowed": [], "forbidden": ["production_release","real_payment","bulk_notify","irreversible_migration","paid_provider","secret_read","external_write"]},
  "terminal": "PACKAGE_DELIVERED",
  "cross_session_continuation": false,
  "valid_until": null,
  "revoked_at": null,
  "package_digest": "sha256:...",
  "plan_digest": "sha256:..."
}
```

规则：缺失、过期、`revoked_at` 非空、`package_digest`/`plan_digest` 不匹配 → `next_legal_action = ASK_USER`；不得用聊天摘要代填。

## 3. `EXECUTION/STARTS.json`

```json
{
  "chain_id": "CHAIN-...",
  "plan_version": "v1",
  "starts": [{
    "start_id": "S1",
    "objective": "可运行骨架 + 认证/Workspace/成员",
    "task_ids": ["T-S1-000","T-S1-001","T-S1-101"],
    "depends_on": [],
    "status": "AUTHORIZED",
    "entry_gate": {"result": "PASS", "checked_at": "...", "evidence_ref": "..."},
    "exit_gate": ["所有 Task DONE", "隔离/角色测试", "handoff"],
    "integration_gate_ids": []
  }]
}
```

START 依赖用 DAG；不强制单链。`status` 与 05.1 一致。`entry_gate.result` 是门禁结果，不是生命周期。

## 4. `EXECUTION/TASKS.json`

```json
{
  "task_id": "T-S1-101",
  "start_id": "S1",
  "title": "初始化唯一 Workspace",
  "capsule_path": "docs/construction/tasks/T-S1-101.md",
  "status": "PLANNED",
  "depends_on": ["T-S1-001"],
  "roles": {"builder": "backend", "reviewer_a": "product", "reviewer_b": "engineering"},
  "source_refs": ["REQ-IAM-001"],
  "write_scopes": ["src/auth/**", "tests/auth/**"],
  "acceptance": {
    "suite_ids": ["unit","api","postgres","authz","negative"],
    "commands": ["pnpm test -- auth"],
    "oracles": ["workspace_count=1", "owner_count>=1", "audit_event_exists"],
    "required_evidence": ["junit","db_assertion","review_receipts"]
  },
  "fail_closed": ["no_negative_case","stale_source_sha","reviewer_same_profile"],
  "evidence_refs": [],
  "candidate_tree": null,
  "commit_sha": null,
  "verdicts": {},
  "done_adjudication": null,
  "history": []
}
```

规则：无 `capsule_path`、无 `acceptance.commands`、无 `oracles`、无 `required_evidence` → 不得 `ADMITTED`。`write_scopes` 与 `POLICY.protected_paths` 相交 → FAIL。Builder 与 Reviewer 角色不得相同。

## 5. `EXECUTION/COVERAGE.json`

```json
{
  "must_count": 58,
  "requirements": [{
    "source_id": "REQ-IAM-001",
    "statement": "...",
    "responsibility": "ASSIGNED",
    "delivery_status": "SPECIFIED",
    "task_id": "T-S1-101",
    "case_ids": ["CASE-REQ-IAM-001"],
    "evidence_id": null,
    "coverage": "UNCOVERED",
    "deferred_authorizer": null
  }]
}
```

- `responsibility`：`ASSIGNED / UNASSIGNED`；`UNASSIGNED` 才是无人负责。
- `delivery_status`：07.2 交付状态；`SPECIFIED` 只表示合同已写。
- `coverage`：`COVERED / PARTIAL / DEFERRED / UNCOVERED`；`UNCOVERED` 表示无有效证据，不表示无人负责。
- `coverage_gate` 要求 `source_id → task_id → case_id → evidence_id` 全链；仅 task 分配不够。

## 6. `EXECUTION/ACCEPTANCE.json`

```json
{
  "gates": [{
    "gate_id": "G-S1-AUTHZ",
    "suite_id": "authz",
    "command": "pnpm test:e2e -- authz",
    "cwd": ".",
    "env": ["DATABASE_URL=..."],
    "timeout_sec": 900,
    "pass_rule": "exit=0 && failures=0 && skipped=0 && required_tags present",
    "oracle": "跨客户 404；同租户 403；响应白名单",
    "required_tags": ["scope","negative"],
    "required_artifacts": ["junit","trace"],
    "task_ids": ["T-S1-103"]
  }]
}
```

自动套件与 A/B 独立审查、UX 专业复核分开记录；`manual_acceptance_required` 不能设为 `false` 来跳过规范要求的双审/视觉审查。

## 7. `EXECUTION/INTEGRATION_GATES.json`

```json
{
  "gates": [{
    "gate_id": "IG-S7-REBUILD",
    "kind": "intra_start_integration",
    "source_task": "T-S7-110",
    "linked_task": "T-S7-109",
    "trigger_start": "S7",
    "required_proof": ["RB-01..RB-08", "old_link_403", "no_empty_package"],
    "status": "NOT_RUN",
    "evidence_ref": null,
    "source_sha": null
  }]
}
```

只保留一处权威：若 `STARTS.json` 已有 `integration_gate_ids`，门禁详情放本文件，不重复定义阈值/证据要求。

## 8. `EXECUTION/AGENT_PROTOCOL.json`

```json
{
  "roles": ["builder","reviewer_a","reviewer_b","integrator"],
  "state_machine": [{"from":"PLANNED","event":"ready","to":"READY","required_artifacts":["capsule"],"writer":"planner","evidence":[]}],
  "write_policy": {
    "control_plane_paths": ["EXECUTION/","CURRENT_SPEC/","MANIFEST.sha256"],
    "protected_paths": ["docs/prd/","EXECUTION/AUTHORIZATION.json","EXECUTION/STATE.json","MANIFEST.sha256"],
    "denied_actions": ["production_release","real_payment","irreversible_migration","secret_read"],
    "allowed_environments": ["local-dev","local-test"],
    "requires_user_approval": ["production_release","paid_provider","external_write"],
    "secret_paths": [".env","secrets/"],
    "scope_intersection_check": true
  },
  "candidate_identity": {"formula": "git_tree + build_inputs_digest[] + runtime_file_manifest", "tool": "..."},
  "evidence_levels": ["STATIC","SIMULATED","INTEGRATED","LIVE","UNVERIFIED"],
  "retry_policy": {"max_attempts": 1, "retry_before_merge_only": true},
  "stop_conditions": ["..."],
  "source_precedence": ["user_authorization","confirmed_prd","confirmed_decisions","chain_plan","task_capsule","derived_views"]
}
```

## 9. `EXECUTION/POLICY.json`

```json
{
  "protected_paths": ["docs/prd/","EXECUTION/STATE.json","EXECUTION/AUTHORIZATION.json","MANIFEST.sha256","docs/specs/"],
  "denied_actions": ["production_release","real_payment","bulk_notify","irreversible_migration","paid_provider","secret_read","external_write"],
  "allowed_environments": ["local-dev","local-test"],
  "requires_user_approval": ["production_release","paid_provider","external_write"],
  "secret_paths": [".env","secrets/"],
  "scope_intersection_check": true
}
```

## 10. `EXECUTION/BLOCKERS.json`

```json
{
  "blockers": [{
    "id": "B-001",
    "status": "OPEN",
    "gate": "S3.upload_scan",
    "owner": "user/security",
    "decision_needed": "ClamAV 安装或接受 ENVIRONMENT_MISSING",
    "workaround": "合同测试 + SIMULATED 标记",
    "evidence": "env probe",
    "due_gate": "S3 entry"
  }]
}
```

## 11. 跨文件不变量（项目 audit 必查；当前脚本只覆盖一部分）

1. `STATE.authorization_ref` 在 `AUTHORIZATION.json` 存在且 digest 匹配。
2. `STATE.chain.status` 与链计划/授权一致；`current.start_id/task_id` 在 `STARTS/TASKS` 存在。
3. 每个 Task 的 `start_id` 有效、`capsule_path` 存在、`acceptance.commands` 非空。
4. 每个 Must 唯一、`task_id` 存在；`delivery_status >= DEV_VERIFIED` 时必须有 `evidence_id`。
5. `STARTS/TASKS/COVERAGE` 计数与 `STATE/PACKAGE_STATUS` 一致。
6. 任何 `write_scopes` 或 `test_paths` 与 `POLICY.protected_paths` 相交 → FAIL；每个 `test_path` 必须在 capsule `read_write_scope`（或显式 `write_scopes`）内，否则 Builder 无权创建自己的测试。
7. 视图文件标 `generated_from: EXECUTION/STATE.json` + `as_of`；不得各自声明当前状态。
8. `NOT_RUN/UNCOVERED/SIMULATED/STATIC` 不得计为 PASS。
9. 没有授权/审计失败/状态冲突 → 不得 `RUN_TASK`/`RUN_START_*`。包阶段可以是 `HANDOFF`（继续造包）或 `ASK_USER`（业务裁决）；施工阶段只能是 `ASK_USER`/`STOP`。`BLOCKERS.json` 的 OPEN blocker 必须出现在 `STATE.blockers` 和 `HANDOFF.blockers`；`due_gate=ADMITTED` 的 OPEN blocker 存在时不得 `RUN_TASK`。
10. `STATE.shape_digest` = `SHAPE.json` digest；`TASKS.json` 的 `shape_ref` 有效。
11. `SHAPE.artifacts/tests` 的 `REQUIRED` 有 owner/runner/case_ids；`N/A` 在 `NA_REGISTER` 有事实理由 + 批准。
12. `N/A` 的 `reason_code` 不得是 `ENVIRONMENT_MISSING/NOT_RUN/BLOCKED/DEFERRED/SIMULATED/UNVERIFIED`。
13. `CAPABILITY_PLAN` 的 `ADOPTED_IN_ARTIFACT` 有产物路径，`VERIFIED_IN_RUNTIME` 有 case/candidate/run/evidence；安装/选择/阅读不得标 adopted。
14. Task/START 计数与 `SHAPE.start_planning.budget` 一致；不得用固定 START/Task 数量作为合同默认。
15. 错误形态的产物/测试（如纯前端带服务端 SQL、CLI 带浏览器视觉、AI 无 eval、IoT 无设备矩阵）必须被 audit 拒绝。
16. `source_path` 指向上游 PRD/plan，不得等于 `capsule_path`；`source_sha256` 是 `source_path` 的哈希，capsule 自身哈希只写 `TASKS.json.capsule_sha256`。文件不能包含自己的哈希。
17. `DOMAIN_GATE.checked_digest` 与 `DOMAIN_LINT.checked_digest` 必须等于当前包 digest；`update_status.py --check` 对过期门禁必须 FAIL，不得沿用旧 PASS。
18. `MANIFEST.sha256` 只覆盖不可变快照（PRD/合同/文档/源码/锁文件），不得包含 `EXECUTION/` 或 `docs/states/` 等可变账本；`AUTHORIZATION/HANDOFF/CAPABILITY_PLAN/TEST_OWNERSHIP` 变更不得使 manifest 失效。
19. `CONTROL_PLANE_READY` 是 L6，位于 `CONTRACTS_READY/CAPSULES_READY/TASKS_READY` 之后；`--mode preflight` 必须对 `PLANNED` Task 也做结构检查。

## 12. audit 模式

静态门禁统一走 `onepack.py verify`（source/draft/G-SPEC/round/audit/evidence/state），不再维护 `audit_package.py` 的 15 个模式。历史包只读。

**当前参考脚本只实现其中一部分**，且输出 `audit_class: LINT_ONLY`、`can_close_*: false`；实际覆盖与未实现项以 `package-audit.md` 为准。

## 13. 边界与限制

机读执行层只描述状态、合同与视图；执行证据必须来自子进程、浏览器、数据库与独立审查。Runner、独立双审、Commit 由施工环境提供。`STATE.json` 模板明确标注 `NOT execution evidence`。

### 信任边界

协调器能拒绝不一致、漂移与未绑定证据，但不能证明“有写权限的作者没有同时改写 plan/state/TDD/REVIEW 并重算摘要”。需要对抗性写入保证时，宿主必须提供外部根：签名/受保护的 plan digest、不可回滚的 Git ref、append-only receipt 或独立 Runner；否则应把本 skill 视为一致性控制面，而不是密码学证据系统。

## 14. v5.20.0 执行闭合补充

- **提交尝试链**：`TASK_RUNS` 保存不可变 `chain_anchor` 与首次准入的 `admission_baseline`；`run close` 从 anchor 推导真实祖先路径，并逐个核对 Task 的 COMMITTED 历史尝试（SHA/tree/A-B review/precommit digest）。合法提交后返工产生的新 commit 进入尝试链，插入的未授权 commit 仍返回 `TASK_CHAIN_EXTRA_ANCESTOR`。
- **前提交回执消费**：`task-commit` 重新读取 `EXECUTION/GATES/TASK-<id>-PRECOMMIT.json`，核对文件哈希、`receipt_digest`、candidate/evidence/review/changed_paths 与 PASS gate；删除或改写回执返回 `TASK_PRECOMMIT_RECEIPT_MISSING`/`TAMPERED`/`MISMATCH`。
- **严格产物**：HOST_VERIFIED 证据的每个产物行必须有 `path/exists/sha256/bytes`；`junit` 必须是可解析的 JUnit XML 或带 command/exit_code 的结构化运行 payload，`business_oracle` 必须有 object_id/postcondition/readback，其他报告不得是自由文本占位。`host_evidence` 记录 `preexisting`/`changed_by_run`，严格门拒绝命令前已存在且本次未改写的产物；E2E 用真实测试命令内的 wrapper 写产物。格式/来源检查不等于业务语义证明。
- **候选身份**：文件 mode、软链接目标、重命名两侧、build_inputs 与 runtime_actual 进入 `candidate_content_digest`；commit 对每个冻结行校验 Git blob 与 `ls-tree` mode（含 `120000`）。
- **返工/阶段恢复**：stage review 走授权与链准入；允许 REJECT 后修复重审，旧 REJECT 标记 `superseded_by`，未重审不得 close；`stage_review_mode=RISK_DERIVED` 按 Task 质量族/影响层/权限选择 A/B。
- **状态事务**：`evidence run/tdd` 与 Coordinator 共用 `state/COORDINATOR.lock`；`task-review` 预览不写回执；`task-commit`/`task-done` 支持幂等重试；`state/TXN.json` 记录 commit/done 的多文件写入，下一次 Coordinator 动作回滚未完成事务（这是进程级恢复，不替代数据库级事务）。
- **发布/变更检查**：OnePack 与 `release_check` 统一发现 `deployment_contract.release.record_path`、`EXECUTION/RELEASE.json`、`evidence/RELEASE.json`、`evidence/G-RELEASE/RELEASE.json` 并检测冲突；有效 GO 记录返回 `RECORDED`，不签发真实发布 GO。`changes_check` 用 capability+requirement 定位 verification 行，跨域同名需求必须分别举证，归档写入失败回滚。
- **仍未闭环**：通用脚本不能自动证明任意业务测试断言真的覆盖 PRD 不变量；`reviewer/context_id/host_call_ref` 仍是调用者声明文本；真实 Reviewer/部署/Provider 需要宿主执行。对抗性写入、跨 START 事务、并发故障注入仍需外部信任根或独立 Runner。

### v5.21.0 集中复审补充

- `artifact_check` 的语义加强：JUnit 以实际 testcase 计数；business_oracle 拒绝失败 postcondition/全 false readback；security/axe 拒绝未解决高危；contract 报告必须有合同内容与 command；zip/png/jpg 校验 magic。格式合格仍不等于业务正确。
- `verify_work` 的 START_INTEGRATION 兼容 host `artifacts:[{"path":...}]` 行，不再把 dict 放入 set；这修复证据消费格式，不改变 STATIC/LINT_ONLY 声明。
- `changes_check` 对 `TASK-*`/`EV-*` 引用解析真实 TASKS/EVIDENCE：Task 必须 DONE/COMMITTED，Evidence 必须 PASS，二者 Task 必须一致；不可解析的 ID 在 verify/archive 中失败。
- stage review 在真实 tree 变化时归档旧 A/B 回执并允许新 tree 重审；`run task-reopen` 仅允许 HEAD==commit 的最后一个 DONE Task 回到 ADMITTED，历史 DONE 尝试进入 close 的 attempt 链。
- close 在复用 Task 评审且成员含风险质量族/影响层/权限时要求 `no_new_stage_risk_reason`；没有理由返回 `STAGE_REUSE_REASON_REQUIRED`。
- `task-begin`/`task-rework` 的 TASK_RUN/TASKS/STATE 主写入使用 `atomic_many`；evidence/coverage/handoff/CLOSE 的全账本事务仍未闭环。

### v5.22.0 host review receipt

`run task-review --invoke-reviewer "<cmd>"` 执行真实 Reviewer 命令并捕获 invocation/cwd/exit/stdout/stderr 哈希；命令 stdout 必须是 JSON（reviewer/role/verdict/summary/context_id/host_call_ref/candidate_digest/findings）。回执写入 `EXECUTION/REVIEW_CALLS/`，review 绑定 `host_receipt_path`/`host_receipt_digest`/`host_receipt_sha256`。Task `review_mode: HOST_CALL_REQUIRED` 时 gate 要求 A/B 都有匹配回执。它是宿主执行事实，不是独立身份或密码学证明。

### v5.24.0 TASK_PARALLEL

`ONEPACK_PLAN.json` 可选声明：

```json
"parallel_groups": [{
  "group_id": "PG-S1-01", "start_id": "S1",
  "task_ids": ["T-S1-011", "T-S1-012"],
  "order": ["T-S1-011", "T-S1-012"],
  "base": "START_ENTRY", "integration": "SERIAL_REPLAY"
}]
```

**准入**（`run group-open`）
- 成员属于同一 START，至少两个；`order` 必须等于该 START 任务顺序中这些成员的前后顺序；组内不得互相依赖；外部依赖在 group-open 时必须 DONE。
- group-open 时该 START 及其他 START 不得存在 `ADMITTED/FROZEN/COMMITTED` 的 Task run；`base` 只支持 `START_ENTRY`，`integration` 只支持 `SERIAL_REPLAY`。
- 组的 `chain_anchor` 复用该 START 已有 Task run 的 anchor；没有则使用组基线。这样串行 Task 已完成后再开组仍能按线性链闭合。
- `write_paths + test_paths` 两两不相交。并行组接受字面路径或目录前缀；任一侧含 glob 直接拒绝（保守，先保证不误合并）。
- 每个成员一个独立 Git worktree：绝对路径、互不相同、不在包根内、worktree 根即包根、HEAD 等于组基线、除 mutable 路径外干净；`ONEPACK_PLAN.json`/`effective-plan.json`/`AUTHORIZATION.json`/`ACCEPTANCE.json` 摘要必须与协调器一致。
- 每个成员声明 `database_namespace / ports / log_dir / test_resources`；共享任一值即拒绝。
- 授权预算 `max_parallel_writers >= 成员数`；同一时刻只允许一个活跃组和一个活跃 START。
- 组账本写入 `state/RUN_GROUPS/<group_id>.json`；租约（lease_id/fencing_token/base_commit/chain_anchor）写入每个 worker 的 `state/GROUP_LEASES/<task>.json`。

**Worker**（在自己的 worktree 内）
- `run task-begin --task T --group G --lease <fencing_token>` → `task-freeze` → `evidence tdd/run` → `task-review`（A/B）→ `task-precommit`。
- `run task-export --task T --out <bundle.json>` 生成冻结包：Task run、证据行、Review 回执、TDD 记录、precommit 回执、候选 manifest、产物 sha256、租约与组身份。
- Worker 不提交；worker 账本只是回执。

**Coordinator**
- `run group-import --group G --task T --bundle <bundle>`：重算 bundle 摘要与候选内容摘要；校验候选 `head` 等于组基线；校验 A/B、checklist、证据/Review/precommit 绑定；ACCEPTANCE 门必须 PASS 且 `evidence_id` 指向已导入证据，COVERAGE 行必须 COVERED。任何不一致拒绝。
- `run group-integrate --group G --task T`：按 `order` 串行；用 worker 冻结差异生成 patch，应用后逐路径校验 blob/mode 等于冻结候选；通过 Task gate 后在协调器创建线性提交；记录 `integration.parent`/`order_index`。不带 `--write` 时只做 patch 检查并返回 `PREVIEW`，不移动 Git。
- `run group-verify --group G` 结果为 FAIL 时命令返回非零；`run close` 要求该 START 的所有组已 CLOSED，且每个组的 `close_head` 都是当前 HEAD 的祖先（组后仍可有已审查的串行 Task 提交）。
- `run task-done --task T`：沿用现有 DONE 门禁。
- `run group-verify --group G`：在最终树重跑每个成员的 acceptance 命令，写 `EXECUTION/POST_MERGE.json`。
- `run group-close --group G`：全部成员 DONE 且 post-merge PASS 才关闭；之后现有 `run close` 用线性 Task 提交链闭合 START。

**身份与信任**
- 组员的 `chain_anchor` 复用该 START 已有 Task run 的 anchor；没有既有 run 时等于组基线。START close 对组员使用 `integration.parent` 校验基线链，不使用 worker 的 `admission_baseline`。
- Worker 记录是不可信输入；协调器导入时重算并拒绝漂移。隔离是宿主声明加本地可查事实（worktree/写集/端口/日志），不是 OS 级沙箱。
- 非目标：同一候选多写者、merge commit/DAG、组内依赖、glob 写集、跨主机租约、自动创建 worktree。

## v6
- `TASK_RUN` carries `epoch` and `attempts[]`; abort marks the open attempt ABORTED, begin keeps the epoch, reopen increments round/attempt.
- `max_attempts`/`max_task_attempts` cap retries; `ROUND_POLICY.max_role_wait_seconds` caps audit waits.
- Evidence records carry `plan_digest`, `spec_digest` and `evidence_origin`; release accepts only `PRODUCT`.
- `PLAN_MIGRATION replay` is a precondition of start when required; `EXECUTION/REPLAY.json` is the only replay receipt.

## v6.2 执行证据平面（加法）

新生成包带 `EXECUTION/EVIDENCE_V620.json` 标记；旧包无标记时保持只读兼容，不强制迁移。

- **事件账本**：`EXECUTION/JOURNAL.jsonl` 每行一个完整事件，`seq`/`event_id`/`prev_event_digest`/`event_digest` 成链。`onepack run ... --write`、`evidence run/tdd/tdd-suite --write` 成功后追加事件；已写入行不改写，纠正用新事件。`state/RUN.json` 或 `EXECUTION/STATE.json` 只保存 `journal_head`/`journal_seq` 投影。断尾先 `recover`（原文件备份到 `journal-recovery-*.jsonl`）；账本损坏时拒绝继续追加。
- **测试身份历史**：`EXECUTION/TEST_HISTORY.json` 在 Task/START 接受测试时写入；`test_history_check.py` 校验 Git 跟踪、文件/夹具/helper 摘要、测试节点。默认 `EXACT`；显式 `APPEND_ONLY` 时 Python 用 AST 证明旧函数体原样保留、只允许追加 `test_*`，其他语言用字节前缀守卫并仍需真实收集报告与 review。Release 用 `final` 校验同一测试身份。
- **运行时表面**：`EXECUTION/RUNTIME_SURFACE.json` 只运行项目声明的 `inventory_command`，读取实际进程的 `identity/routes/openapi`；与 OpenAPI/声明路由双向比较，拒绝隐藏、重复、空 methods、未登记非业务路由与身份过期。非 HTTP/API/UI 形态写 `NOT_APPLICABLE` + 事实理由。
- **构建回执**：`build_receipt.py` 真实执行构建/类型/lint 命令，把 `commit/tree/exit_code/artifacts/locks` 写入 `EXECUTION/BUILD_RECEIPT.json`；`onepack verify` 拒绝与当前 HEAD 不一致或非零退出的回执。
- **归属矩阵**：`EXECUTION/OWNERSHIP_MATRIX.json` 为可选合同；存在时每个 `API|PAGE|ROUTE|OBJECT|PROVIDER` 必须有唯一 `id`、计划内 `owner_task` 与已登记 `acceptance_id`。`ownership_check.py --require` 供 hardened/commerce 发布门禁使用；`EVIDENCE_V620.ownership=REQUIRED` 时 `onepack verify` 同样强制。

这些检查证明“宿主实际执行过、身份与当前候选/提交一致、历史未被静默改写”；它们不证明业务正确、Reviewer 独立或产物已部署。没有外部信任根时，有写权限的作者仍可重写全部本地证据。
