# 独立团队审计（包生成后自动执行）

> 目标：包生成后不等用户，自动拉起多个独立审计上下文，分别检查源覆盖与双源绑定、Task 纵切、验收、START 可执行、安全/发布、UX 与 E2E/发布链；P0/P1 清零后才允许 handoff 或 START。

## 1. 角色与范围

| 角色 | 必选条件 | 检查范围 | 核心问题 |
|---|---|---|---|
| `PRD_COVERAGE` | `PRD_ONLY` / `DUAL` | PRD section + statement | 是否真读原文；MUST 是否有 Task/case；条件、例外、否定、表格列是否被摘要掩盖；是否漏跨域义务 |
| `SOURCE_COVERAGE` | `TECH_DESIGN_ONLY` | TECH_DESIGN section + statement | 技术设计是否逐条读完；MUST 是否有 Task/case；约束、失败路径、幂等/顺序/拒绝条件是否遗漏 |
| `SOURCE_INTEGRITY` | `DUAL` | TECH_DESIGN↔PRD 绑定 | 每个技术条款是否有明确绑定；是否有未绑定 MUST、未知条款、重复绑定或未关闭冲突 |
| `DOMAIN_ARCH` | 全部模式 | 全部领域 Task | 是否一个可观察结果；`slice_basis` 是否成立；依赖/写集/事务/共享 Schema/Provider 是否冲突；消费者是否有唯一归属 |
| `TEST_ACCEPTANCE` | 全部模式 | 全部领域 Task + 全部 gate | oracle 是否可观察可回查；正/负/恢复/权限/并发是否有具体断言；START 集成 journey 是否覆盖跨 Task 交互 |
| `EXECUTION_START` | 全部模式 | 全部 START + 领域 Task | 只看 START/Task 上下文能否施工；命令/路径/依赖/环境/STOP 是否可解析；START 是否可独立闭合 |
| `SECURITY_RELEASE` | 全部模式 | 全部 Task + START | 保护路径/密钥/生产配置；权限/越权/敏感数据/不可逆迁移/发布回滚；是否把生产动作伪装成普通 Task |
| `UX_DESIGN` | `PRD_ONLY` / `DUAL`；`TECH_DESIGN_ONLY` 有 UI Task 时 | UI Task | 旅程/状态/错误/空/加载/未知态；a11y/键盘/触控/几何/视觉；设计基线与组件复用 |
| `E2E_RELEASE` | `PRD_ONLY` / `DUAL`；`TECH_DESIGN_ONLY` 有 UI Task、旅程或部署 `REQUIRED` 时 | 领域 Task + START + gate + journey | E2E binding/owner/deferral；Fresh/Staging/RC/Release/Production 同制品、同授权、真实证据 |

每个角色由一个 **fresh context / 子 Agent** 执行，只读包和 PRD，只写自己的 receipt；角色产出是审计记录，用户签字仍按授权/发布协议单独取得。

## 2. 自动链

`build_onepack.py --write` 会复制 `scripts/team_audit.py`、写 `FINALIZE_STEPS.json` 和包结构；它不生成审计计划。`finalize_package.py --phase build` 的 `team-audit-prepare` 步骤（即 `team_audit.py prepare`）生成：

1. `EXECUTION/AUDIT_PLAN.json`；
2. 每个必需角色的 `EXECUTION/AUDIT_PACKETS/<ROLE>.md`。

主 Agent 随后自动执行，不询问用户：

```bash
python3 -I scripts/finalize_package.py --phase build   # 跑到 team-audit-prepare
# 或单独运行：python3 -I scripts/team_audit.py prepare --root .   # 可重复；不覆盖 receipt
# 按 AUDIT_PLAN.roles 为每个 role 启动一个 fresh 子 Agent：
#   把 packet 路径交给它；它只写 EXECUTION/AUDIT_RECEIPTS/<ROLE>.json
python3 -I scripts/team_audit.py verify --root . --write
python3 -I scripts/team_audit.py report --root .
```

`verify --write` 生成：

- `EXECUTION/TEAM_AUDIT_GATE.json`：`PASS / PASS_WITH_LIMITATIONS / FAIL`、角色、context、P0–P3、缺失角色、覆盖计数；
- `EXECUTION/TEAM_AUDIT_REPORT.md`：角色表、发现、错误。

## 3. Receipt 要求

每个 receipt 至少：

```json
{
  "schema_version": "2.0",
  "role": "PRD_COVERAGE",
  "reviewer_context": "audit-prd-<unique>",
  "principal_id": "audit-prd-<principal>",
  "host_call_ref": "<host agent_call/run id>",
  "reviewed_at": "2026-11-25T00:00:00Z",
  "plan_digest": "sha256:...",
  "plan_semantic_digest": "sha256:...",
  "role_scope_digest": "sha256:...",
  "reviewed_fact_ids": ["STATEMENT:prd:PC-..."],
  "reviewed_sections": ["SEC-..."],
  "reviewed_statements": ["PC-..."],
  "reviewed_tasks": [],
  "reviewed_starts": [],
  "reviewed_gates": [],
  "findings": [
    {"severity": "P0", "code": "...", "ref": "SEC/PC/Task", "issue": "...", "fix": "..."}
  ],
  "dispositions": [
    {"code": "<machine finding code>", "decision": "CONFIRMED|REFUTED", "reason": "..."}
  ],
  "verdict": "PASS|PASS_WITH_LIMITATIONS|REJECT",
  "limitations": []
}
```

