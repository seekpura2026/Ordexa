---
name: engineering-delivery
description: 把 PRD 编译成能一路 START 跑完系统的施工包：PRD 台账、ONEPACK_PLAN、build_onepack、onepack verify/start/dispatch、handoff。或按可选的 execution/release 协议继续既有项目的施工、双审、证据、发布与交接。触发词：一体开发包、施工包、PRD 生成开发包、全系统施工、Task/START、连续 START、一路 START、handoff、续工、接管既有项目。不用于一般测试自动化、CI 配置或纯视频制作。
---

# 工程交付（engineering-delivery）

## 0. 定位

本 skill 只做一件事：**把 PRD 编译成能一路 START 跑完系统的施工包，并保证可交接。**

- 规范正文：`references/spec.md`（948 行，sha256 `1d138ccb…01e97`，v1.1）；按章节读取，不整文件加载。
- 语义规划协议：`references/semantic-planning.md`；项目类 profile：`references/profiles/commerce.md`、`references/profiles/generic.md`。
- Task E2E/部署模型：`references/e2e-and-deployment-model.md`（`e2e_binding`、`journey_registry`、`deployment_contract`、Provider/发布链）。
- UX/UI 设计合同：`references/ux-and-prototype.md`（设计源、Token/组件/基线、外部 UI Skill 采用链、禁止自动伪造页面）。
- 运行时数据/外部依赖：`references/runtime-data-and-external-dependencies.md`（真实数据、测试隔离、真实 client、fail-closed、LIVE 分层）。
- 认知门：`references/cognition-gate.md`（借鉴 AOCI-CODE 的 brief → challenge → attestation → receipt；无回执不 start/dispatch；压缩后必须重载）。
- 反机械化门：`references/anti-mechanical-construction.md`（实体/API/Task/验收/UI 路由逐项来自真实业务语义；通用模板 = P1）。
- 模型先行：`references/model-first-construction.md`（`MODEL/` 业务对象/事务/页面/Provider/账本；schema 在 `templates/model/`；先评审模型，再让生成器渲染）。
- 规范→skill 映射与升级流程：`references/spec-to-skill.md`；实际覆盖审计（机器账本 `CORE/OPTIONAL/N/A`）见 `references/spec-coverage-audit.md`；独立审计、回归与发布记录保留在源仓库 `docs/` 目录，不随安装 zip 分发，当前版本记录见 `CHANGELOG.md`；规范更新必须同步规则/生成器和回归。
- 包是**施工包**，不是已完成应用：业务代码 `NOT_IMPLEMENTED`，Acceptance 全 `NOT_RUN` / `UNCOVERED`，包状态 `PREPARED_NOT_EXECUTED`；`CONTROL_PLANE_READY` 仅在 L6 条件全部达成后使用。
- **Step 0 — 模式路由（不可跳过）**：先按 `references/mode-router.md` 用 `checks/mode_route.py route --write` 生成 `EXECUTION/MODE.json`；没有 MODE 不进入 `build_plan`/`build_onepack`。模式是包级锁，不是任务级选项；默认 `START_GATED + IN_PACKAGE + DELIVERY`，快模式是显式例外。
- 外部包/多源导入：用 `references/trace-crosswalk.md` 的 `EXECUTION/TRACE_CROSSWALK.json` 做双向映射；执行事实/原生清册/消费者影响见 `references/execution-facts-and-inventory.md`。
- 核心链路（v6 唯一）：`SOURCE_INDEX → SOURCE_REGISTRY v6 → INTAKE_ROUNDS/REVIEWS → DRAFTS/SEMANTIC_REVIEWS → promote → build_plan → build_onepack → package_round → onepack verify/status/start/dispatch → team audit → export/START packet/handoff`。
- v6 clean-cut：`PRD_INDEX`/`TECH_DESIGN_INDEX` 只是 `SOURCE_INDEX` 的派生视图；旧包只读、不迁移、不重编译、不保持 byte-identical。新增 `EXECUTION/GATES/SPEC.json`（G-SPEC）、`EXECUTION/ROUND_LEDGER.json`、`state/packets/<start>.json`、`RUN_PROTOCOL.md`；release 只接受 `evidence_origin=PRODUCT`。
- 行为级 TDD：每条 reviewed DER 是一个 `BEH-*`；一个行为一个 gate、一个测试节点、一轮 RED→GREEN→REFACTOR（见 `references/tdd-behavior.md`）。
- v6.2 执行证据：追加式 journal、测试/夹具历史、活进程路由、构建回执、归属矩阵；见 `references/execution-journal.md`、`references/test-identity-history.md`、`references/runtime-surface.md` 与 `references/execution-contract.md` 的 v6.2 节。
- v6.3.3 变更控制：测试修订、工具登记、设计修订、竣工符合性、控制面扩展集中在 `EXECUTION/CHANGE_CONTROL.json`；见 `references/change-control.md`。它提供合法变更入口和基线/设计观察批处理，不放宽核心门禁；执行期校验 `python3 -I checks/change_control.py validate --root .`。
- PRD → 一体包完整顺序：`references/prd-to-package-runbook.md`（源准入、assignments 循环、五份 draft、编译、团队审计、验收清单）。
- 包内必须有：有效计划、合同、验收、每个 START/Task 的上下文、状态、验证器/runner、manifest、`PACKAGE_INDEX.md`、`CURRENT_SPEC/PRD_INDEX.md`、`DOCUMENT_GRAPH.json`；需要转印的包还要有 reviewed `construction/PRD_DERIVATION.json` 与 `CURRENT_SPEC/PRD_DERIVATION.md`（见 `references/prd-derivation.md`）。
- 施工期（代码、测试、浏览器、UX/视觉、A/B、部署、Release）不进入包门禁；需要时看可选协议。
- 迁移与发布：`references/migration-v6.md`、`CHANGELOG.md`；v6 只对新建包负责，历史包只读。

## 1. 触发与边界

**触发**：PRD → 一体开发包/施工包；继续 Task/START；验收/发布/handoff；接管既有项目；明确要求「一路 START」。
**不触发**：纯视频制作（`B01_VIDEO/` 走其 README）；一般测试自动化/CI 配置；与工程交付无关的写作。

## 2. 主链

**v6 唯一链路**：`build_source_index.py` 为每个源写 `EXECUTION/SOURCE_INDEX/<source>.json`；`source_registry_v6.py` 生成/校验 `SOURCE_REGISTRY`（`PRD_ONLY/TECH_DESIGN_ONLY/DUAL/MULTI_SOURCE`，`current_round`）；`intake_rounds.py` 以独立 `INTAKE_REVIEWS` 准入 round；`build_drafts.py` 生成五份 DRAFT，必须由独立 semantic review 通过后 promote；`build_plan.py`/`build_onepack.py` 只读 canonical `SOURCE_INDEX`，`plan_view()` 只在内存派生 PRD/TD 视图；`gspec.py` 写 `EXECUTION/GATES/SPEC.json` 并由 `legal_gate` 阻断缺失/过期/绕过；`package_round.py` 编排 build_plan/build_onepack/gspec/finalize/team_audit/verify/export，并写 `ROUND_LEDGER`/`ROUND_STATE`、做 round cap/role timeout；它不是只读命令。详见 `references/source-bundle.md`、`references/semantic-drafts.md`、`references/round-controller.md`、`references/start-handoff.md`。

