# 自动完成阶梯与 ASK_USER 白名单

> **新包主链见 `references/package-model.md`**：`PRD → 真源/覆盖 → ONEPACK_PLAN → build_onepack → onepack verify/start/dispatch → handoff`。本文件的 L0–L8 是旧全量阶梯/施工协议；包阶段以 `onepack verify` 为准，施工/发布阶段再使用本文件。

> 目的：把“机械的包生成工作”交给 Agent 自动完成，把“真正需要人负责的决定”留给用户。不要让用户逐项确认 capsule、contract、gate、audit 修复这类 Agent 自己应做的事。

## 1. 原则

- **用户只负责业务权威与风险授权**：业务边界、预算、高危接受、合同/法律解释、START 授权、生产发布。
- **Agent 负责包的生产与自检**：SHAPE、CHAIN-PLAN 草案、CURRENT_SPEC、Task capsules、acceptance gates、coverage、capability plan、audits、修复 P0/P1。
- **包草案不需要施工授权**。`AUTHORIZATION.json` 只 gate `ADMITTED`/START 执行，不 gate `SHAPE`/`CHAIN-PLAN`/胶囊/合同草案。用户明确说“做/开工/继续/按包施工”就是 grant：Agent 记录原话、scope、预算和高危边界，不要再让用户填表或二次确认；没有这句话才保持 `AUTHORIZATION=PENDING`。
- **不要问“先做 A 还是 B”**：顺序由本阶梯决定；用户只在阶梯要求“业务裁决/授权”时被询问。
- **不确定的业务事实**：写 `OPEN`/`ASSUMPTION` + owner，不擅自补成事实；不因一个 OPEN 停止所有包草案，除非它阻断语义或资金/权限/法律承诺。
- **域包进度不靠人催**：L3.5/L3.6 的状态由 `EXECUTION/DOMAIN_REVIEWS.json` 与 `checks/audit_domains.py` 判定；P1 未清零、覆盖有缺口、跨包 ID 冲突时，Agent 必须继续修复/复审，不能把“要不要继续”抛给用户。

## 2. 自动完成阶梯

| 层 | 产物 | Agent 自动动作 | 退出条件 |
|---|---|---|---|
| L0 `PRD_REVIEWED` | `PRD_INDEX` / `PRD_INTAKE` / `COVERAGE` / review | 逐章抽取、维度 R/C/N、MUST→Task/case、独立复核、修复 P0/P1 | `review.verdict=PASS/PASS_WITH_LIMITATIONS`；无 P0/P1 |
| L1 `SHAPE_READY` | `SHAPE.json` | 按 surface 证据分类；不默认全栈；记录 absent_surfaces | primary_shape 非 UNDETERMINED；surface 有证据 |
| L1.5 `APPLICABILITY_READY` | `EXECUTION/APPLICABILITY.json` / `docs/APPLICABILITY.md` | 逐机制判 `REQUIRED/CONDITIONAL/N/A`；用户举例只是候选，必须回 PRD/SHAPE 找证据；不把“别人有/用户提了”当 REQUIRED | 每个机制有 reason/trigger/owner/evidence；N/A 有事实理由；CONDITIONAL 有触发条件 |
| L2 `CHAIN_PLAN_DRAFTED` | `CHAIN_PLAN.json` / `TASK_MAP` | 按可观察结果切 Task，按能力簇/DAG/风险切 START；预算/高危/STOP 用 `TBD_BY_USER` 占位 | 所有 Task 恰好属于一个 START；无孤儿 |
| L3 `CONTRACTS_READY` | `CURRENT_SPEC/`（OpenAPI/typed/events/DB/permissions/UX 合同按形态）+ `CONTRACT_REGISTRY.json` | 先写共享合同，再写 Task 合同；标 `authority/source/digest/status/owner_tasks/covered_statements`；写覆盖矩阵 | `--mode contracts` 无 P0/P1；每个共享合同 `owner_tasks/covered_statements` 非空且 `CURRENT`；每个有 A 的 Task 有 `CURRENT` 合同；UI surface 有 UI 合同或事实 N/A；只写一个纵切不算整包 |
| L3.5 `DOMAIN_PACKS_DRAFTED` | `CURRENT_SPEC/domains/<domain>/` | 每个 START 一个 Builder 写命令/查询/实体/事件/权限/read model/acceptance；不复制共享合同；不做泛化 execute | 每个 domain 覆盖其 Task；每个写命令有幂等/读回/错误；合同仍 `DRAFT` |
| L3.6 `DOMAIN_PACKS_REVIEWED` | `REVIEW_A/B` + `EXECUTION/DOMAIN_REVIEWS.json` + `EXECUTION/DOMAIN_GATE.json` + `CONTRACT_REGISTRY`/`TRACEABILITY` 更新 | 独立产品/业务审查 + 工程/安全审查；Builder 修 P0/P1；Integrator 合并；运行 `checks/audit_domains.py --root . --write --deep` + `lint_domains.py --strict-*` + 生成器 `integrate/update_status/build_manifest/build_views` | 机器门禁 `PASS`/`WARN`（无 P0/P1）；每域两份独立 review；覆盖全部 Task / 全部 statement 不重不漏；未运行证据仍不得写 `CURRENT` |
| L4 `CAPSULES_READY` | `EXECUTION/TASKS/*.md` + `TASKS.json` | 每 Task 写 FRAS、scope、RED tests、acceptance commands/oracles/evidence、review requirements | 所有 Task 有 capsule/source_sha/write_scopes/checks；无 scope 越界 |
| L5 `TASKS_READY` | `ACCEPTANCE` / `TEST_OWNERSHIP` / `INTEGRATION_GATES` / `CAPABILITY_PLAN` | 把 case 绑到 gate；写 test ownership、跨 Task gate、能力计划 | `--mode task-gate` 无 P0/P1；case↔gate 无悬空 |
| L6 `CONTROL_PLANE_READY` | `STATE` / `AUTHORIZATION=PENDING` / views / manifest | 生成控制面；审计控制面；修复 P0/P1；**先完成 L3/L4/L5** | `--mode preflight` 无 P0/P1；control-plane 无 P0/P1；所有 Task 已 READY（非 PLANNED）；blockers/state/handoff 同步；gate/lint digest 新鲜。`AUTHORIZATION=PENDING` 是包阶段正确状态，不作为 finding；只有 `start-entry`/`ADMITTED` 才强制真实授权 |
| L7 `PILOT_USABLE` | 一个竖切片 | 选一个 START 做真实 RED/GREEN/证据/双审/集成；**按 SHAPE 判部署适用性**：有可部署运行时才做 Fresh/部署/回滚/Smoke，并从 deployed runtime 导出清单；纯库/CLI/静态前端/文档/设计用该形态等价验证；跑该切片真实 surface×journey×permission×ledger×provider×nonfunctional 矩阵，不套无关矩阵 | 该切片 Task/START 真实通过；适用证据可回查；N/A/CONDITIONAL 有事实理由；不是只写 capsule |
| L8 `AUTHORIZED_START` | `AUTHORIZATION.json` 真实 grant | **只有用户能做**：scope/budget/high_risk/STOP/valid_until | 真实授权写入；Task 才可 ADMITTED |