`prepare` 会运行完整的确定性 `onepack verify --pre-audit`（计划/合同/覆盖/验收检查；跳过 team audit、cognition 与执行态门禁），把全部 P0/P1 写入 `AUDIT_PLAN.json.machine_findings` 和每个 packet；每条按 `(code, where)` 标识，必须在某个 receipt 的 `dispositions` 里被 CONFIRMED 或 REFUTED，REFUTED 必须写理由，CONFIRMED 的 P0/P1 直接使审计 FAIL。`e2e_harness` 本身是 `E2E_RELEASE` 的叶子事实；该角色的 packet 明确要求复核共享 harness、journey 可执行性与 Staging/RC P0 覆盖。

`team_audit.py verify` 检查：

- 必需角色齐全；receipt 的 `role` 匹配；`reviewer_context` 非空、唯一、不等于 `builder_context`；
- receipt 必须有 `principal_id` 与 `host_call_ref`/`agent_run_id`，且 principal 不等于 builder；
- `plan_digest` 与当前有效计划一致；receipt 覆盖该 role 的全部 scope ID，不能少、不能引用未知 ID；
- 2.0 receipt 的 `role_scope_digest` 必须等于该角色当前叶子事实 digest，`reviewed_fact_ids` 必须逐项覆盖；1.0 receipt 在 2.0 包中直接拒绝（`RECEIPT_LEGACY_SCHEMA`）；混合 schema 使 gate 返回 `FAIL`，`onepack` 报 P1 `TEAM_AUDIT_LIVE_FAILED`；
- verdict 不能 `REJECT`；P0/P1 不能存在；P0/P1 必须带 `ref`；
- `AUDIT_PLAN.json.machine_findings` 的每条 `(code, where)` 必须被某个 receipt disposition；缺失时报 `AUDIT_MACHINE_FINDING_UNDISPOSITIONED`；CONFIRMED 的 P0/P1 报 `AUDIT_MACHINE_FINDING_CONFIRMED` 并 FAIL；
- 聚合后写入 gate；任何缺失/过期/P0/P1/未 disposition 的机器发现 → `FAIL`。

## 4. 门禁

- `onepack.py verify` 对生成包要求 `EXECUTION/TEAM_AUDIT_GATE.json` 为 `PASS` 或 `PASS_WITH_LIMITATIONS`，plan digest 必须匹配；缺失/失败/过期 → `TEAM_AUDIT_MISSING/FAILED/STALE`。
- `onepack.py start` / `dispatch` 在生成包上同样要求审计已通过；未通过 → `TEAM_AUDIT_NOT_PASSED`。因此“包能开工”包含“独立团队审计已覆盖 PRD 与 START”。
- 审计是静态语义审查，不运行产品、不证明业务正确；但它把“谁读了哪些 section/Task/START、发现了什么、怎么修”变成可机器检查的记录。
- 审计 receipt 仍可能被伪造；`reviewer_context` 只是上下文标识，不是密码学证明。高风险/生产按 07 的宿主回执/独立账号要求执行，不能把本 gate 当强隔离证明。
- P2/P3 进入 `EXECUTION/AUDIT_BACKLOG.json`，每条必须有 owner/due；安全/发布相关 P2 记 `release_blockers`，`release_check`/`export_package` 会阻断 GO/导出。
- 角色按源模式：PRD_ONLY 为 `PRD_COVERAGE`、`DOMAIN_ARCH`、`TEST_ACCEPTANCE`、`EXECUTION_START`、`SECURITY_RELEASE`、`UX_DESIGN`、`E2E_RELEASE` 共 7；TECH_DESIGN_ONLY 为 `SOURCE_COVERAGE`、`DOMAIN_ARCH`、`TEST_ACCEPTANCE`、`EXECUTION_START`、`SECURITY_RELEASE`，有 UI Task 时加 `UX_DESIGN` 与 `E2E_RELEASE`，有旅程或部署 `REQUIRED` 时加 `E2E_RELEASE`；DUAL 增加 `SOURCE_INTEGRITY` 共 8。

## 5. 自动修复循环

`verify` 返回 `FAIL` 时：

1. 按 findings 的 `ref` 回到 PRD/Task/START/合同修复；
2. 计划变更必须写 `plan_migration`（见 `dynamic-plan-and-ownership.md`）；
3. 计划变更后重跑 `finalize_package.py --phase build`：只有其中的 `team-audit-prepare` 步骤会调用 `team_audit.py prepare`，单独的 build 不生成审计计划。需要局部复审时直接运行 `team_audit.py prepare --delta`，只有 `scope_digest` 变化的角色标 `CHANGED`；未变角色可复用 receipt，变的角色必须重审；
4. P0/P1 清零后 `verify --write` 为 PASS/PASS_WITH_LIMITATIONS，才允许 `onepack verify` 通过和 `start`。

不因审计失败询问用户“是否继续”；只有 PRD 业务歧义、资金/权限/不可逆/生产发布等高风险决策才按规范升级给用户。

## v6
- Findings carry `finding_id`, `status`, `fix_ref`, `recheck_ref` and `reviewer_context`; only OPEN findings count. A CLOSED P0/P1 needs both refs, and each ref must resolve to a package file, an Evidence/Review record, or `git:<sha>`.
- `team_audit.py verify --round R<n>` archives the gate under that round; the round controller always passes its current round so a later audit cannot overwrite the previous round's evidence.
- P0/P1 cannot be WAIVED; P2/P3 need owner/due.
- A cross-role CONFIRMED/REFUTED split becomes a `conflict_id` and needs an independent adjudicator in `EXECUTION/AUDIT_ADJUDICATIONS.json`.
- A missing receipt beyond `max_role_wait_seconds` reports `ROLE_TIMEOUT`; gates are archived per round under `EXECUTION/AUDIT_ROUNDS/`.
