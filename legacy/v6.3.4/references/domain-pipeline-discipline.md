# 域流水线纪律（PRD 冻结 → Domain Builder → A/B → Fix → Recheck）

> 来源：域流水线实测缺口。目的：把“Builder 写合同、A/B 审查、P1 修复、门禁”从主 Agent 记忆变成可重复的流水线。
> 本文件不新增业务门禁；它是 `domain-build-review.md` 和 `prd-intake.md` 的执行补充。

## 1. 冻结顺序（必须）

```text
PRD 原文
→ PRD_INDEX（sections + chunks + statements + task_id + case_ids）
→ 冻结 index digest
→ 生成 per-domain input（D1.json ... Dn.json）
→ 冻结 input digest
→ 启动 Domain Builder（只读冻结输入）
→ 运行 audit_domains/lint_domains
```

规则：

- **PRD_INDEX 未冻结，不得启动 Domain Builder**。冻结后任何 `merge.py`/重新编号都会造成 statement ID 漂移，Builder 的 `x-source-statements`、acceptance、README 全部失真。
- Builder 输入包至少含：`domain_id`、tasks、每条 statement 的 `statement_id/class/text/source_locator/section_id`、相关 PRD 段、共享合同 refs、禁止事项。
- 冻结 input 的 digest 写入 `EXECUTION/DOMAIN_INPUTS.json`（建议）或 `DOMAIN_REVIEWS.json` 的 `input_digest`；Builder/Reviewer 只读该快照。
- 冻结后 PRD/任务变化 → 生成 `PLAN_MIGRATION.json`，重新生成 input 和 alias map；不得静默重编号。

## 2. Statement ID 与 alias

- `statement_id` 由 PRD_INDEX 统一分配；Builder 不得自行编号、不得用“旧 intake ID”作为合同权威。
- 若必须有旧快照/旧 intake，写 `STATEMENT_ALIASES.json`：
  ```json
  {"aliases":[{"old_id":"REQ-0123","canonical_id":"REQ-0456","match":"exact_text+task","source_digest":"sha256:..."}]}
  ```
- 合同 `x-source-statements`、acceptance 只引用 canonical ID；alias 只用于追溯，不进入 registry 覆盖声明。
- `integrate_domains.py` 只从 `PRD_INDEX.statements[].task_id` 生成 registry；任何 pack 引用非本 pack task 的 statement → `x-external-source-statements` 或 `x-delegates-to`，不要放 `x-source-statements`。

## 3. 覆盖声明必须机器重算

- `README.md`/`acceptance.md` 的计数、`manifest.statement_coverage`、`CONTRACT_REGISTRY.covered_statements` 必须从 `acceptance.json` + `PRD_INDEX` 重算；禁止手写“section/statement/union 统计”这类数字。
- 每个 P1/P2/P3 的 finding 必须有 `location` 和可核 `change_refs`；Builder 修复后写 `FIX_MAP.json`。
- `FIX_MAP.json` schema：`finding_id / review_ref / change_refs[] / validation_refs[] / recheck_ref / status(APPLIED|RECHECKED|REVERTED)`。只有原 Reviewer 可把 status 改为 `RECHECKED`。

## 4. 评审/修复/复审状态机

```text
Builder DRAFT
→ REVIEW_A/B (独立上下文)
→ P0/P1 OPEN
→ Builder FIX_MAP (APPLIED)
→ 原 Reviewer RECHECK_A/B
→ finding CLOSED + fix_ref + recheck_ref
→ manifest review_status REVIEWED_WITH_LIMITATIONS
→ audit_domains --deep --no-legacy
```

- Reviewer 只能关闭自己提出的 finding；Builder 不得代写 `REVIEW_A/B` 或 `RECHECK_A/B`。
- `REVIEW_X.json` 的 P0/P1 若 `CLOSED`，必须同时有 `fix_ref` 和 `recheck_ref`；`WAIVED` 对 P0/P1 无效。
- `RECHECK_X.json` 的 `reviewer`/`reviewer_context` 必须与原 Review 一致；`review_ref` 指向原 Review。
- 全部 P1 CLOSED 才能把 Review verdict 改为 `PASS_WITH_LIMITATIONS`/`PASS`，receipt 改 `APPROVED`；否则保持 `REJECT`/`REJECTED`。
- `manifest.status` 只能是 `DRAFT|REVIEWED`；`REVIEWED_WITH_LIMITATIONS` 放在 `review_status.status`，不要放进 `manifest.status`。

## 5. 审核并发与批量编排

- 一个域至少 1 Builder + 2 独立 Reviewer；高风险域可加 specialist。
- 主 Agent 可批量派发，但必须：
  1. 先冻结输入；
  2. 记录每个 Reviewer 的 `context_id / agent_run_id / host_call_ref`；
  3. 等 A/B 都完成后才进入 Fix；不要用一份 Review 代替两份；
  4. P1 修复后只让原 Reviewer 做 focused RECHECK，不做整包重审。
- 宿主并发上限（如 20 个子 Agent）应作为预算约束：先派 Builder，再派 A/B，再派 Fix/RECHECK；不要同时启动超过上限的域。
- 批量消息必须带 finding id、精确文件/operation、修复要求、禁止改其他域；否则 Builder 会“顺手重写”并引入新回归。

## 6. 反模式（实测）

- 先启动 Builder，后又重生成 PRD_INDEX / 重编号 statement → 全域 ID 漂移。
- Builder 用旧 intake 与 final index 的并集，README 声称“全覆盖” → A/B 必拒绝。
- Builder 在 `x-source-statements` 引用其他域的 statement → `DOMAIN_PACK_STATEMENT_UNREGISTERED`。
- 用手写计数替代机器计数；用 `REVIEW_A.md` 散文替代 `REVIEW_A.json`。
- Reviewer 把 P1 标 CLOSED 但忘记改顶层 verdict/receipt；或 Builder 把 `FIX_MAP` 写成 `RECHECKED`。
- 用 `manifest.status=REVIEWED_WITH_LIMITATIONS`（只允许 DRAFT/REVIEWED）。
- 跨域 `Approval.decide` 等同名 operationId → 全局唯一性失败；按域加前缀（如 `CatalogApproval.decide`）。

## 7. 最小机器检查

```bash
python3 -I checks/lint_domains.py --root . --check all \
  --strict-ownership --strict-acceptance --strict-permissions --strict-state --write
python3 -I checks/audit_domains.py --root . --no-legacy --deep --write
python3 -I checks/integrate_domains.py --root .
python3 -I checks/update_status.py --root .
python3 -I checks/build_manifest.py --root .
python3 -I checks/build_views.py --root .
```

`audit_domains` 的 `PASS/WARN` 只说明结构/证据一致，不证明产品正确；A/B 的语义结论仍是必需。
