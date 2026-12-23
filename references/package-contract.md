# 一体开发包 / 施工包合同（默认结构，随 PRD 调整）

> **核心包模型已收窄为 `references/package-model.md`**：`ONEPACK_PLAN → build_onepack → onepack verify/start/dispatch`。本文件是旧全量结构/阶段参考；包阶段以 `package-model.md` 为准，施工/发布阶段才使用本文件。

> **施工包 ≠ 已完成应用。** 施工包是一份**任何 vibe coding Agent 都能接手继续施工的自包含包**：真源、机读合同、Task/START 账本、验收与证据、可运行骨架、授权与交接。最终应用由连续 START 链产出。
>
> 这是默认结构，不是项目需求。项目「做什么」以 PRD 为唯一权威；结构可按技术栈调整，但 §包级状态、§单一状态源、§机读执行层、§coverage_gate 不得削弱。

## 包级状态（不是 07.2 证据级别）

状态按 L0→L8 单调推进，不能把后面的标签贴到前面的产物上：

| 状态 | 含义 | 允许声称 |
|---|---|---|
| `PRD_REVIEWED` | PRD Intake 完成、独立复核 PASS/PASS_WITH_LIMITATIONS | 需求台账可评审，未完成合同 |
| `SHAPE_READY` | `SHAPE.json` 有 surface 证据、形态非 UNDETERMINED | 形态已分类，未完成合同 |
| `CHAIN_PLAN_DRAFTED` | Task/START 草案与预算/高危/STOP 占位 | 计划可评审，未授权施工 |
| `CONTRACTS_READY` | `CURRENT_SPEC/` 共享合同齐全、有 owner/coverage、达到 CURRENT | 可合同驱动施工，不可称可运行 |
| `DOMAIN_PACKS_REVIEWED` | 域合同 A/B 独立审查、P1 清零、域门禁 PASS/WARN | 域合同可进入 capsule 阶段 |
| `CAPSULES_READY` | 每个 Task 有 capsule、真实 source/capsule 身份、scope/验收/oracle/证据 | 可准备 Task 执行，未授权 |
| `TASKS_READY` | `ACCEPTANCE` / `TEST_OWNERSHIP` / `INTEGRATION_GATES` / `CAPABILITY_PLAN` 完整 | 可做 ADMIT 前检查，未授权 |
| `CONTROL_PLANE_READY` | L6：STATE/授权占位/视图/manifest、blockers 同步、gate/lint digest 新鲜、`--mode preflight` 无 P0/P1；**尚无业务代码** | 可评审控制面，不可称实现 |
| `SKELETON_RUNNING` | Bootstrap 完成：一条命令启动、健康检查、DB/Worker 基线、依赖锁 | 可运行骨架，不可称业务闭环 |
| `PILOT_USABLE` | 首个端到端纵切可用 | 试点可用，需列出未覆盖 Must |
| `PACKAGE_DELIVERED` | `coverage_gate` 全部 Must 闭合、测试/双审/Commit/证据完整、包级审计通过 | 可交付开发包；**不等于 Release/上线** |

## 生成顺序

1. **采用与授权**：`adoption`、`AUTHORIZATION.json`（scope/budget/high_risk/terminal/valid_until/package_digest/plan_digest）。
2. **真源**：`project-truth` → `docs/00_项目真源.md` + 需求追踪 + 覆盖矩阵 + 决策/假设/开放问题。
3. **链计划**：`CHAIN-PLAN`（计划/预算/高危/STOP），用户确认后写 `AUTHORIZATION.json`。
4. **机读执行层**：`EXECUTION/STATE.json / STARTS.json / TASKS.json / COVERAGE.json / ACCEPTANCE.json / INTEGRATION_GATES.json / POLICY.json / AGENT_PROTOCOL.json / BLOCKERS.json`。
5. **机读合同层**：`CURRENT_SPEC/`（OpenAPI/实体/状态机/权限/路由/SQL），共享合同 `CURRENT` + owner/coverage，进入 `CONTRACTS_READY`。
6. **域合同与胶囊**：domain packs A/B → `DOMAIN_PACKS_REVIEWED`；capsules + 真实 source/capsule 身份 → `CAPSULES_READY`；ACCEPTANCE/TEST_OWNERSHIP/INTEGRATION_GATES/CAPABILITY_PLAN → `TASKS_READY`。
7. **控制面**：STATE/授权占位/视图/manifest、blockers 同步、gate/lint digest、`--mode preflight` → `CONTROL_PLANE_READY`。
8. **Bootstrap Task**：仓库基线、依赖锁、一条启动命令、状态账本；进入 `SKELETON_RUNNING`。
9. **真实纵切**：按 Task/START 施工、测试、双审、Commit；进入 `PILOT_USABLE`。
10. **包审计与交付**：`coverage_gate` + 包级审计 + handoff；进入 `PACKAGE_DELIVERED`；发布另行授权。