1. **PRD Intake**：逐条提取 `MUST/SHOULD/COULD/NON_GOAL/OPEN/ASSUMPTION/DECISION`，建立声明台账与覆盖矩阵；每个 MUST 有 owner Task/START 和 case 计划。包阶段 coverage 允许 `UNCOVERED`，属于待覆盖状态。
   **Source Registry（v6）**：包在 `EXECUTION/SOURCE_REGISTRY.json` 声明真源。先运行 `source_registry_v6.py --write` 生成 registry，逐源写路径与 sha256、逐维写 `SOURCED/DERIVED/ABSENT/BLOCKED`。`mode` 由 PRESENT 源集合唯一推导，不能手改：`{PRD}`=PRD_ONLY、`{TECH_DESIGN}`=TECH_DESIGN_ONLY、`{PRD,TECH_DESIGN}`=DUAL、含 PRD 的其他组合=MULTI_SOURCE；没有 PRD 时 TD_ONLY 可携带 API/ADR 等技术补源。`--write` 是刷新，不是重建：保留已准入的 `current_round/round_refs/conflicts`、每个已有源的 status/version/authority/supersedes/retention/conversion 与 dimensions；PRESENT 源消失或任一 `SOURCE_INDEX/*.json` 不可读/缺身份字段时 fail closed，绝不静默删源或复活 SUPERSEDED 源。当前 ADMITTED intake round 必须与 PRESENT 源集合完全相等；加源/删源后必须新建 round，旧 round 不会被当成新源准入。`build_plan.py` 不自动生成 registry；缺 registry 直接 `SOURCE_REGISTRY_MISSING`。`TECH_DESIGN` 是技术设计源（不是 RED/GREEN/REFACTOR 执行证据）：先 `build_source_index.py --source-id tech_design --path <path> --kind TECH_DESIGN --review-ref <review> --review <review> --write` 冻结台账，再 `build_plan.py`。每个 `SOURCE_INDEX/<source>.json` 的 `review.content_digest` 必须等于该 index 的 canonical content digest；先用 `build_source_index.py ... --print-digest` 取得 digest，再让独立 reviewer 写入 review。只要 PRD 与 TECH_DESIGN 同时 PRESENT，就必须有 `construction/SOURCE_BINDINGS.json` 把双方 MUST 逐条绑定，与 mode 是 DUAL 还是 MULTI_SOURCE 无关；缺绑定/未知条款/未关闭冲突即失败。计划 `compiler` 带 `source_mode/package_scope/source_digests/source_index_digests/source_registry_sha256/source_bindings_sha256/derivation_sha256`，registry 或台账漂移、mode/scope 与计划不符即失败；包内生成 `EXECUTION/SOURCE_COVERAGE.<source>.json`（非 PRD_ONLY）与 `EXECUTION/SOURCE_BINDINGS.json`（PRD+TECH_DESIGN）。
1.5 **模型先行（commerce/hardened）**：跨 owner 写必须声明 `write_classes`（`DIRECT_OWNER/ATOMIC_PARTICIPANT/SYSTEM_SHARED/COMMAND_TO_OWNER/EVENT_TO_OWNER/SCHEMA_TRIGGER/BOOTSTRAP`）及对象 `owner_task/writer_tasks/event_routes`、事务 `deferred_writes/trigger_writes`；`model_check` 默认拒绝未声明类、直写他人对象、无 handler/route/trigger/contract 的写路径，`build_plan` 再校验 owner Task 与事件下游 DAG。旧模型用 `migrate_cross_owner.py --dry-run/--write` 迁移，冻结/已审计包拒绝。先写 `MODEL/APPLICABILITY.json`（逐 section REQUIRED/N/A + 理由 + source_refs + 独立 review；review 必须用 `model_index.review_digest` 绑定 MODEL 与 applicability 决策，`review.content_digest` 缺失/变更即失效），再写 `MODEL/objects.json`、`transactions.json`、`roles.json`、`journeys.json`、`pages.json`、`providers.json`、`ledger.json`，由业务/技术评审通过；再运行 `model_index.py --write` 生成 F/R/A/S 认知索引；`model_check.py` PASS 后才允许 `build_plan`/`build_domains` 渲染。`build_source_index.py` 先冻结全源台账，`build_plan.py` 只做 MODEL/SOURCE_INDEX 绑定并输出带 `compiler` 来源身份的 `PLAN_BINDING_ONLY` 计划；`build_onepack` 只接受该编译计划（非 legacy 手写计划拒绝），并重新编译比对；随后 `onepack verify` 才决定包是否可执行。没有 MODEL 不得用章节/关键词/80 条切片生成 Task；`NOT_APPLICABLE` 只能是独立评审后的明确裁决，commerce 不得 N/A。
2. **语义规划（v3.9.0，agent 主导）**：commerce/hardened 包还必须写 `EXECUTION/SEMANTIC_OWNERS.json`，逐 statement 给出 owner、理由、PRD locator、独立 review；超过 120 条或跨 4 个章节的 Task 必须声明 clusters 与 slice decision。缺台账/错 owner/收口桶未声明都是 P1。按 `references/semantic-planning.md` 选 `profile`（`commerce`/`generic`），由 agent 读 PRD 做判断：Task 纵切、START 分组、账本 owner、UX 旅程/表单、Provider 拆分、release producer、生产义务；写自由格式 `PLAN_DECISIONS.md`（决定/PRD 依据/替代方案/风险/验收），由独立 planning reviewer 挑战。skill 只卡硬边界（覆盖、唯一写主、发布安全、生产限制、显式 placeholder），不强制五份文档，不自动生成语义内容。
   **START/Task 纵切**。先确定每条用户旅程完成后，哪个对象会呈现什么状态、用哪个读回验证，再将实现和验收交给 Task，按阶段可演示的结果组 START。用户可见结果随业务 START 交付。独立服务先行时，绑定本阶段的服务验收及后续客户端的集成旅程；绿地项目优先贯通第一条可用流程。按 `references/semantic-planning.md` §3 绑定结果。
3. **写 `ONEPACK_PLAN.json`**：START/Task/DAG、write/test paths、acceptance id、coverage、start gates。Task 必须是一个可观察结果并写 `slice_basis`；计划冻结后的增删改必须走 `PLAN_MIGRATION`，不能静默重切。格式见 `references/package-model.md`。生成包设 `"hardening": true`：`build_onepack` 会物化逐 test path、权限、显式 `e2e_binding.cases`、逐 MUST gate、START 集成 gate；非 legacy 计划显式写 `hardening:false` 仍会被提升为 true，保留旧投影的唯一开关是 `legacy:true`；部署阶段由项目 `deployment_contract.required_stages` 声明，不再固定六个。UX/表单必须由 agent 提供真实 route/entry_source/fields；skill 不自动生成。`build_onepack` 同时生成 `EXECUTION/TEST_OWNERSHIP.json`：每个 test path 要么只有一个 canonical owner，要么是共享测试并显式声明 canonical owner START/integration owner；共享但无 owner 报 P2。计划决策写 `PLAN_DECISIONS.md`（路径可由 `plan_decisions_path` 指定）；hardened 包缺失或为空报 P2。
4. **质量选择（agent）**：E2E、axe、键盘、布局几何、视觉评审、API/DB/事件/安全/性能由 agent 按 `impact_profile`/`affected_layers` 决定 `REQUIRED/CONDITIONAL/NOT_APPLICABLE` + 理由 + case；hardened 包不会自动填 `SPEC_DEFAULT`（只有显式 `"quality_autofill": true` 才补），缺失必需族 `onepack` 报 P1。包阶段只记录选择/证据槽，施工期才真正运行；自动无障碍扫描的用例归属、锁定引擎与原生报告判定见 `references/a11y-automation.md`。Task 上下文必须带本 Task 的 acceptance gates（命令/oracle/artifacts）和 Task close；`REQUIRED` 族才压 required artifact，`NOT_APPLICABLE` 不得把 artifact 塞给每个 gate。
   每个 Task 还要有 `e2e_binding`：`REQUIRED_FOCUSED`（本 Task 直接跑）、`DEFERRED_TO_SURFACE`（明确交给哪个 surface Task）、`NOT_APPLICABLE`（事实理由）或发布模式。`REQUIRED_FOCUSED` 的每个 UI 质量族必须有 case（test path/命令/浏览器/断言/artifacts）；每个 UI Task 只承担其声明的 E2E 范围。整包用 `journey_registry` 串 P0 journey 的 focused/full/independent/smoke owner。浏览器用例存在时必须有包级 `e2e_harness`：真实 harness Task、runner、包内 config（含浏览器 runner）、fixture namespace、浏览器矩阵；`NOT_APPLICABLE` 不能与浏览器用例共存。每个 journey 必须被某个 Task 或部署阶段实际执行；`STAGING_FULL`/`RC_INDEPENDENT` 必须覆盖全部 P0 journey，例外只能逐 journey 记录 reason/reviewer/evidence。
   可部署形态用 `deployment_contract` 表达 Fresh/Staging/RC/Release/Production 阶段、同制品、Inventory、Provider、授权和 post-release；生成器只生成合同/任务/证据槽，不伪造部署 PASS。
