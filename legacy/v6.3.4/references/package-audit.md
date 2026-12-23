# 包级审计与 10 分钟 onboarding

> **核心包门禁是 `checks/onepack.py`（配合 `build_onepack.py`）**，见 `references/package-model.md`。v6 clean-cut 已删除 `audit_package.py`；历史包只读，仅可用 `onepack verify/status` 查看，不再有第二套 15 模式门禁。

> 包级审计只证明**结构/合同完整性**，`evidence_level: STATIC`。它不能关闭 Task/START/Release，也不能证明产品可用。

## 1. 10 分钟 onboarding（15 问由 Agent 核对；脚本只自动覆盖一部分）

| # | 问题 | 期望来源 | 通过标准 |
|---|---|---|---|
| 1 | 包名、版本、包级状态、包 digest？ | `PACKAGE_STATUS.json` / `STATE.json` / `MANIFEST.sha256` | 字段齐全；digest 可复算；视图与 STATE 一致 |
| 2 | 几个 START/Task/Must？当前 START？ | `STARTS.json` / `TASKS.json` / `COVERAGE.json` | 计数一致；当前 START 唯一 |
| 3 | 当前链状态、当前 Task、当前门禁？唯一权威？ | `STATE.json` | 单一值；其他文档只做视图 |
| 4 | 谁在何时批准了什么？范围/预算/有效期？ | `AUTHORIZATION.json` | 有引用/原话/scope/预算/valid_until/plan_digest |
| 5 | 下一合法动作？前置/命令/owner？ | `STATE.next_legal_action` + capsule | 唯一动作；有命令或明确 ASK_USER |
| 6 | 哪些 Must 未覆盖？owner Task 的 capsule 在哪？ | `COVERAGE.json` + `TASKS.json` | 全部映射；每个 owner Task 有 capsule |
| 7 | 哪些不能做？哪些路径受保护？能写哪里？ | `POLICY.json` / `AGENTS.md` | deny/protected 机读；scope 不与 protected 相交 |
| 8 | 某门禁如何算通过：命令/oracle/证据格式？ | `ACCEPTANCE.json` / `SCHEMAS/evidence.schema.json` | 可执行命令、断言/阈值、可机读证据 |
| 9 | 如何验证包完整性，能否发现篡改/矛盾？ | `checks/onepack.py verify` + manifest | 正例 PASS；篡改/矛盾负例 FAIL；脚本输出 `LINT_ONLY`，不能关闭 Task/START/Release |
| 10 | 如何记录进度、写证据、交接？ | `AGENT_PROTOCOL.json` / `HANDOFF.md` / schema | 不问人即可产出合法 handoff |
| 11 | 项目形态是什么？哪些产物/测试 N/A？理由？ | `SHAPE.json` / `NA_REGISTER.md` | primary/secondary/absent 有证据；N/A 有 reason_code + 批准 |
| 12 | PRD 附带了哪些原型/设计/代码输入？保留级别？ | `INPUTS.json` / `prototype_refs.json` | 来源/digest/许可/can_prove 齐全；`retention` 已裁决；临时原型无假合同 |
| 13 | 设计方向/基线是否批准？ | `DESIGN_BASELINE.md` | 方向 A/B + Review A + baseline_id；截图不是基线 |
| 14 | 选了什么 Skill/组件/工具？实际调用了吗？ | `CAPABILITY_PLAN.json` | 采用状态链 + 调用引用 + 产物/运行证据 |
| 15 | 发布链如何按形态映射？ | `SHAPE.release` / `release.md` | Web/registry/store/device/firmware 映射，不强造云 |

## 2. 审计模式（实现程度必须如实标注）