## 施工包必需文件

> **v6 生成包以 `build_onepack.py` 的实际产物为准**：`ONEPACK_PLAN.json`、
> `construction/effective-plan.json`、`construction/starts|tasks/*.md`、
> `EXECUTION/SOURCE_INDEX|SOURCE_REGISTRY|INTAKE_*|SEMANTIC_*|COVERAGE|ACCEPTANCE|`
> `STARTS|TASKS|GATES/SPEC|COGNITION_*|RUNTIME_CONTRACT|MODEL_CHECK_CONTRACT|`
> `DATA_POLICY|PROVIDER_CONTRACT|DEPLOYMENT_*|JOURNEYS|UX_*|TEST_MATRIX|`
> `TEST_OWNERSHIP|START_HANDOFFS|DELIVERY_HANDOFFS|SHAPE|FINALIZE_STEPS`、
> `MODEL/`、`CURRENT_SPEC/`、`state/STATE.json`、`scripts/onepack.py`、
> `MANIFEST.sha256`、`START_HERE.md`、`PACKAGE_INDEX.md`、`PACKAGE_STATUS.json`、
> `DOCUMENT_GRAPH.json`、`HANDOFF.json|md`。下面的旧清单保留作历史参考；
> `README.md`、`SOURCE_OF_TRUTH.md`、`DECISIONS.md`、`OPEN_QUESTIONS.md`、
> `CONFLICTS.md`、`INPUTS.json`、`CAPABILITY_PLAN.json`、`NA_REGISTER.md`、
> `WORKSTREAMS.json`、`AGENT_PROTOCOL.json`、`BLOCKERS.json`、
> `docs/00_项目真源.md` 等**不是 v6 生成包的必需文件**。