5. **生成包**：

```bash
python3 -I checks/build_onepack.py --root . --write
python3 -I checks/onepack.py verify --root .
```

生成包同时写 `EXECUTION/COGNITION_CONTRACT.json`：每个 START 的 brief 由计划/Task/Acceptance/合同派生，`start`/`dispatch` 要求该 START 的 `RELIABLE` 认知回执。执行顺序是 `cognition brief → challenge → attest`；回执绑定 `plan_digest + brief_digest + challenge_digest`。计划或 Task 改变后旧回执失效。规则见 `references/cognition-gate.md`。

6. **自动独立团队审计（不等用户）**：`build_onepack` 只生成计划、执行账本和审计步骤；`EXECUTION/AUDIT_PLAN.json` 和角色 packet 由 `finalize_package.py --phase build` 的 `team-audit-prepare` 步骤（即 `team_audit.py prepare`）生成。主 Agent 按 packet 为每个角色启动 fresh 子 Agent，各自只写 `EXECUTION/AUDIT_RECEIPTS/<ROLE>.json`；运行 `python3 -I checks/team_audit.py verify --root . --write`（轮次控制器传 `--round R<n>`，审计证据按该 round 归档，不覆盖上一轮）。P0/P1 自动修复/重审；gate 为 `PASS` 或 `PASS_WITH_LIMITATIONS` 后 handoff，P2/P3 进入 `AUDIT_BACKLOG.json`。角色、范围和 receipt 见 `references/team-audit.md`。
7. `onepack verify` 为 `PASS/WARN` 且团队审计 gate 通过才 handoff；`FAIL` 回到计划/合同/审计修复。**两阶段收口（v5.23.0）**：`finalize_package.py --phase build` 按 `EXECUTION/FINALIZE_STEPS.json` 执行包内声明步骤并在 `team_audit prepare` 停止，绝不代写 receipt；独立 receipt 写完后 `finalize_package.py --phase verify --resume` 执行审计/模型/域/状态/manifest/views/onepack，`FINALIZE_STATE.json` 记录阶段、digest、失败步骤，可断点续跑。`export_package.py` 只在 `onepack verify` PASS/WARN（无 P0/P1）、`team_audit verify` PASS/PASS_WITH_LIMITATIONS、MANIFEST 当前且无 secret 时导出；它还同时读取 `ROUND_STATE.json` 与 `ROUND_LEDGER.json`：任一较新 round 为 FAIL 即拒绝，final round 的 epoch.plan_digest 必须等于当前计划；`ROUND_STATE` 与 ledger 同 round 结果冲突也拒绝。产物为确定性 zip、`.sha256`、`EXPORT.json` 和覆盖 gate/receipts/域评审/round/host inventory 的 `CONTROL_MANIFEST.sha256`，导出后回读校验 MANIFEST/CONTROL。
8. **施工入口**：

```bash
python3 -I checks/onepack.py status --root .
python3 -I checks/onepack.py start START_00 --root .
python3 -I checks/onepack.py dispatch START_00 --root . --write
```

每个 START 只生成自己的上下文；完成后 STOP + handoff，不自动进入下一个 START。每个 START 在 `construction/starts/<id>.md` 和 `EXECUTION/START_HANDOFFS.json` 中都有明确的 `handoff_contract`（close_requires、next_legal_entry、resume_point、stop_boundary），包级 `HANDOFF.json` / `HANDOFF.md` / `EXECUTION/HANDOFF.json` / `EXECUTION/RUN_STATE.json` 都从 `state/STATE.json` 派生；`onepack verify` 检查契约完整性和 registry 一致性。

## 3. 包阶段只查

`onepack.py verify`：

1. 计划可解析：START/Task ID 唯一，Task 恰好一个 START；
2. 依赖存在、DAG 无环；`START_xx_CLOSE` 等隐式依赖可识别；
3. 每个 START/Task 有上下文文件（缺失是 P2，不阻断）；
4. Acceptance/合同/状态/manifest 存在；生成包校验 Task 上下文的 `source_sha256` 与 `MANIFEST.sha256` 哈希；`COVERED` 与 `CURRENT_SPEC` 对生成包为可选；生成包每个 Task 至少绑定一个真实 acceptance gate。
   **稳定门（v5.23.0）**：hardened 新包默认 `per_must_gates=true`；`package_hardening` 为每条 MUST 生成唯一 `A-<task>-M-<hash8>`（TECH_DESIGN 为 `A-<task>-TD-<hash8>`），ID 由 statement_id+text 稳定派生，重复构建不漂移、不累积。源台账只读：绑定写入 `EXECUTION/COVERAGE_BINDINGS.json`（statement→Task/gate/case），`onepack verify` 校验每个覆盖语句恰有一条绑定和一个生成门。`AC-*` 是可共享 cluster case，`AC-<n>-LOCAL` 是 TASK_FOCUSED/TASK 的本地合同门；非本地 cluster case 必须在 `local` 块声明真实本地命令，Task 只引本地门。
5. `start`/`dispatch` 只允许当前或依赖已闭合的 START；非当前 START 需 `--force` 仅作只读预览；
6. 产品完成/生产 GO 必须有产品源与真实证据。
7. 生成包必须有独立团队审计 gate（`TEAM_AUDIT_GATE.json`）；`verify` 要求 PASS/PASS_WITH_LIMITATIONS 且计划 digest 匹配，`start`/`dispatch` 未通过时报 `TEAM_AUDIT_NOT_PASSED`。**审计 2.0**：每个叶子事实（源语句、Task 语义、非生成验收、coverage binding、START、合同、页面、Provider、源绑定）只有一个 owner 角色；`AUDIT_SCOPE_MAP.json` 记录 fact→role，`role_scope_digest` 只覆盖该角色事实，`plan_semantic_digest` 覆盖全部事实。`prepare --delta` 只把 scope 变化的角色标 CHANGED；`verify` 拒绝 1.0 receipt（`RECEIPT_LEGACY_SCHEMA`）与混合 schema；旧包 1.0 plan 仍走 1.0 checker。`status`/`archive-stale`/`migrate-receipts` 管理回执，1.0 回执只归档并要求独立重审，不伪造升级。角色矩阵按源模式确定：PRD_ONLY 为 `PRD_COVERAGE`、`DOMAIN_ARCH`、`TEST_ACCEPTANCE`、`EXECUTION_START`、`SECURITY_RELEASE`、`UX_DESIGN`、`E2E_RELEASE` 共 7；TECH_DESIGN_ONLY 为 `SOURCE_COVERAGE`、`DOMAIN_ARCH`、`TEST_ACCEPTANCE`、`EXECUTION_START`、`SECURITY_RELEASE`，有 UI Task 时加 `UX_DESIGN` 与 `E2E_RELEASE`，有旅程或部署 `REQUIRED` 时加 `E2E_RELEASE`；DUAL 增加 `SOURCE_INTEGRITY` 共 8。P2/P3 必须进入 `AUDIT_BACKLOG.json`，每条有 owner/due；安全/发布相关 P2 记 `release_blockers`，release 被单独阻断而非随包 PASS。`prepare` 先跑完整确定性 `onepack verify --pre-audit`（计划/合同/覆盖/验收；跳过 team audit/cognition/执行态），把全部 P0/P1 写成 `machine_findings`；每个 role 的 receipt 必须按 `(code, where)` 逐条 `dispositions`（CONFIRMED/REFUTED + 理由），未 disposition 或 CONFIRMED P0/P1 直接 FAIL。`e2e_harness` 作为 `E2E_RELEASE` 叶子事实进入角色 scope。审计角色/覆盖/修复循环见 `references/team-audit.md`。
   包内存在 `CURRENT_SPEC/domains/*/manifest.json` 时，`verify` 会实时运行 `audit_domains.py --no-legacy --deep`；域门 FAIL 报 `DOMAIN_GATE_FAILED` P1，WARN 报 P2。域包 P1 不能与 `onepack` PASS 共存。