> `CONTROL_PLANE_READY` 是 **L6**，位于 `CONTRACTS_READY → CAPSULES_READY → TASKS_READY` 之后；它不是 `CONTRACTS_READY` 之前的“控制面已存在”标签。它只证明控制面结构自洽，不是“可施工”。阶段不得跳跃；没有 L3/L4/L5 证据时，`--mode preflight` 必须 FAIL，包不得标 L6。**UX/视觉/浏览器/AT/性能等运行证据属于 L7 施工期，不属于 L6 包阶段；`preflight` 不要求它们，也不把未运行变成用户的待办。**

## 3. ASK_USER 白名单

只有以下情况可以停下来问用户：

1. **业务边界/角色/价值**：PRD 未写、互相冲突、或需要 owner 裁决。
2. **资金/合同/法律**：真实费率、结算、消费者权益、监管时限、合同主体；不能由 Agent 发明。
3. **预算/高危/STOP**：连续 START 的预算、高危边界、STOP 条件；没有确认就只能单 START。
4. **START 授权**：scope、valid_until、allowed/forbidden high-risk；`ADMITTED` 前必须有真实 `AUTHORIZATION.json`。
5. **生产发布/真实支付/不可逆迁移**：永远另行授权。
6. **输入缺失且无法替代**：例如用户工程规范原件、真实 Provider 资质；可以继续做不依赖它的部分，但涉及它的 Task 标 `BLOCKED/OPEN`。

以下**不应**问用户：

- 先做 contracts 还是 capsules、先做哪个 START 的胶囊。
- capsule 的字段怎么填、gate 怎么绑、audit P0/P1 怎么修。
- 用哪个测试命令、哪个文件放哪、FRAS 怎么写。
- 是否要生成某个机械产物；应由阶梯和审计决定。
- 是否要把 `PLANNED` 改成 `READY`（胶囊完成即可 READY；ADMITTED 才需要授权）。
- 合同深度/接口字段/测试命令/Review 发现/P0-P1 修复；由 Domain Builder + 独立 A/B 审查，不问用户。

## 4. 默认决策

| 问题 | 默认 |
|---|---|
| 没有授权 | 继续做包草案；`AUTHORIZATION=PENDING`；不 ADMIT/START |
| 没有预算 | `TBD_BY_USER`；默认单 START；不自动连续 |
| 没有设计稿 | 用产品任务/信息架构/现有设计系统；设计输入缺口记 `OPEN`，不虚构 |
| 没有真实 Provider | 实现真实 client/adapter + 测试级合同桩 + 运行时 `FAIL_CLOSED`；真实联调记 `ENVIRONMENT_MISSING/NOT_RUN`，不得 runtime mock |
| PRD 示例金额/费率 | 视为演示，不是默认政策；真实值由 owner 配置 |
| 多个可选实现 | 选最保守、可验证、可回滚的方案；记录 ADR/决策 |
| 审计 P2/P3 | 记录并继续；P0/P1 必须修 |
| 独立复核 REJECT | 修 P0/P1，再做聚焦复核；不要用“用户确认”替代复核 |

## 5. STOP 条件

- P0 审计/证据失败，且修复需要业务裁决或用户授权。
- PRD/合同/账本冲突，无法在不改变业务承诺的情况下继续。
- 真实资金/权益/生产操作需要授权。
- 用户明确 STOP。
- 连续 START 的预算/高危/STOP 未确认，且下一步是 `ADMIT/START`。

## 6. 交接

每次自动推进后更新：

- `STATE.json`：phase、next_legal_action、blockers、budget。
- `PACKAGE_STATUS.json` / `STARTS.md`：视图。
- `docs/PRD_REVIEW_FINDINGS.md` / `DECISIONS.md` / `OPEN_QUESTIONS.md`：新发现。
- `INDEX_ALIGNMENT.json` / `FRAS_INDEX.json`：Task/合同/代码变化后刷新。

只有进入 **L8** 才向用户要授权；在 L0–L7 用 `ASK_USER` 问机械问题，视为流程缺陷。
