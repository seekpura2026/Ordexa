# 域合同构建与独立审查（技术深度由 Agent 负责）

> 目的：解决“包有了，但合同深度不够；用户又不应该审技术细节”的问题。
> 用户只负责业务事实、范围、预算、高危、法律和授权；**合同深度、接口形状、测试 oracle、审计修复由 Agent 构建并由独立 Agent 审查**。

## 1. 什么时候做

- L3 `CONTRACTS_READY` 之前，先做 `L3.5 DOMAIN_PACKS_DRAFTED` 和 `L3.6 DOMAIN_PACKS_REVIEWED`。
- 每个 START/能力簇一个 domain pack；不按前端/后端/测试层切。
- 已有 S1 共享合同可复用；domain pack 只补本域，不复制共享合同。

## 2. 角色与隔离

| 角色 | 职责 | 写权限 | 独立性 |
|---|---|---|---|
| `DOMAIN_BUILDER` | 读 PRD/Task/case/现有合同，写本域合同包 | 仅 `CURRENT_SPEC/domains/<domain>/` | 不能审自己的包 |
| `REVIEW_A`（产品/业务/UX） | 对照 PRD 声明、角色、任务、负例，找语义/交互/边界缺口 | 只读；可写 `REVIEW_A.md` | 与 Builder 不同上下文 |
| `REVIEW_B`（工程/安全/数据） | 对照权限、状态机、幂等、账本、Provider、迁移、失败恢复 | 只读；可写 `REVIEW_B.md` | 与 Builder、Review A 不同上下文 |
| `INTEGRATOR` | 主 Agent；合并 registry/traceability、解冲突、跑审计 | 控制面 | 不替代 A/B |

- 一个 domain pack 至少 **1 Builder + 2 个独立 Reviewer**；高风险域（资金/权益/权限/Provider）可加 specialist。
- 评审者不读取 Builder 的自我评价；只看产物 + PRD + Task/case。
- 并行只在写集不相交时启用；共享文件由 Integrator 串行合并。

## 3. Domain pack 最低产物

```text
CURRENT_SPEC/domains/<domain>/
  README.md            # scope, tasks, statements, status DRAFT/REVIEWED
  openapi.yaml         # commands/queries, errors, idempotency, permissions
  entities.json        # or schema.sql; keys/constraints/relations
  events.ts            # typed events
  permissions.yaml     # roles/actions/objects/deny semantics
  read_models.json     # task/role-specific projections
  acceptance.md        # case→command→event→read_model→test_id
  REVIEW_A.md / REVIEW_B.md          # human-readable review
  REVIEW_A.json / REVIEW_B.json      # machine findings; gate input
  FIX_MAP.json                       # P0/P1 -> change -> recheck
  RECHECK_A.json / RECHECK_B.json    # focused recheck after fixes
```

规则：

- **先冻结 `PRD_INDEX` 与 per-domain input，再启动 Builder**；冻结后重编号会造成全域 ID 漂移。旧 intake/旧快照用 `STATEMENT_ALIASES.json` 映射到 canonical ID，合同只引用 canonical ID。
- **覆盖计数必须机器重算**：`README.md`/`acceptance.md`/`manifest.statement_coverage`/`CONTRACT_REGISTRY.covered_statements` 不得手写；`x-source-statements` 只引用本 pack Task 的 statement，跨域用 `x-external-source-statements`/`x-delegates-to`。
- **共享合同也要有 owner/coverage**：`CONTRACT_REGISTRY` 中非 `DOMAIN_PACK` 的共享合同必须有 `owner_tasks`/`covered_statements` 且达到 `CURRENT` 才能 `CONTRACTS_READY`；`DRAFT` + 空 owner 只能停在 L3 之前。
- 每个 P1 修复写 `FIX_MAP.json`（`finding_id/review_ref/change_refs/validation_refs/recheck_ref/status`）；原 Reviewer 写 `RECHECK_A/B.json` 才可把 finding 置 `CLOSED`。`manifest.status` 只能是 `DRAFT|REVIEWED`，`REVIEWED_WITH_LIMITATIONS` 放 `review_status.status`。
- 每个 Task 至少一个 command/query；每个写命令有幂等键、错误码、读回；每个事件有 owner/consumer；每个 read model 有权限范围。
- 不用“一个 Task 一个泛化 `execute`”充数；命令名和字段必须来自 PRD 业务对象/动作。
- UI 任务可以用 route/action 合同，但必须映射到后端命令/读模型，不能只写页面。
- 账本/权益/权限/Provider 域必须有负例 oracle（零佣金、重复核销、越权、未知回执、退款冲正）。
- 合同冲突写 `CONFLICTS.md`；不静默选边。
- `DRAFT` 不是 `CURRENT`；`REVIEWED` 只表示独立评审通过，不表示实现完成。