8. 生成包携带 04.3/04.4/04.5 的 START/Task 输入字段（integration_journeys、shared_contracts、environments、risk、out_of_scope、stop_boundary、impact_profile、quality_selection、ux_journeys、ux_decisions、form_friction_contract 等）；生成包缺失这些字段是 P2，legacy 包不因缺少新字段被误杀。
9. hardened 包检查 `runtime_data_policy` 与 `provider_contract`：`REAL_ONLY` 表示运行时只使用真实数据，fixture 仅用于 `TESTS_ONLY_ISOLATED` 测试；Provider 必须真实 client、`FAIL_CLOSED`、无凭据保持 `NOT_CONFIGURED`。它只查声明/槽位，不运行 Provider。
10. 有 UI Task 时检查 `ux_design_contract`：设计源、设计系统/Token/组件、基线、外部 UI Skill 采用决策；缺设计源/基线/绑定是 P1。**能力决策（v5.23.2）**：UI/安全/性能 Task 必须在计划/任务上下文写 `capability_decision`（host_inventory、candidates、decision、reason；ADOPTED 必须有包内产物，`VERIFIED_IN_RUNTIME` 必须有 `EVIDENCE_INDEX.json` 中的 PASS 记录、匹配的 case/candidate/run 与 artifacts），并记录采用或不采用的理由。安全/性能 Task 的专项 review 见 `references/quality-and-visual.md` §2 与 `references/execution-contract.md` §0；A/B 双审仍是必需。PRD 有设计就吸收并补缺；没有设计就做设计 pass，页面必须来自真实设计输入或 `DESIGN_PASS` 产物。外部 Skill 可选（`mandatory=false`，见 `references/ux-and-prototype.md` §0）。包阶段不运行浏览器/视觉。**页面合同（v5.23.0）**：hardened 页面必须有 `state_contract` 覆盖 8 态（empty/loading/error/partial/conflict/denied/unknown/success），N/A 写 `na_reason`；非 N/A 态写 trigger/guard/visible_affordance/recovery/case_id，case 注册进 acceptance，缺态报 `UX_STATE_GAP`。`page.gate` 必须声明 actor/viewport/axe/keyboard/touch 与 `axe_report/keyboard_trace/layout_metrics`，生成 `PAGE-P-<page_id>`；组件必须存在于 `MODEL/components.json` 且被页面引用；`MODEL/tokens.json` 的 `contrast_pairs` 文本 ≥4.5:1、控件 ≥3:1，声明 ratio 与计算不符也报 P1；通知模板必须有 channel/trigger/template/consent/opt_out/dedupe。只读页面不要求 form_friction_report。
11. 生成包检查认知合同：`EXECUTION/COGNITION_CONTRACT.json` 必须绑定当前 `plan_digest`，每个 START 的 brief 必须可派生且非空；回执账本中的 stale/unknown/invalid 回执报 P2；`HANDOFF.json` 携带 brief/索引正文报 P1，命名回执但未声明 `cognition_reload_required=true` 报 P2。`start`/`dispatch` 另行要求该 START 的 `RELIABLE` 回执。
12. 生成包检查反机械化合同：实体字段模板化、Task 1:1 实体、per-Task `execute/read`、模板 oracle、按条数切 Task、UI 路由压缩、单路由收口、缺 AGENTS/CLAUDE/SPEC_POINTER、gate FAIL 但 handoff 无 blockers，均为 P1/P2。规则与错误码见 `references/anti-mechanical-construction.md`。
    **Live/Release（v5.23.0）**：`release_contract` 一旦存在就独立校验，不因 deployment N/A 短路；记录必须由 SYSTEM release gate Task 产出，`order`/`production_gate`/artifact/authorization 完整，production obligations 必须绑定 G-PROD。`release_check` 对 GO 追加 signoff（approver/role/reviewer/SoD）、授权与发布间隔 ≤72h、db_guard（backup/recovery/migration_id；不可逆迁移必须有 rollback）；GO 只接受 `DONE` Task，`REQUIRED` 部署必须声明 required_stages 且已声明发布级阶段必须 required，Production Smoke 是 GO 后证据；`rc_receipt` 必须解析到包内文件或 Evidence Index 记录（内联对象不算回执）并绑定同一 artifact，RC 阶段要求 `fresh_replay`、seed/environment，且按 P0 journey×browser 复核 native first-run PASS（retries/skipped/flaky=0、negative_assertions、报告文件与 sha256）；阶段证据必须是含 artifact_digest/run_id/observed_postcondition 的结构化 JSON；声明的 supply-chain digests 必须进入 release `supply_chain`；编译包的每个 CLOSED_DONE START 必须有可核对的 close gate 回执（文件哈希、receipt_digest、start_id、gate_result）；启用核心 Provider 必须 LIVE_VERIFIED；声明 `release.host_trust.required` 时，release 身份必须有宿主 Ed25519 公钥验证的签名。声明 `provider_negatives_required=true` 时，每个启用 Provider 必须有绑定到实现 Task、oracle 证明“无凭据 fail closed”的负例。`package_scope=TECHNICAL_CONSTRUCTION` 不得宣称产品完成、生产授权或 release GO。

它**不查**代码、测试、浏览器、UX/视觉、性能、部署、Release。那些属于施工/发布阶段。

生成包会把 06.1/06.5/06.7 的质量选择编译进 Task：有 UI 影响时要求 `E2E_BEHAVIOR / A11Y_AUTOMATED / KEYBOARD_FOCUS / LAYOUT_GEOMETRY / VISUAL_PROFESSIONAL_REVIEW`；关键旅程加 `BUSINESS_ORACLE`；结算/复杂表单加 `FORM_FRICTION`；API/DB/事件/AI/安全/性能按 `affected_layers` 加对应族。hardened 包的族由 agent 声明；`build_onepack` 只在 `quality_autofill: true` 或 legacy 非 hardened 包中补 `SPEC_DEFAULT`，`onepack verify` 对缺失必需族报 P1。SYSTEM gate 的质量族和环境必须由项目声明（缺失 P2），生成器不再固定浏览器/环境。包阶段只生成计划/证据槽，不运行、不冒充 PASS。