| 模式 | 自动检查（当前基线） | 仍需 Runner/独立 Agent/后续实现 |
|---|---|---|
| `prd` | PRD Intake、PRD 输入 digest、COVERAGE 全行、UNCLASSIFIED=0、SHAPE 已分类、决策/开放问题 | 语义正确性仍需独立需求复核；静态脚本不能理解全文 |
| `onboarding` | 必需文件、STATE/AUTH/STARTS/TASKS/COVERAGE/ACCEPTANCE/INTEGRATION_GATES 的关键不变量；输出 Q1–Q15（Q9/Q15 标 MANUAL） | 真实执行/证据内容/发布环境仍需 Runner 或独立 Agent |
| `shape` | `primary_shape`、surfaces、artifacts/tests 的 R/C/N 与 owner/runner/case_ids | 动态预算/错误形态负例仍未完整自动检查 |
| `inputs` | 来源/digest/license/security/authority/can_prove/cannot_prove/retention 字段；HTML/Figma 缺 retention 报错 | 外部脚本/许可真实性仍需人工核对 |
| `capability` | 四类 mode、adoption 状态/产物/调用、host 状态与 HOST_PROVEN refs、plans[] 索引 | 全链真实性、跨 Task 历史仍需项目记录 |
| `control-plane` | ID/引用/状态冲突/租约/workstream 结构；blockers 同步；phase 前置；gate/lint digest 新鲜度；占位符；STARTS.md 视图 | 评审独立性/语义仍靠 A/B；静态脚本不能替代运行 |
| `preflight` | ADMIT 前的全量控制面检查：task-gate（含 PLANNED 结构检查）、contracts、integration gates、blockers、phase、gate/lint digest、占位符、视图；任一 P0/P1 不得授权 | 仍需真实运行/证据；preflight PASS 不等于产品可用 |
| `contracts` | 按形态要求 openapi/entities/routes/components/tokens/states/content/prototype_refs/ai/device/data/domain/cli|sdk；缺失需 N/A；prototype authority/retention/digest；`owner_tasks`/`covered_statements` 非空、共享合同 CURRENT | authority/PRD 逐条交叉引用仍需独立 Reviewer Agent |
| `domains`（独立脚本） | `checks/audit_domains.py`：pack 必需文件/哈希、A/B 证据、`residual_p1=0`、Task/全部 statement 恰好归属一个 pack、registry/traceability 同步、跨包 operationId/action 唯一、写操作幂等 | 不证明评审独立性/语义正确性；`PASS/WARN` 仍 `can_close_*=false` |
| `ux` | **施工期模式，不在 `preflight`/`onboarding` 中执行**；DESIGN_BASELINE、UI_CONSTRUCTION_POLICY、DELIVERY_HANDOFFS、UX_GATES G0–G12/V01–V16；PASS/AGENT_REVIEWED 必须有证据/reviewer，IMPLEMENTED 必须有文件/owner/browser test | 真实截图/AT/审美由施工 Agent/宿主执行，并由独立 `REVIEWER_AGENT`/`VISION_AGENT` 复核；**不是用户作业**；静态脚本不能审图；包阶段只要求 UI 合同/设计输入，不要求运行这些门禁 |
| `start-entry` | 授权、撤销、上一 START、入口门禁、scope、预算、高危 | 环境/Provider 真实探测未实现 |
| `task-gate` | capsule `source_path/source_sha256`、scope、test_paths⊆grant、共享测试 owner、commands/oracle/required_evidence、DONE 证据/AB/history、receipts；PLANNED 也做结构检查 | 真实测试/Commit Tree 仍需 Runner/Git 校验 |
| `start-close` | CLOSED_DONE、task_ids 成员、05.6 字段、阶段审查、门禁 | 真实集成树/证据同源仍需 Runner/Git |
| `handoff` | `HANDOFF.md` 存在；`HANDOFF.json` 的 current/next action/blockers 与 STATE 对齐（blockers 同步在 preflight/control-plane 执行） | 包身份/resume point 仍靠生成器；真实运行不证明 |
| `package-delivery` | coverage/交付状态、门禁、PACKAGE_DELIVERED 声明降级为提示 | 真实证据全链、handoff、全部 START 闭合未完整实现 |
| `release` | `RELEASE.json`、`authorization_ref`、`rc_receipt`、same_artifact、stages、Smoke、rollback | 真实制品/环境仍需 release runner |

**域包门禁**：`python3 -I checks/audit_domains.py --root . --write --deep`。只有 `result=PASS/WARN` 且无 P0/P1 才能进入 L3；`FAIL` 必须回到对应 Builder/Fixer/Reviewer。输出 `EXECUTION/DOMAIN_GATE.json`，其中 `gate_result=PASS/PASS_WITH_LIMITATIONS`，但仍是 `LINT_ONLY`。

**深度 lint**：`python3 -I checks/lint_domains.py --root . --check all --write`。输出 `EXECUTION/DOMAIN_LINT.json`；P1 必须进入 Fixer/复审，P2 记录 owner。它是启发式，不替代 A/B。

**生成器回归**：