```text
<package>/
  README.md
  START_HERE.md
  STARTS.md                       # 人读总表（由 STARTS.json 生成）
  AGENTS.md / CLAUDE.md
  PACKAGE_MANIFEST.md
  PACKAGE_STATUS.json             # 视图；generated_from STATE.json
  SOURCE_OF_TRUTH.md              # 优先级 + 派生关系
  DECISIONS.md / OPEN_QUESTIONS.md
  CONFLICTS.md
  HANDOFF.md                     # 视图；机读记录在 EXECUTION/HANDOFF.json
  EXECUTION/
    STATE.json                    # execution-ledger 形态的状态真源；生成包用 state/STATE.json
    AUTHORIZATION.json
    SHAPE.json                    # 形态：primary/secondary/absent surfaces
    INPUTS.json                   # PRD/原型/设计/代码/品牌/文案输入
    CAPABILITY_PLAN.json          # 动态 Skill/组件/工具采用
    NA_REGISTER.md                # N/A 事实理由/批准/到期
    DESIGN_BASELINE.md            # 设计方向与视觉基线
    STARTS.json / STARTS/START-*.md
    TASKS.json / TASKS/<id>.md
    WORKSTREAMS.json               # 可选；多路施工/一个 Task 多个子 Agent 时必填
    COVERAGE.json
    ACCEPTANCE.json
    INTEGRATION_GATES.json
    AGENT_PROTOCOL.json
    POLICY.json
    BLOCKERS.json
    APPLICABILITY.json             # 机制级 R/C/N：合同/UI/AI/Provider/部署/全系统验证等
    DEPLOYMENT_INVENTORY.json      # 实际启用能力/核心探针/Provider 状态（不含密钥）；仅可部署形态
    PLAN_MIGRATION.json            # 计划迁移证据：旧/新 digest、ID 保留、影响面、回滚
    TEST_OWNERSHIP.json            # 共享/跨 START 测试唯一 Owner 与消费者
    UI_CONSTRUCTION_POLICY.json    # 框架/复用顺序/Token/外部 Skill 可选
    DELIVERY_HANDOFFS.json         # 页面→UI 文件→API/SDK→消费者→测试
    START_HANDOFFS.json            # 每个 START 的 close_requires/next_legal_entry/resume_point/stop_boundary
    JOURNEYS.json                  # P0 journey → focused/full/independent/smoke owner
    SHAPE.json                     # 产品形态与部署适用性
    DEPLOYMENT_CONTRACT.json       # Fresh/Staging/RC/Release/Production 合同
    PROVIDER_CONTRACT.json         # Provider 开发/生产能力、真实 client、fail-closed 与 probe
    DATA_POLICY.json               # 运行时数据政策：禁止 runtime mock/demo，fixture 隔离
    UX_CONTRACT.json               # 设计源/设计系统/基线/外部 UI Skill 采用决策
    UX_GATES.json                  # G0–G12/V01–V16 证据槽
    DEPLOYMENT_INVENTORY.json      # 包阶段槽；仅部署运行时导出 deployed_runtime
    DEPLOYMENT_REVIEWS.json        # 部署阶段角色/身份/artifact 证据槽
    CAPABILITY_CONTRACT.json       # 宿主能力/专业资源采用链
    CHANGE_BINDINGS.json           # change → Task/START → archive 边界
    RUN_STATE.json                 # 只读运行摘要（从 state/STATE.json 派生）
    RELEASE_CASE_BINDINGS.json     # 具名业务案例正/反/恢复与发布门禁
    RECEIPTS.json                  # A/B 独立审查回执；DONE 前必须有两条独立上下文
    RELEASE.json                   # 同制品/RC/授权/Smoke/回滚；与 Task DONE 分离
    EVIDENCE_INDEX.json            # evidence_id → 真实 artifact/candidate/run 的索引
    UX_GATES.json                  # G0–G12 与 V01–V16 的机器记录；MANUAL 需 reviewer+证据
    DOMAIN_REVIEWS.json            # 域包 → Builder/A/B/Fixer/复审/P1 残留；L3.6 的机器台账
    DOMAIN_GATE.json               # checks/audit_domains.py 输出；PASS/WARN/FAIL + 覆盖计数
    DOMAIN_LINT.json               # checks/lint_domains.py 输出；ownership/permissions/state/schema/UI
    OWNERSHIP.json                 # 事实 → 唯一写主 → 投影/消费者/conformance
    VIEWS.json                     # 机读状态视图；START_HERE/PACKAGE_STATUS 的计数来源
    HANDOFF.json                   # 机读 handoff（HANDOFF.md 是视图）
    PRD_INDEX.json                 # 章节/分块/声明/覆盖率台账；UNREAD=0
  SCHEMAS/                        # JSON Schema：state/shape/input/task/evidence/handoff/...
  CURRENT_SPEC/                   # 按 SHAPE 裁剪，不是固定六件套
    openapi.yaml                  # 有 API 时
    entities.json                 # 有持久化/领域对象时
    status_machines.json          # 有状态机时
    permissions.json              # 有多主体/对象授权时
    routes.json                   # 有 UI/路由时
    components.json               # 有 UI/组件时
    tokens.json                   # 有视觉设计时
    states.json                   # 有交互状态时
    content.json                  # 有文案/多语时
    domains/                      # 每个 START/域一个 domain pack；Builder 只写本域
    prototype_refs.json           # 有原型/设计输入且保留/引用时；不保留用 INPUTS+EXTERNAL_EPHEMERAL
    domain/                       # 法律/通知/搜索/分析/支持等业务机制合同（按 APPLICABILITY）
    ai/                           # 有 AI/Agent/RAG 时
    device/                       # 有设备/IoT 时
    data/                         # 有数据管线/报表/搜索时
    cli|sdk/                      # 有 CLI/SDK/库时
    sql/                          # 有 DB 时；reference 或 migration，必须标注
  checks/
    fixtures/run_fixtures.py      # 19 个可复现负例；断言关键拒绝码
  MANIFEST.sha256                      # 不可变包快照；不含 EXECUTION/STATE 等可变账本
  docs/
    PRD_INTAKE.md                 # 逐条声明分类 + 维度 R/C/N + 覆盖门禁 + 独立复核
    00_项目真源.md
    01_架构与ADR.md
    02_API与数据模型.md
    03_权限矩阵.md
    04_UX与设计决策.md
    05_测试与验收计划.md
    06_发布与运维.md
    prd/                          # PRD 快照（业务真源）
    construction/                 # 链计划、Task capsule、START 记录
    specs/README.md               # 规范快照或 resolver；不能只有绝对路径
  src/ tests/ infra/ scripts/     # CONTROL_PLANE_READY 时可只有 README
  evidence/                       # 真实证据或指针；不得用包内 JSON 冒充执行证据
```