## 4. 构建流程

```text
domain task IDs + PRD statement IDs + cases
→ Builder 读 PRD/现有合同/负例
→ 写 domain pack（DRAFT）
→ Reviewer A（产品/业务/UX）
→ Reviewer B（工程/安全/数据）
→ Builder 修 P0/P1
→ 聚焦复审
→ Integrator 更新 CONTRACT_REGISTRY / TRACEABILITY / TASKS.contract_files
→ 运行 `python3 -I checks/audit_domains.py --root . --write`
→ PASS/WARN（无 P0/P1）才可进入 L3；FAIL 回到对应机制，不得靠人催
→ 跑 contracts/task-gate 审计
```

- 评审 verdict：`PASS / PASS_WITH_LIMITATIONS / REJECT`；P0/P1 必须修，P2 记录。
- 评审必须写 `REVIEW_A/B.json`（finding 级：class/severity/location/issue/fix/status）；Markdown 只做人读视图。
- 非 legacy review 必须写 `content_digest`，等于 `audit_domains.pack_content_digest(manifest)`（domain_id + 按路径排序的 manifest.files sha256）。review 后改 pack 文件并刷新 manifest，review 仍会 `DOMAIN_REVIEW_CONTENT_STALE`；legacy bootstrap 只作迁移债。
- Fixer 写 `FIX_MAP.json`；原 Reviewer 写 `RECHECK_A/B.json`，只核对 finding 是否 CLOSED。
- 复审只针对修复项 + 受影响合同，不整包重审。
- 没有真实运行证据时，合同只能 `DRAFT/REVIEWED`，不能 `CURRENT` 或 `IMPLEMENTED`。

## 5. 用户边界

用户**不需要**确认：

- 合同字段、命令命名、OpenAPI 路径、DB 约束、事件名、测试命令、review 发现、P0/P1 修复。
- domain pack 先做哪个、并行几个 Agent、用哪个测试工具。
- 合同深度是否“够了”——由 A/B 审查和审计判定。

用户**只需要**决定：

- 业务事实/边界/角色/价值（PRD 未写或冲突）。
- 资金/合同/法律/消费者权益的真实值。
- 预算、高危操作、STOP 条件。
- START 授权、生产发布、真实支付、不可逆迁移。

## 6. 完成判据

- 每个 domain task 有 command/query/read model/permission/event/error/test_id。
- 每个 domain pack 有 A/B 两份独立 review；无 P0/P1；P2 有 owner/到期。
- `CONTRACT_REGISTRY` 的 `owner_tasks/covered_statements/status` 与 pack 一致。
- `TRACEABILITY` 每个 Task 有 domain pack ref；`contract_status` 只能是 `DRAFT/REVIEWED`，不能冒充 `CURRENT`。
- `--mode contracts` 无 P0/P1；`--mode task-gate` 无 P0/P1。
- 仍无实现/测试/部署证据时，包阶段不因 domain pack 升级为 `PACKAGE_DELIVERED`。

## 6.5 机器门禁（L3.6 的硬出口）

`checks/audit_domains.py` 是 A/B 之外的**结构门禁**，不是第三份人工评审：

```bash
python3 -I checks/audit_domains.py --root . --write
```

它必须验证：