验证按三层放置，START 数量由本项目 scope 与 `SHAPE.start_planning` 决定：Task-focused 在 Task；START-integrated 在 START 的 `integration_journeys/required_stage_tests`；Fresh local/remote、Staging full、独立 RC、Production smoke、迁移/恢复等系统级门用 `system_gates` 生成独立的晚期 `START_SYSTEM_VERIFY` 和 SYSTEM Task，依赖领域链。`onepack verify` 检查系统门是否存在、是否有层/测试/依赖，shape 声明 release/deployment 却没有系统门时报 P1。质量族同时带 Q01–Q12/V01–V16，acceptance 用 `layer + first_run_due` 绑定；映射见 `references/quality-and-visual.md`。两路发现/Delta/Task 纵切/证据槽见 `references/discovery-delta-evidence.md`；`evidence_check.py` 只做可选施工期证据检查，不是包门禁。

## 4. 包内形态（v6 单一形态）

v6 只有一种施工包：`EXECUTION/SOURCE_INDEX/<source_id>.json` → `build_plan.py` → `ONEPACK_PLAN.json` → `build_onepack.py` → `construction/effective-plan.json` + `construction/starts|tasks/*.md` + `EXECUTION/STARTS|TASKS` 执行 overlay（施工期可变，plan_digest 绑定）。`build_plan` 不读取 `PRD_INDEX`/`TECH_DESIGN_INDEX` 或旧 `source_registry`；没有 `SOURCE_INDEX` 就返回 `SOURCE_INDEX_REQUIRED`。

**历史包只读**：v5.x 及更早的 execution-ledger / effective-plan(legacy) / state-tasks 包只用于 `onepack verify/status` 读取。`begin`、`task-begin`、`start`、`dispatch` 不再接受包内自签的 `LEGACY_EXECUTION_APPROVAL.json`；如确需取证执行，必须由宿主写入 `EXECUTION/AUTHORIZATION.json` 的 GRANTED 记录并绑定冻结计划摘要与 START scope。v6 不迁移旧包，也不生成 `LEGACY_MIGRATION.json`。

## 5. 合同与验收

- 合同按形态：`CURRENT_SPEC/` 或 `contracts/current/` 或 docs 合同；包阶段可以是 DRAFT。
- Acceptance/覆盖矩阵全部 `NOT_RUN` / `UNCOVERED`；真实证据由施工 START 产生。
- 合同/验收深度由 Agent 构建，用户只决定业务事实、预算/高危、是否授权开工。
- 不要求用户审图/做测试验收；施工 Agent 用独立 reviewer Agent 和真实运行证据完成。
- **信任边界**：本 skill 检查 plan/state/evidence 的一致性与漂移，不把有写权限的 agent 的自我声明变成密码学证明。若威胁模型包含“作者主动改写 ONEPACK_PLAN/effective-plan/state/TDD/REVIEW 记录并重算摘要”，宿主必须提供外部信任根（签名 plan digest、受保护 Git ref/commit、append-only receipt 或独立 Runner）；没有外部根时，删除/改写所有可写标记可以使包看起来像 legacy。普通施工默认信任“交付后的 plan/state 不被作者改写”，但仍会拒绝不一致、漂移和未绑定证据。无障碍 wrapper 的“是否 spawn 适配器”是静态代码检查：它证明源码存在调用路径，不证明运行期分支；有写权限的对手可绕过，需外部 runner/信任根。
- **审查身份与语义边界**：`reviewer`/`context_id`/`host_call_ref` 仍是调用者提供的声明文本；严格模式会验证 A/B 不同上下文、候选/证据绑定和内容摘要，但不能证明它来自真实独立 Agent。测试报告只能证明“某个命令产生了可通过格式校验的结果”，不能自动证明断言覆盖了 PRD 的业务不变量；空实现配形式化 JUnit 仍可能通过机械门，必须由真实专业 Reviewer 对需求覆盖与断言质量负责。
- **发布边界**：`release_check` 校验发布记录的身份、RC receipt/P0 journey 矩阵、supply-chain、START close 回执、阶段/Provider 引用、占位符，以及声明时的宿主 Ed25519 签名；有效 GO 记录返回 `RECORDED`，`gate_eligible=false`，不部署、不验证 Provider LIVE、不证明生产 Smoke。真实发布授权、签名私钥与宿主执行属于项目环境，不在记录检查器内。
- `execution_gate.py` 是执行期证据一致性门禁：Task 检查 candidate/TDD/acceptance/A-B 角色/commit；START 检查全部 Task DONE、集成 gate、stage review mode、commits/start_commit/handoff。A/B 角色必须是 A=产品/UX、B=工程/安全；`SPEC/QUALITY` 两轴不替代。它仍标 `gate_eligible=false`/`can_close_*=false`，真实 DONE 仍需宿主 Runner/Git/Reviewer 回执。
- 新包还可声明 `capability_contract`（宿主能力/专业资源采用）与 `change_bindings`（change→Task/START/archive）；`onepack` 检查采用链与 change 边界，不伪造运行。
- 运行时数据必须声明 `runtime_data_policy`：`REAL_ONLY` 表示运行时只使用真实数据，fixture 仅用于 `TESTS_ONLY_ISOLATED` 测试；纯前端静态形态才可用 `STATIC_CONTENT` 并声明真实内容源。
- 外部 Provider 用 `provider_contract` 声明（Resend/R2/AI/支付等各自独立）：必须是 `REAL_CLIENT_IMPLEMENTED`，无凭据时 `NOT_CONFIGURED` + `FAIL_CLOSED`，不得假成功；`LIVE_VERIFIED` 必须有真实 probe/回执。开发期不要求用户提交密钥，但 live 验收保持 `NOT_RUN/ENVIRONMENT_MISSING`，发布门禁单独阻断。
- 有 UI Task 时声明 `ux_design_contract`：设计源、设计系统/Token/组件、基线、外部 UI Skill 采用决策；`UX_CONTRACT`/`UI_CONSTRUCTION_POLICY`/`UX_GATES` 由 build 生成并由 `onepack` 检查。PRD 有设计就吸收并补缺；没有设计就做设计 pass，页面必须来自真实设计输入或 `DESIGN_PASS` 产物。外部 Skill 可选（`mandatory=false`，见 `references/ux-and-prototype.md` §0）。

## 6. 施工/发布（可选，不属于包门禁）

需要继续施工时再看：

- `references/execution-contract.md`：Task 状态机、lease、A/B、Commit、DONE；
- `references/dynamic-plan-and-ownership.md`：多写者、workstream、测试所有权；
- `references/change-lifecycle.md`：OpenSpec 式变更（proposal/delta/design/tasks → validate/archive）；
- `references/ux-and-prototype.md`：施工期 UX/视觉门禁；
- `references/deployment-and-full-system-verification.md`、`references/spec.md §08`：部署/Release/RC/Smoke。

## 7. 命令与文件