## 状态真源

- 状态真源按包形态：execution-ledger 形态以 `EXECUTION/STATE.json` 为唯一可变状态源；生成包以 `state/STATE.json` 为当前指针，`EXECUTION/STARTS|TASKS` 为执行 overlay。它记录包身份、授权引用、链状态、当前 START/Task、resume point、next legal action、budget consumed、blockers、open findings、scope changes。
- `PACKAGE_STATUS.json`、`STARTS.md`、`RUN_STATE.json`、`docs/states/*.md` 是**视图**，必须标 `generated_from` + `as_of`；不得各自声明“当前状态”。
- 状态冲突 → `CONFLICTS.md` + STOP；不得由 Agent 选一个继续。
- `STATE.json` 不得预填进度；初始状态明确“模板不是执行证据”。
- **不可变快照与可变账本分开**：`MANIFEST.sha256` 只覆盖包内不可变内容（PRD 快照、合同、文档、模板、源码/依赖锁等）；`STATE/TASKS/COVERAGE/STARTS/BLOCKERS` 是可变执行账本，靠 `revision`/追加日志/受保护存储保证顺序，不写进交付 manifest。若 manifest 包含可变状态，任何合法推进都会让包“被篡改”，审计将失去意义。

## 机读执行层（工程化包必需）

