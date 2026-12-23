# START — `<start_id>`

- **chain_id / plan_version / plan_index**：
- **授权来源 / 范围 / 有效期**：
- **objective**：
- **included_tasks**：
- **dependencies**：
- **out_of_scope**：
- **integration_journeys**：
- **first_run_journeys**（本 START 首次证明的 Journey）：
- **recheck_journeys**（只复验、不首次证明的 Journey）：
- **test_debt**（已知未跑/未证；不得把关键项留给最终发布）：
- **shared_contracts**（API / Schema / Token / 权限）：
- **environments**：
- **risk**：
- **high_risk_operations**（逐项 approval_ref）：
- **stage_gates**：
- **STOP 边界**：

## 入口门禁

| 检查 | 结果 | 证据 |
|---|---|---|
| 规范快照 digest | | |
| 链状态 / 计划成员 / 预算 | | |
| 上一 START verdict / tree / handoff | | |
| Git HEAD/tree / 脏文件 / 租约 | | |
| 环境 / Provider / 权限 | | |
| 高危 allowlist | | |

## 集成闭合（05.6）

- **integrated_tree / build**：
- **included_task_commits**：
- **consumers / affected_boundaries**：
- **newly executed cases**：
- **first_run_journeys_closed**：
- **integration_gates_due**（`due_start <= 本 START`，未 SATISFIED 即阻断）：
- **test_debt_remaining**（P0/P1/关键 Journey NOT_RUN 不得 CLOSED_DONE）：
- **deferred_first_run**（仅限真实环境独有；需事实理由/owner/到期）：
- **task_review_refs**：
- **case_run_refs**：
- **environment_fingerprint**：
- **reused evidence**（`REUSE_VALID_TASK_EVIDENCE` 条件）：
- **stage_review_mode**：`STAGE_AB_REQUIRED` / `REUSE_VALID_TASK_REVIEWS`
- **stage_review_basis**（本 START 的集成树 + 触发风险，不得继承上一 START）：
- **no_new_stage_risk_reason**：
- **decision_time**：
- **stage reviewer refs**（需要时）：
- **evidence_freshness**：`CURRENT / STALE / REVERIFY_REQUIRED`

## 阻塞与限制

## Handoff / checkpoint

- **handoff_ref**：
- **resume_point**：`last_completed_gate / first_incomplete_gate / candidate_tree / active_leases`

## 收口

- **START verdict**：`CLOSED_DONE / CLOSED_BLOCKED`
- **STOP 时间**：
- **下一唯一合法入口**（需新授权；连续链按 chain 的 CONTINUE 判定）：