- 每个 pack 的必需文件、manifest 哈希、`DRAFT/REVIEWED` 状态；
- `REVIEW_A.md`/`REVIEW_B.md` 存在，`review_status` 为 `REVIEWED*`，`residual_p1=0`，Builder 不自审；
- `EXECUTION/DOMAIN_REVIEWS.json` 与 pack 一一对应，A/B 为 `PASS*`、P1 为 0；
- `CONTRACT_REGISTRY` 的 `owner_tasks/covered_statements` 与 pack 一致；
- 全部 Task、全部 PRD statement 恰好归属一个 pack，无重复/遗漏；
- `TRACEABILITY` 每个 Task 有 pack ref；
- 跨包 `operationId`/权限 action 全局唯一；API 写操作有幂等；UI/release pack 的形态文件齐全。

输出 `EXECUTION/DOMAIN_GATE.json`：

- `result: PASS` → `gate_result: PASS`；
- `result: WARN`（仅 P2）→ `gate_result: PASS_WITH_LIMITATIONS`；
- `result: FAIL`（任一 P0/P1）→ 必须回到 Builder/Fixer/Reviewer，不得进入 L3。

旧包迁移：`checks/bootstrap_domain_reviews.py --root .` 只生成 `legacy_bootstrap=true` 的空 finding JSON；它把“尚未机读化”标成 P2，不伪造 P1 关闭。旧包可把 legacy 作为显式 P2 债务（owner/到期，见 `BLOCKERS.json`），但**新包必须**用 `audit_domains.py --no-legacy`，不得使用 legacy 模式。

P1 严格模式（新包默认）：

```bash
python3 -I checks/audit_domains.py --root . --write --no-legacy --deep
python3 -I checks/lint_domains.py --root . --check all --strict-ownership --strict-acceptance --strict-permissions --strict-state --write
```

`--deep` 会把严格 lint 的 P1 合并进域门禁；两者任一 P1 都不得进入 L3。

- 新包必须有 `REVIEW_A/B.json`、`FIX_MAP.json`、`OWNERSHIP.json`、每个 pack 的 `acceptance.json`。
- `x-delegates-to` 必须是 `domain/operationId`；散文委派在严格模式下 P1。
- 写操作必须有 `x-write-authority`；缺失在严格模式下 P1。
- 旧包可以把这些作为显式 P2 迁移债，但新包不得使用 `legacy_bootstrap`。

生成器（G3）：

```bash
python3 -I checks/integrate_domains.py --root .   # pack -> registry/traceability (MUST run before the gate)
python3 -I checks/audit_domains.py --root . --no-legacy --deep --write
python3 -I checks/lint_domains.py --root . --check all --strict-ownership --strict-acceptance --strict-permissions --strict-state --write
python3 -I checks/refresh_identity.py --root . --write   # source_sha256/capsule_sha256
python3 -I checks/update_status.py --root .       # counts/digest/gate refs; rejects stale gate/lint digests
python3 -I checks/build_manifest.py --root .      # root MANIFEST.sha256
python3 -I checks/build_views.py --root .         # EXECUTION/VIEWS.json
```

四条命令必须幂等；手改 registry/traceability/manifest/计数视为错误。`update_status.py --check`、`build_manifest.py --check`、`build_views.py --check` 用于回归。

门禁是 `STATIC / LINT_ONLY`，不能证明评审独立性、产品正确性或运行可用；但它把“每个包都审过、P1 清零、覆盖不重不漏、跨包不冲突”变成可重复执行的标准步骤。不要靠用户或主 Agent 记忆逐包催办。

## 7. 反模式

- 让用户审合同深度/字段/接口。
- Builder 自己写 `REVIEW_A/B` 或自审。
- 一个 Task 一个泛化 command，没有业务字段和读回。
- 只写 OpenAPI，不写 DB/权限/事件/read model。
- 把 `DRAFT`/`REVIEWED` 写成 `CURRENT`/`IMPLEMENTED`。
- 用 Agent 数量当质量；无隔离并行写同一文件。
- 审查只看格式，不查 PRD 语义、负例和账本。
- 靠用户/主 Agent 逐个催“这个包审了吗、P1 修了吗”；应由 `audit_domains.py` 一次判定。