| 文件 | 关键字段 | 约束 |
|---|---|---|
| `STATE.json` | `schema_version / revision / package / authorization_ref / chain / current / resume_point / next_legal_action / budget_consumed / blockers / open_findings / scope_changes / shape_digest` | execution-ledger 形态的状态真源；生成包用 `state/STATE.json`；所有视图从当前指针生成 |
| `AUTHORIZATION.json` | `authorization_id / granted_by / granted_at / source_ref / quote / evidence_sha256 / scope / budget / high_risk / terminal / cross_session_continuation / valid_until / package_digest / plan_digest / shape_digest` | 缺失/过期/不匹配 → `next_legal_action=ASK_USER` |
| `SHAPE.json` | `classification.primary_shape / secondary_shapes / absent_surfaces / evidence_refs / surfaces / truth / identity / async / ai / device / artifacts / tests / task_slicing / start_planning / release / na_register / negative_checks` | 形态由证据判定；不得默认全栈 Web；R/C/N 逐项判定 |
| `INPUTS.json` | `source_id / kind / source / digest / license / security / authority / can_prove / cannot_prove / extracted_artifacts / conflict_refs / retention / observed_at` | 原型/设计/截图不是业务真源；`retention=RETAINED/NOT_RETAINED/EXTERNAL_REF/NOT_PROVIDED`；外部脚本低信任 |
| `CAPABILITY_PLAN.json` | `host_inventory / gaps / candidates / selection / progressive_loading / invocations / adoption / governance` | 安装/选择/阅读≠采用；`VERIFIED_IN_RUNTIME` 需运行证据 |
| `NA_REGISTER.md` | `item / reason_code / factual_basis / impact / compensation / approved_by / expires_at / review_b` | 环境缺失/未运行/阻断/模拟不得写成 N/A |
| `DESIGN_BASELINE.md` | `direction_id / options / preview / user_choice / review_a / baseline_id / candidate_tree / screenshots / diff_policy / stale_trigger` | 首次设计先批方向；坏图不得更新基线 |
| `STARTS.json` | `start_id / objective / task_ids / depends_on / entry_gate / exit_gate / status` | START 状态用 05.1 的 `AUTHORIZED/IN_PROGRESS/CLOSED_DONE/CLOSED_BLOCKED`；入口门禁结果另记 |
| `TASKS.json` | `task_id / start_id / capsule_path / status / observable_outcome / impact_profile / quality_selection / provider_ids / route_ids / design_system_id / tokens_ref / component_refs / design_baseline_id / focused_e2e / checks / depends_on / roles / source_refs / write_scopes / acceptance{commands,oracles,required_evidence} / fail_closed / workstream_ids[]` | 无 capsule / 无 commands / 无 oracle / 无 required_evidence / 无 focused E2E 决策 → 不得 ADMITTED |
| `WORKSTREAMS.json` | `workstream_id / parent_task_id / kind / objective / owner_role / write_scope / read_scope / file_claims / isolation_ref / capability_plan_ref / acceptance_ids / status / integration_owner` | 可选；多路施工时必填；一个 Task 仍一个最终候选/Commit/一组 A/B |
| `COVERAGE.json` | `source_id / statement / responsibility / delivery_status / task_id / case_ids / evidence_id` | 拆责任轴与交付证据轴；`UNCOVERED` 不等于无人负责 |
| `ACCEPTANCE.json` | `gate_id / suite_id / layer / first_run_due / critical_user_journey / first_run_exception / owner_start / recheck_of / command / cwd / env / timeout_sec / pass_rule / oracle / required_tags / required_artifacts / task_ids` | 可执行命令；首次验证左移；关键 Journey 延后需例外/批准；自动套件与 A/B/UX 人工复核分开 |
| `INTEGRATION_GATES.json` | `gate_id / kind / source_task / linked_task / trigger_start / due_start / required_proof / status / evidence_ref / source_sha` | 未证明门禁阻断 START 关闭；`due_start` 到期即阻断，不推迟到最终发布 START；可从 STARTS 派生但只保留一处权威 |
| `AGENT_PROTOCOL.json` | `roles / state_machine / write_policy / candidate_identity / evidence_levels / retry_policy / parallelism_policy / review_policy / review_axes / host_trust / lease_policy / stop_conditions / source_precedence` | 状态机映射 05.1；写策略、隔离、双审回执与租约可被 audit 检查 |
| `POLICY.json` | `protected_paths / denied_actions / allowed_environments / requires_user_approval / secret_paths / scope_intersection_check` | Task scope 与 protected 相交 → FAIL |
| `BLOCKERS.json` | `id / status / gate / owner / decision_needed / workaround / evidence / due_gate` | 阻断必须有 owner 与到期门禁 |
| `DEPLOYMENT_INVENTORY.json` | `applicability{REQUIRED,CONDITIONAL,N/A} / origin=DEPLOYED_RUNTIME / source_sha / artifact_digest / install / fresh{local,remote} / core_probes / enabled_capabilities / disabled_capabilities / provider_states / migration / smoke / post_release / live_verifier_refs` | **仅可部署形态**；先判 R/C/N；必须从已部署运行时导出；配置≠测试通过；模拟≠LIVE；Fresh/部署/Smoke/回滚/Post-release 分层 |
| `ENVIRONMENT_MATRIX.json` | `applicability / environments{local-dev,local-fresh,remote-fresh,staging,rc,production} / full_system_matrix{surfaces,journeys,dimensions,cells} / provider_states` | **仅可部署/多环境形态**；先判 R/C/N；Fresh Local/Remote、Staging、RC、Production 分别有状态/证据；一个 START 通过不等于全系统通过 |
| `PLAN_MIGRATION.json` | `from_plan_digest / to_plan_digest / changes.{added_tasks,modified_tasks,removed_tasks,preserved_task_ids,new_obligation_ids} / affected.evidence / bindings / approval / rollback` | 计划变更必须留迁移证据；旧 ID 不重编号；不得静默覆盖 |
| `TEST_OWNERSHIP.json` | `rows[]`：`test_target / kind / owner_task / canonical_owner_start / integration_owner / consumer_tasks / tasks / consumer_proof_modes / role / deferred_readback_owner_start`；顶层 `no_shared_tests_reason` | 共享测试唯一 Owner；消费者只读；自有测试不得越权写共享测试 |
| `UI_CONSTRUCTION_POLICY.json` | `authority / framework / design_system / reuse_order / external_skill{mandatory:false} / acceptance` | UI 策略文件定义页面→Task/Token/验收；页面完成需真实实现与证据；外部 Skill 可选 |
| `DELIVERY_HANDOFFS.json` | `page → owner_task → UI file → API/SDK → browser test`；`sdk → openapi/type/client/consumer test` | 页面/SDK 未证明文件/契约/消费者往返不得登记已实现 |
| `START_HANDOFFS.json` | `handoff_id / from_start / to_start / entry_requires / close_requires / resume_point / stop_boundary / next_legal_entry` | 每个 START 必须先满足 close_requires 才可 STOP；下一入口需新授权；resume 只认 `state/STATE.json` |
| `JOURNEYS.json` | `journey_id / priority / actor / layers / browsers / focused_tasks / full_system_task / independent_task / smoke_ids` | P0 journey 必须有 owner 与浏览器矩阵；不得静默删除或降级 |
| `DEPLOYMENT_CONTRACT.json` | `applicability / shape / stages / artifact / release / inventory / providers / post_release` | REQUIRED 形态必须有 Fresh/Staging/RC/Release/Prod 阶段；同制品；独立授权；配置≠LIVE |
| `PROVIDER_CONTRACT.json` | `provider_id / capability / development_mode / client_status / credential_source / configuration_status / production_mode / runtime_fallback / mock_in_runtime / contract_test / implementation_task_id / task_ids / probe / probe_receipt / disabled_reason` | 真实 client 或明确的实现义务；无凭据 `NOT_CONFIGURED` + `FAIL_CLOSED`；SIMULATED 不得升级为 LIVE；LIVE 必须有真实 probe/readback |
| `DATA_POLICY.json` | `mode / runtime_mock / demo_fallback / final_commit / test_fixtures / seed_data / external_unconfigured / content_source / demo_artifact_path` | 运行时禁止 mock/demo；fixture 只允许 `TESTS_ONLY_ISOLATED`；参考 seed 不等于伪造业务数据 |
| `UX_CONTRACT.json` | `applicability / design_inputs[] / design_system / baseline / skill_adoption[] / no_external_skill_reason / gaps[]` | PRD/设计系统优先；无设计输入必须设计 pass；外部 Skill 可选（`mandatory=false`）；页面完成需真实实现与证据 |
| `UX_GATES.json` | `G0–G12 / V01–V16 / status / evidence_refs / reviewer` | 包阶段全部 `NOT_RUN`；PASS 必须有独立 reviewer/证据，不能自批 |
| `DEPLOYMENT_INVENTORY.json` | `origin / source_sha / artifact_digest / environment_id / core / capabilities` | 包阶段只允许 `NOT_EXPORTED`；`deployed_runtime` 才可参与发布检查 |
| `DEPLOYMENT_REVIEWS.json` | `stage_id / reviews{reviewer_role,principal_id,session_id,seed_namespace,run_id,artifact_digest,verdict}` | Staging/RC/Release 角色隔离；RC 不复用 Staging，Release/Prod 不复用 RC；同 artifact |
| `CAPABILITY_CONTRACT.json` | `host_capabilities / adoption / cannot_prove` | 安装/读取≠采用；`VERIFIED_IN_RUNTIME` 必须有 artifact/invocation/runtime_evidence |
| `CHANGE_BINDINGS.json` | `change_id / tasks / start_id / archive_after / rollback` | archive 是文本合并，不是 rollback；归档必须绑定 Task/START close |
| `RUN_STATE.json` | `generated_from / as_of / phase / chain_status / authorization_status / current_start / current_task / next_legal_action` | 只读视图；不得声明第二真源 |
| `RELEASE_CASE_BINDINGS.json` | `case_id / task_id / start_id / test_path / positive / negative / recovery / source_sha` | 发布按具名案例核验；聚合测试不能替代单案例 |
| `RECEIPTS.json` | `receipt_id / task_id / candidate_tree / reviewer_role / reviewer_context_id / host_receipt_kind / host_call_ref / agent_run_id / verdict / evidence_refs` | DONE 前两条 A/B 回执必须不同上下文/真实运行引用/同一候选 |
| `EVIDENCE_INDEX.json` | `evidence_id / kind / path / sha256 / candidate_tree / run_id` | `COVERAGE.evidence_id` 必须能回查；任意字符串不是证据 |
| `UX_GATES.json` | `gates{G0..G12} / visual_faces{V01..V16} / status / evidence_refs / reviewer / manual_review` | 结构化门禁；MANUAL 不是 PASS；真实截图/AT/审美仍需 reviewer |
| `PRD_INDEX.json` | `prd / sections / statements / dimensions / coverage / review / processed_ranges` | 章节状态不得 UNREAD；MUST 全归属并绑 case；分块覆盖无空洞 |
| `HANDOFF.json` | `package / chain / current / resume_point / completed_task_runs / reviewer_runs / external_side_effects / blockers / next_legal_action` | 机读交接；`HANDOFF.md` 只能做视图 |
| `RELEASE.json` | `release_id / artifact_digest / authorization_ref / rc_receipt / stages / same_artifact / smoke / rollback / go_no_go` | Task DONE ≠ Release GO；生产必须独立授权、同制品、RC/Smoke/回滚 |