```bash
python3 -I checks/build_source_index.py --root . --source-id prd --path docs/prd/PRD.md --kind PRD --print-digest   # 先取得 canonical review content_digest
python3 -I checks/build_source_index.py --root . --source-id prd --path docs/prd/PRD.md --kind PRD --print-review-template  # 生成四字段 review JSON 模板
python3 -I checks/build_source_index.py --root . --source-id prd --path docs/prd/PRD.md --kind PRD --review-ref <review-ref> --review <review.json> --write
# review.json 必须含 reviewer/review_mode/verdict/content_digest；content_digest 用 --print-digest 或模板输出。
# 表格/代码块/注释/分隔线由 parser 标为 EXCLUDED，不带 class/obligation_count；不要手工补成 UNCLASSIFIED。
# 描述性 TECH_DESIGN/API 若全是 UNCLASSIFIED：先 --print-assignments 生成模板，逐条填 class（REFERENCE/MUST/...）与 task_id/case_ids，
# 再用 --assignments 重新 --write；随后新建 intake round 重新准入。--check 也要带同一 --assignments。
python3 -I checks/source_registry_v6.py --root . --write
python3 -I checks/intake_rounds.py review --root . --round R1 --source prd --reviewer <independent> --review-mode INDEPENDENT_AGENT --verdict PASS --write
python3 -I checks/intake_rounds.py create --root . --round R1 --write
python3 -I checks/build_drafts.py init --root .
python3 -I checks/build_drafts.py review --root . --draft prd-derivation --reviewer <independent> --reviewer-context <context> --review-mode INDEPENDENT_AGENT --verdict PASS --write
python3 -I checks/build_drafts.py promote --root . --draft prd-derivation
python3 -I checks/gspec.py write --root .
python3 -I checks/package_round.py run --root . --write      # 轮次控制（会重跑编译/审计/验证，PASS 才导出；--write 必填，无 dry-run）
python3 -I checks/model_index.py --root . --write      # 从 MODEL 生成 F/R/A/S 认知索引
python3 -I checks/model_index.py --root . --review-digest  # 计算 APPLICABILITY.review.content_digest
python3 -I checks/model_check.py --root . --write      # MODEL/ 结构、引用、索引覆盖/FRAS 检查
# R4 台账规则：每个非空块进入 blocks[]，必须是 STATEMENT 或带理由的 EXCLUDED；无模态词也记为 UNCLASSIFIED（待评审），
# 不得静默丢弃。assignments 可写 {"statements": {...}, "exclusions": {BLOCK: "理由" | {reason, owner, decision}}}；
# MUST/SHOULD/COULD 的排除必须给 owner + decision（DEFERRED/REJECTED/NOT_REQUIREMENT/DUPLICATE/MERGED）；
# 无业务声明时用 {"empty_review": {owner, reason}} 记录（intake 记录；该 PRD 不可执行）。coverage_percent 只按已 REVIEWED + 已排除块计算。
# build_plan / build_onepack / onepack 会按 block_parser 从 PRD 源重新推导 blocks[] 并逐块比对（PRD_BLOCK_SOURCE_MISMATCH）：
# 先裁剪台账再编译不能通过；把 schema_version 改成 1.0 不能关闭校验（PRD_INDEX_VERSION）；块/语句的 text、text_truncated、
# source_locator 也按源文件复核；processed_ranges 的 digest/section_ids 由门禁重算（PRD_PROCESSED_RANGE_MISMATCH）；
# 每个 statement 恰好一个块（PRD_BLOCK_ONE_TO_ONE）；非 legacy 包的源文件必须在包根内（PRD_SOURCE_OUTSIDE）。
# PRD 源文件改动而台账未重建报 PRD_SOURCE_DRIFT。
python3 -I checks/build_plan.py --root . --write      # MODEL + PRD 台账 + PLAN_MAPPING → ONEPACK_PLAN（PLAN_BINDING_ONLY）
python3 -I checks/build_domains.py --root . --write   # MODEL + plan + DOMAIN_MAPPING → DRAFT packs：OpenAPI request/response/error/params、事件负载、read model、实体关系/索引、权限条件、acceptance 与 unresolved[]（不伪造评审）
python3 -I checks/build_onepack.py --root . --write   # 生成计划/上下文/账本/state/runner
python3 -I checks/build_onepack.py --root . --check   # 计划与生成物一致
python3 -I checks/build_manifest.py --root .          # 任何 AUDIT_STATUS/gate/receipt 变更后必须最后重算 manifest
python3 -I checks/onepack.py verify --root .          # 唯一包门禁
python3 -I checks/onepack.py status --root .          # 计数/状态
python3 -I checks/onepack.py cognition brief --root . --start START_00       # 读当前 START 的认知 brief
python3 -I checks/onepack.py cognition challenge --root . --start START_00 --write  # 抽样挑战
python3 -I checks/onepack.py cognition attest --root . --start START_00 --answers answers.json --write  # 评分并写回执
python3 -I checks/onepack.py cognition status --root .                     # 各 START + PACKAGE 回执状态
python3 -I checks/onepack.py cognition package-brief --root .              # 整包认知 brief（全部 START/Task/MODEL/合同）
python3 -I checks/onepack.py cognition package-challenge --root . --write  # 整包抽样挑战
python3 -I checks/onepack.py cognition package-attest --root . --answers package-answers.json --write  # 整包回执
python3 -I checks/build_code_index.py --root . --write                      # 源码认知索引（文件/符号/导入/测试）
python3 -I checks/onepack.py cognition code-brief --root . --start START_00  # START 范围内的源码 brief
python3 -I checks/onepack.py run begin --root . --start START_00 --write    # 旧 RUN 生命周期；编译包用 task-begin（不要混用）
python3 -I checks/onepack.py run rework --root . --write                    # REJECT 后回到 ADMITTED，保留历史
python3 -I checks/onepack.py run abort --root . --write                     # 安全中止；运行中的链转 PAUSED
python3 -I checks/onepack.py run freeze --root . --write                    # 冻结候选（工作树+构建输入+运行时）
python3 -I checks/onepack.py run review --root . --role A --verdict PASS --reviewer ctx-a --host-call-ref host-A --write
python3 -I checks/onepack.py run review --root . --role B --verdict PASS --reviewer ctx-b --host-call-ref host-B --write
python3 -I checks/onepack.py run commit --root . --sha <HEAD> --write       # 校验提交内容=冻结候选
python3 -I checks/onepack.py evidence run --root . --task T00 --case A-T00-1 --command "<acceptance cmd>" --artifact evidence/T00/A-T00-1/junit --candidate <frozen digest> --write
python3 -I checks/onepack.py evidence tdd --root . --task T00 --case A-T00-1 [--behavior BEH-DER-001] --phase red --command "<test cmd>" --test-file tests/T00/test.py --test-node tests/T00/test.py::test_case --junit evidence/T00/A-T00-1/red.xml --write
python3 -I checks/onepack.py evidence tdd --root . --task T00 --case A-T00-1 [--behavior BEH-DER-001] --phase green --command "<test cmd>" --test-file tests/T00/test.py --test-node tests/T00/test.py::test_case --junit evidence/T00/A-T00-1/green.xml --artifact evidence/T00/A-T00-1/junit --candidate <frozen digest> --write
python3 -I checks/onepack.py evidence tdd --root . --task T00 --case A-T00-1 [--behavior BEH-DER-001] --phase refactor --command "<test cmd>" --test-file tests/T00/test.py --test-node tests/T00/test.py::test_case --junit evidence/T00/A-T00-1/green.xml --artifact evidence/T00/A-T00-1/junit --candidate <frozen digest> --write
python3 -I checks/onepack.py evidence run --root . --task T00 --case A-T00-1 --command "<same formal test>" --artifact evidence/T00/formal/junit --candidate <frozen digest> --write
python3 -I checks/onepack.py evidence tdd-suite --root . --task T00 --phase red --command "python3 -m pytest tests/T00/test.py --junitxml=evidence/T00/suite.xml" --test-file tests/T00/test.py --junit evidence/T00/suite.xml --case-node A-T00-1=tests/T00/test.py::test_a --case-node A-T00-2=tests/T00/test.py::test_b --case-assertion A-T00-1="<assertion>" --case-assertion A-T00-2="<assertion>" --write
python3 -I checks/onepack.py run task-precommit --root . --task T00 --write   # Git commit 前完整准入
python3 -I checks/onepack.py run task-rework --root . --task T00 --reason "<rejected>" --write
python3 -I checks/onepack.py run task-abort --root . --task T00 --reason "<abort>" --write
python3 -I checks/onepack.py run stage-review --root . --start START_00 --role A --verdict PASS --reviewer ctx-a --summary "<new integration risk reviewed>" --host-call-ref host-A --write
python3 -I checks/onepack.py run task-review --root . --task T00 --role A --verdict PASS --reviewer ctx-a --summary "<what was checked>" --host-call-ref host-A --write
python3 -I checks/onepack.py run task-review --root . --task T00 --role B --verdict PASS --reviewer ctx-b --summary "<what was checked>" --host-call-ref host-B --write
python3 -I checks/onepack.py run task-done --root . --task T00 --write      # Task 准入：证据/TDD/A-B/commit 全部绑定当前候选
python3 -I checks/onepack.py run close --root . --write                     # START 闭合：重新派生 Task 证据+集成验收；CLOSED 只来自证据
python3 -I checks/onepack.py run close --root . --claim-only --reason "legacy migration" --write  # 显式声明 CLOSED_CLAIMED（不推进链）
python3 -I checks/onepack.py run archive --root . --write                  # 归档 CLOSED_CLAIMED/CLOSED_LEGACY/ABORTED，允许重建；claimed START 回到 PLANNED
python3 -I checks/onepack.py run status --root .                            # RUN 状态
python3 -I checks/onepack.py chain plan --root .                            # 校验用户已批准的 CHAIN_PLAN/预算/STOP
python3 -I checks/onepack.py chain start --root . --write                   # 连续链启动（准入第一个 START）
python3 -I checks/onepack.py chain advance --root . --write                 # 当前 RUN CLOSED 后准入下一个 START
python3 -I checks/onepack.py chain status --root .                          # 链状态
python3 -I checks/onepack.py chain pause --root .                           # 暂停
python3 -I checks/onepack.py chain stop --root .                            # 停止
# 执行边界：start/dispatch 只生成上下文与意图；编译包必须走 task-begin/task-freeze/task-review/task-commit/task-done/task-close，run begin 只属于旧 RUN 生命周期。
#
# v6.2 证据平面（新包带 EXECUTION/EVIDENCE_V620.json；旧包无标记保持只读）：
# - run/evidence --write 成功后自动追加 EXECUTION/JOURNAL.jsonl；state/RUN.json 只记 journal_head/journal_seq。
python3 -I checks/execution_journal.py verify --root .          # 链/seq/断尾/state head
python3 -I checks/execution_journal.py replay --root .          # 只读投影
python3 -I checks/execution_journal.py recover --root .         # 备份断尾并恢复有效前缀
python3 -I checks/test_history_check.py write --root . --test-path tests/T00/test.py --runner pytest --node tests/T00/test.py::test_a --owner-task T00 --run-id <run> --commit <sha> --fixture tests/fixtures/x.json
python3 -I checks/test_history_check.py verify --root .         # 已接受测试/夹具/helper 身份
python3 -I checks/test_history_check.py final --root .          # Release 同一测试身份
python3 -I checks/runtime_surface_check.py verify --root . --commit "$(git rev-parse HEAD)"  # 活进程路由 vs OpenAPI
python3 -I checks/build_receipt.py --root . --command "pnpm build" --artifact apps/web/dist  # 当前提交构建回执
python3 -I checks/ownership_check.py verify --root . --require  # API/PAGE/ROUTE/OBJECT/PROVIDER 归属
#
# RUN 证据闭合（v5.15.0）：
# - freeze 要求每个 Task 在自己的 write_paths/test_paths 内有准入增量；只写 README 不能代表 Task 已实现。
# - review 记录 reviewer/context_id/host_call_ref；A/B 必须不同上下文，Task 准入要求宿主调用凭据。
# - 非 legacy 计划必须走 Task-first：task-begin/task-freeze/task-review/task-commit/task-done，每个 Task 独立 commit。
# - evidence tdd 在宿主机真实执行 RED/GREEN/REFACTOR：RED 必须行为失败（本地未实现算 NOT_IMPLEMENTED，
#   外部缺包拒绝为 MISSING_DEPENDENCY），GREEN/REFACTOR 必须在冻结候选上用同一份测试字节通过；
#   GREEN/REFACTOR 是 TDD 证明，不是正式验收；必须再用 evidence run 在冻结候选上执行正式测试。
#   记录测试文件哈希、命令/退出码/输出哈希/候选树/产物哈希；RED 证明写入 EXECUTION/TDD_RED/ 并绑定 digest。
# - 行为级 TDD（v5.30）：reviewed DER 义务生成 behavior；一个行为一个 gate、一个测试节点、一条 RED/GREEN/REFACTOR。
#   一个 gate 覆盖多个行为时必须 --behavior 指定；两个行为共用一个 gate/测试节点会被拒绝（除 shared_review）。
#   无 PRD_DERIVATION 的包保持逐案例 TDD；详见 references/tdd-behavior.md。
# - tdd_case_policy：新编译包由 build_plan.py 写入 ENFORCE（逐案例强制）；迁移/影子包显式设 DERIVED_V1，
#   此时生成 tdd_cases/TEST_MATRIX，但不启用逐案例门禁、逐案例质量和 review 矩阵。EXPLICIT 用计划声明的案例。
#   无策略的旧计划保持 OFF，不会被重编译默认提升；OFF 包的 capsule 不渲染结构化验收字段。
#   DERIVED 只延迟逐案例记录/质量/review，不关闭产物严格校验（junit/db_snapshot/readback 仍按 strict 检查）。
# - evidence tdd-suite 一次套件运行按精确 file::nodeid 提取多个案例的 RED/GREEN；同一 node 不能为两个案例背书，
#   除非 test_matrix 的两行都标 shared=true；ENFORCE/EXPLICIT 下超过 24 案例/Task 是构建错误。
# - 门禁以 JUnit XML 为准重新解析 testcase 状态：记录写 passed 但 XML 是 skipped/missing 会被拒绝；
#   记录里的 status/sha 不能覆盖文件事实。
# - task-precommit 在 Git commit 前跑完整 Task 门禁并写前提交回执；task-commit 必须重新读取该回执文件并核对 kind/task/digest/文件哈希，且从 Task baseline 到该 commit 只允许这一个 commit。
# - task-rework 从 FROZEN/COMMITTED 回到 ADMITTED（保留 history）；从 COMMITTED 返工要求 HEAD 仍等于该 Task commit。task-abort 标记未提交 Task 为 ABORTED，之后可重新 begin；已提交 Task 用 rework 保留 Git 历史。
# - START close 用不可变 chain_anchor + 每个 Task 的合法提交尝试链核对真实祖先序列；提交后返工不会阻断合法闭合，插入未授权 commit 仍被拒绝。
# - stage-review 走同一授权/链准入；支持 REJECT 后修复重审（旧 REJECT 标记 superseded），REJECT 未重审时 close 失败；stage_review_mode=RISK_DERIVED 时按适用安全/数据/并发/恢复风险选择 A/B。
# - 严格证据的产物行必须有 path/exists/sha256/bytes，并按 junit/business_oracle/contract_report/migration_log/security_report/trace 等已知类型校验格式；占位文本（ordinary text / not executed）不能充当结果。产物还必须由本次命令产生（preexisting=false 或 changed_by_run=true）；命令前预置且未改写的文件被拒绝。
# - 文件 mode、软链接目标、重命名两侧和 build/runtime 输入进入候选身份；commit 校验 Git tree 中的 blob 与 mode。
# - evidence run/tdd 与 Coordinator 共用锁；task-review 预览不写回执；task-commit/task-done 可幂等重试；commit/done 的多文件状态写入使用可恢复 journal（下次 Coordinator 动作回滚未完成事务）。
# - 自定义 release.record_path、标准 RELEASE.json 与 G-RELEASE 路径统一发现并检测冲突；release_check 的 GO 记录返回 RECORDED（gate_eligible=false），不是真实发布 PASS。
# - changes_check 以 capability+requirement 作为验证行身份；跨域同名需求必须各自有行，路径引用需真实存在，archive 多文件写入失败时回滚。
# - changes_check 的 TASK-/EV- 引用必须解析真实 TASKS/EVIDENCE 账本：Task DONE/COMMITTED、Evidence PASS，且实现 Task 与 Evidence Task 一致。
# - 阶段审查发现真实 integration tree 变化时，旧 A/B 回执标记 superseded 并保留 history，修复后的新 tree 可重新 A/B；`run task-reopen` 仅允许最后一个 DONE Task 回到 ADMITTED，保留 DONE 提交尝试，重做后可再次 close。
# - 阶段复用 Task 评审时，若成员含安全/数据/并发/恢复风险，START 必须给出 `no_new_stage_risk_reason`，否则 close 返回 `STAGE_REUSE_REASON_REQUIRED`。
# - artifact 语义：junit 必须有真实 testcase；business_oracle 不得是 FAILED/全 false readback；security/axe 不得有未解决高危；contract 报告必须有合同内容与 command；zip/png/jpg 必须有真实 magic。
# - verify_work 兼容 host artifact rows（dict path），START 集成证据兼容 dict 形态的 artifact 行。
# - `run task-review --invoke-reviewer "<cmd>"` 在宿主真实执行 Reviewer 命令，解析其 JSON 并写 `EXECUTION/REVIEW_CALLS/` 回执；Task 设 `review_mode=HOST_CALL_REQUIRED` 时 A/B 必须有匹配的宿主回执（`HOST_REVIEW_RECEIPT_MISSING` otherwise）。
# - 宿主回执是真实执行结果，不是密码学身份证明；Reviewer 命令仍由调用者选择。默认项目仍可使用声明式 Review，B05 仍是宿主/身份边界。
# - task-done 要求 HEAD == Task commit 且候选无未提交源码漂移。
# - task-review 必须带 --summary；回执绑定候选、证据集合摘要和 review_digest，证据或审查内容变更后 commit 拒绝。
# - task-done 重新派生 execution_gate.check_task：TDD/正式测试/验收/覆盖/同候选 A/B；写入 EXECUTION/GATES/TASK-<id>.json。
# - close 重新派生 Task 与 START 集成门（integration_acceptance_id、stage_review_mode、case_run_refs），并要求 Task DONE 回执未漂移。
# - CLOSED 必须 closure_basis=EXECUTION_EVIDENCE 且有 START 闭合回执；旧式声明用 --claim-only 记为 CLOSED_CLAIMED，
#   不推进 state、chain advance 拒绝（CHAIN_CLOSURE_NOT_EVIDENCED）。宿主仍负责真实命令/身份，这是证据一致性门，不是执行证明。
# - 旧包迁移：旧 CLOSED 用 `run close --claim-only --reason` 标为 CLOSED_LEGACY；COMMITTED 先在当前 commit 上 claim
#   （六文件 runtime 不影响 claim），再 `run archive` → `build_onepack --write` → 重新施工。
#   `--allow-executed-rebuild` 仅用于六文件旧 runtime 或无 START 闭合回执的包；evidence-CLOSED 永不重建；
#   ADMITTED/FROZEN/COMMITTED 默认必须 abort/close/archive，claim 后才能重建。
python3 -I checks/onepack.py start START_00 --root .  # 当前 START 上下文（需 RELIABLE 回执）
python3 -I checks/onepack.py dispatch START_00 --root . --write
python3 -I checks/onepack.py doctor --root .
python3 -I checks/changes_check.py validate --root .        # CHANGE 模式：校验变更文件夹
python3 -I checks/changes_check.py verify --root . --change <id>  # 变更完成度/正确性/一致性
python3 -I checks/changes_check.py archive --root . --change <id>  # 默认要求已验证；--allow-unverified 才放宽
python3 -I checks/change_control.py validate --root .      # 测试修订/工具/设计修订/竣工符合性/控制面扩展
python3 -I checks/mode_route.py check --root .             # 模式锁与包结构一致性
python3 -I checks/execution_contract.py verify --root .    # TASKS/ACCEPTANCE 只读投影
python3 -I checks/trace_crosswalk.py validate --root .      # 外部包/多源双向映射
python3 -I checks/impact_contract.py validate --root .      # 消费者影响 vs 排期后代
python3 -I checks/fact_check.py validate --root .           # 执行事实与 factRefs
python3 -I checks/native_inventory.py compare --collection <c.json> --report <r.json>
python3 -I checks/verify_work.py --root .                   # 执行期收敛缺口（可选）
python3 -I checks/review_check.py verify --root . --strict  # 两阶段独立 Review 回执（可选）
python3 -I checks/execution_gate.py task --root . --task <TASK_ID> --write   # Task 证据/A-B/commit 一致性
python3 -I checks/execution_gate.py start --root . --start <START_ID> --require-closed --write  # START 闭合
python3 -I checks/execution_gate.py deployment --root . --write  # 部署阶段独立性/角色/同制品
python3 -I checks/release_check.py verify --root .                  # RELEASE.json 正向校验
# 历史包只读：没有 migration/write 入口；新包从 SOURCE_INDEX 重新开始
python3 -I checks/skill_lint.py --skill-root .              # skill 自身 frontmatter/引用/版本
```