```bash
python3 -I checks/integrate_domains.py --root .
python3 -I checks/audit_domains.py --root . --no-legacy --deep --write
python3 -I checks/lint_domains.py --root . --check all --strict-ownership --strict-acceptance --strict-permissions --strict-state --write
python3 -I checks/refresh_identity.py --root . --write
python3 -I checks/update_status.py --root .
python3 -I checks/build_manifest.py --root .
python3 -I checks/build_views.py --root .
python3 -I checks/update_status.py --root . --check
python3 -I checks/build_manifest.py --root . --check
python3 -I checks/build_views.py --root . --check
```

`integrate_domains.py` 必须先于 `audit_domains.py`：registry/traceability 是域门禁的输入。`update_status.py --check` 现在会拒绝与当前包 digest 不一致的 `DOMAIN_GATE`/`DOMAIN_LINT`；过期门禁必须重跑，不得沿用。`build_manifest.py` 只收不可变快照（排除全部 `EXECUTION/` 与 `docs/states/`），不得把 `AUTHORIZATION/HANDOFF/CAPABILITY_PLAN/TEST_OWNERSHIP` 等可变账本算进 manifest。

新包必须 `audit_domains.py --no-legacy`；旧包的 `legacy_bootstrap` 只能作为显式 P2 债务，before first ADMITTED 前处理。

**负例回归**：运行 `python3 -I checks/fixtures/run_fixtures.py`；模板自带 19 个负例，必须全部通过。`audit_domains.py --self-test` 另带 22 个域门禁自检（覆盖缺 review、P1 残留、哈希过期、覆盖缺口、跨包重复 operationId 等）。

**重要**：`onepack.py verify` 是 `LINT_ONLY`。`result=WARN` 只表示没有 P0/P1，但仍 `gate_eligible=false`、`can_close_*=false`；任何静态 PASS 都不能关闭 Task/START/Release。

## 3. 必须能拒绝的负例

- 篡改 `MANIFEST.sha256` 或包内文件；
- `STATE` 与 `STARTS/TASKS/COVERAGE` 计数/状态冲突；
- 当前 Task 缺 capsule；
- Task `write_scopes` 与 `protected_paths` 相交；
- `acceptance.commands` 为空或只有标签；
- 空 JUnit、全 skip、`echo PASS`、旧截图、Mock 当 LIVE、runtime mock/demo fallback；
- `UNCOVERED/NOT_RUN/SIMULATED/STATIC` 被计为 PASS；
- 无授权却出现 `RUN_TASK`；
- 视图文件自己声明“当前状态”；
- 错误形态：纯前端带服务端 SQL/permissions、纯 API/CLI 带浏览器视觉、AI 无 eval、IoT 无设备矩阵、数据无对账；
- 把 `ENVIRONMENT_MISSING/NOT_RUN/BLOCKED/DEFERRED/SIMULATED` 写成 N/A；
- 把原型当成品、截图当基线、设计稿当业务真源、Skill 安装/阅读当采用；
- domain pack 由 Builder 自审、没有独立 A/B、或把 DRAFT/REVIEWED 写成 CURRENT；
- 临时原型被复制进包、`prototype_refs` 标 `authoritative`、`PROTOTYPE_ONLY` 自动进 Task；
- 硬编码 Skill 名或固定 START/Task 数量作为合同默认。

## 4. 输出格式

```json
{
  "kind": "STRUCTURE | CONTRACT | MIXED",
  "evidence_level": "STATIC",
  "audit_class": "LINT_ONLY",
  "gate_eligible": false,
  "can_close_task": false,
  "can_close_start": false,
  "can_close_release": false,
  "mode": "onboarding",
  "checked_digest": "sha256:...",
  "result": "PASS | WARN | FAIL",
  "findings": [{"id":"...","severity":"P0-P3","path":"...","issue":"...","fix":"..."}],
  "limitations": ["不证明产品运行/测试/审查/发布"]
}
```

`STRUCTURE/CONTRACT PASS` 不是 Task DONE / START DONE / Release GO 的证据；真实门禁仍由 Runner、A/B、Commit、业务 Oracle 与发布授权决定。

## v6
- Audit order: G-SPEC admission, claim leaf view, evidence digest/origin, team audit findings/conflicts, round ledger, export control manifest.
- `onepack status --claims` reports duplicate/unowned/unbound/stale/reused leaves without creating `CLAIMS.json`.
- `EXECUTION/GATES/SPEC.json`, `EXECUTION/ROUND_LEDGER.json`, audit rounds/adjudications and START packets are control files.
- Historical packages are read-only evidence; do not treat their failures as v6 acceptance input.