`STARTS/START-*.md` 与 `TASKS/<id>.md` 是人读视图；ID/依赖/角色/套件必须与 JSON 一致，audit 强制两边相等。

## 机读合同层（`CONTRACTS_READY`，按形态裁剪）

- **不是固定六件套**。`SHAPE.json` 逐项判 `R/C/N`：有 API → `openapi.yaml`；有持久化 → `entities.json`/`sql/`；有状态机 → `status_machines.json`；有多主体/对象授权 → `permissions.json`；有 UI/路由 → `routes.json`；有 UI/组件 → `components.json`；有视觉设计 → `tokens.json`；有交互状态 → `states.json`；有文案/多语 → `content.json`；有原型/设计输入且保留/引用 → `prototype_refs.json`（否则 `EXTERNAL_EPHEMERAL`/`NOT_TRIGGERED`）；有 AI/设备/数据/CLI → 对应 `ai/`、`device/`、`data/`、`cli|sdk/`；法律/通知/搜索/分析/支持/Provider → `domain/` 或 `domain-mechanisms.md`。
- 每个文件标 `authoritative | generated`、`source`、`source_digest`、`generated_by`、`generated_at`；不适用项写 `N/A` + 事实理由 + 批准。
- PRD 是业务权威；合同与 PRD 冲突写 `CONFLICTS.md`；`sql/reference` 不得作为测试/迁移输入；真实迁移以代码/迁移文件为权威。
- 首个触及该类合同（API/DB/权限/状态机/UI/AI/设备/数据/CLI）的 Task 前必须完成对应合同；链计划中必须有负责 Task。
- 法律/通知许可/搜索推荐/分析/支持/Provider 等机制按 `references/domain-mechanisms.md` 判 R/C/N 并落合同；不能用通用六件套代替，也不能只写一行 `APPLICABILITY` 就算承接。