核心文件：`ONEPACK_PLAN.json`、`construction/effective-plan.json`、`construction/starts|tasks/`、`EXECUTION/STARTS|TASKS|COVERAGE|ACCEPTANCE|START_HANDOFFS|JOURNEYS|DEPLOYMENT_CONTRACT|PROVIDER_CONTRACT|DATA_POLICY|UX_CONTRACT|UI_CONSTRUCTION_POLICY|UX_GATES|DEPLOYMENT_INVENTORY|CHANGE_CONTROL`、`HANDOFF.json`、`HANDOFF.md`、`EXECUTION/HANDOFF.json`、`EXECUTION/RUN_STATE.json`、合同目录、`state/STATE.json`、`MANIFEST.*`、`START_HERE.md`、`PACKAGE_MANIFEST.md`、`scripts/onepack.py`。详细模型见 `references/package-model.md`、`references/e2e-and-deployment-model.md` 与 `references/runtime-data-and-external-dependencies.md`。

## 8. 规则

- v6 只对新建包负责；历史包只读存档，不迁移、不重编译、不兼容旧 `PRD_INDEX`/`TECH_DESIGN_INDEX` 写入路径。
- 单一轮次账本是 `EXECUTION/ROUND_LEDGER.json`；不得新建第二套 next/round 状态。`EXECUTION/GATES/SPEC.json` 是唯一 admission 门。
- `tdd_git_mode` 默认按 v6 计划声明为 `DIFF_GUARD`；`execution_profile`/`claims_mode` 是禁用控制字段。

- 未运行、未验证的事项不得写成「已完成/已交付」。
- 无当前 brief 的 `RELIABLE` 认知回执，不得 `start`/`dispatch`；上下文压缩后必须重载 brief 并重签，不得把摘要或旧回执当系统认知。
- `AUDIT_STATUS.md`、团队 gate、观测回执等可变文件更新后，必须重跑 `build_manifest.py`；manifest 与 handoff 必须和当前 gate 同步。
- `PASS/WARN` 是 `LINT_ONLY`，不能关闭 Task/START/Release，也不能证明产品可用。
- 规范歧义写 `CONFLICTS.md`；不私改规范正文。
- 不复制规范正文；本文件只做入口。