## 形态与产物适用性

- 由 `references/project-shapes.md` 的矩阵决定：纯前端不生成 SQL/服务端权限；纯 API/CLI 不生成浏览器视觉；移动/小程序/桌面不得用 Web 视口冒充；AI 不得跳过 eval；数据不得跳过对账；IoT 不得跳过设备矩阵。
- 不适用项进 `NA_REGISTER.md`，不是静默省略；环境缺失/未运行/阻断/模拟分别记 `ENVIRONMENT_MISSING/NOT_RUN/BLOCKED/SIMULATED`。
- Task/START 数量由形态、能力簇与风险动态决定；3–10 START/20–80 Task 是软预算，不是固定编号。

## 包级审计 / onboarding

- `checks/onepack.py` 是唯一包门禁；`audit_package.py` 已随 v6 clean-cut 删除，历史包只读。
- 审计输出 `kind: STRUCTURE|CONTRACT|MIXED`、`evidence_level: STATIC`、`audit_class: LINT_ONLY`、`gate_eligible: false`、`can_close_task/start/release: false`、`checked_digest`；**不得作为 Task DONE / START DONE / Release GO 的证据**。`WARN` 不是 PASS。
- 负例必须拒绝：篡改 manifest、状态冲突、缺 capsule、scope 越保护路径、假 JUnit/旧截图、Mock 当 LIVE、`NOT_RUN` 计 PASS。
- onboarding（10 分钟内，15 问）必须能回答：包身份/状态、形态与 N/A、输入/设计基线、能力采用、START/Task/Must 计数、当前 START/Task、授权范围、下一合法动作、未覆盖 Must 与 capsule、禁止事项/保护路径、门禁命令/oracle、如何验证包、如何 handoff、发布链形态映射。

## 规模纪律

建议：3–10 START、20–80 Task、40–150 Must、8–10 验收套件、20–40 集成门禁、每 Task 1–4 个工作对象；START 依赖用 DAG，不强制单链。规模与质量分开判断。

## 可迁移性

- 规范：包内只读快照（digest + `PINNED`）或 resolver（相对路径/环境变量/下载 + digest + 离线回退）；不能只写宿主绝对路径。
- PRD 快照随包；`MANIFEST.sha256` 覆盖不可变包快照（不含可变执行账本）；外部快照另记 digest；可变账本用 `STATE.revision`/追加日志校验。
- `SOURCE_OF_TRUTH.md` 明确优先级：用户当前授权 > 已确认 PRD > `CONFIRMED` 决策 > 当前链计划 > Task capsule > 派生视图。派生视图永远不是新真源。

## 反模式

- 占位命令/`_example_only`/adapter-only 当“已实现”；
- 静态审计/结构校验当产品验收；
- Mock Agent/调度器测试当真实自动化；
- 规模膨胀、强制单链、按编号串行；
- 一个字段塞多句状态（“X_IMPLEMENTED_PRODUCT_NOT_RUN”）；
- 多份状态源、多套版本号、绝对路径指针；
- 把规格覆盖计数当产品完成；
- 把“包完整”当“可交付应用”。

## coverage_gate（包级）

`source_id → task_id → case_id → evidence_id` 全表必须闭合；`responsibility=ASSIGNED` 不等于 `delivery_status=DEV_VERIFIED`；未授权的 `DEFERRED` 或任何无证据 Must 不得记 `PACKAGE_DELIVERED`。

## 明确不做

- 不为凑结构生成空接口、空组件、假按钮、占位测试。
- 不把 PRD 未确认的商业/合规决策写成既定事实。
- 不用“工具已安装 / 规范已引用 / 骨架已生成 / 静态审计 PASS”证明工程已验收。
- 不把 `CONTROL_PLANE_READY` 写成 `SKELETON_RUNNING`，也不把 `PACKAGE_DELIVERED` 写成 `RELEASE_GO` 或 `LIVE_VERIFIED`。
