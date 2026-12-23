# 连续 START 链协议（Chain Protocol）

> 依据规范 04.5、05.6：默认用户命令只授权**当前** START；只有存在明确连续执行协议、授权预算和高危操作边界时才可继续。本文件是该协议的项目级实例化。**无本协议 = 单 START 模式。**

## 1. 链授权（用户对具体计划确认；Agent 不得代填）

| 字段 | 必填 | 内容 |
|---|---|---|
| `chain_id / authorization_ref` | 是 | `CHAIN-<project>-<n>`；`granted_by=user`、消息引用（ID+时间）、原文摘录（不改写） |
| `scope / plan_ref / terminal` | 是 | PRD/需求 ID + 交付物；`terminal=PACKAGE_DELIVERED`（不含 RELEASE_GO / LIVE_VERIFIED） |
| `cross_session_continuation` | 是 | 默认 `false`；新会话只续**同一未完成 START** |
| `budget` | 是 | `max_starts / max_tasks / max_commits / max_wall_clock / max_retries_per_gate=1 / max_parallel_writers=1 / allowed_environments`；无预算 = 链模式关闭。`max_parallel_writers=1` 是保守项目默认，不是规范默认；>1 必须证明七类隔离 + 文件认领，否则退回单写者 |
| `high_risk` | 是 | `default: DENY`；`allowed[]` 每项含 `operation / env / object_scope / max_count / reversibility / rollback / approval_ref`；`forbidden[]` 至少含 production_release、real_payment、bulk_notify、irreversible_migration、paid_provider、secret_read、external_write |
| `stop_conditions` | 是 | 至少 §6 的十项 |

## 2. 链计划（START-1 前必须获批）

```yaml
chain_id: CHAIN-...
plan_version: v1
starts:
  - start_id: S1
    objective: <阶段可观察结果>
    included_task_ids: [T1, T2]
    dependencies: []
    integration_boundaries: [API, DB, Auth]
    risk: LOW|MED|HIGH
    high_risk_operations: []
    stop_boundary: <本 START 结束条件>
  - start_id: S2
    ...
```

计划顺序 = 授权顺序。改序、加 START、改交付物 = 新 `plan_version` + 用户重新确认。

## 3. 每个 START 的入口门禁（逐次重跑）

1. 规范快照 `sha256` 一致；PRD/真源无未记录 Delta。
2. 链状态 `ACTIVE`；S_n 是计划中的下一个；预算未耗尽。
3. 上一 START verdict = `CLOSED_DONE`，`integrated_tree / commits / handoff` 可回查。
4. Git HEAD/tree 与上一 START 记录一致；无未归属脏文件；锁/租约已释放。
5. 依赖、环境、Provider、权限按 02.1 复查；缺失记 `ENVIRONMENT_MISSING`。
6. S_n 的 `high_risk_operations` 全部在 allowlist 内，逐项有 `approval_ref`。

任一项失败 → `CHAIN_PAUSE`，不得进入 S_n。

## 4. START 内执行

- Task 仍走 05.1 全状态机与最后独立 Commit；禁止合并成“阶段提交”。
- 集成出现冲突/兼容补丁/新源码修改 → 建受控修复 Task，禁止藏在收口。
- 新需求按 04.6 做范围决策；超出已批 objective 记 `scope_change` 并暂停请用户裁决。
- 高危操作逐次记录对象 ID、幂等键、前后状态、回滚/补偿。

## 5. 每个 START 的闭合（独立记录，禁止批量闭合）

`start_id / verdict(CLOSED_DONE|CLOSED_BLOCKED) / integrated_tree / included_task_commits / integration_coverage / new_or_reused_runs / stage_review_mode / stage_review_basis / stage_reviewer_refs / blockers / handoff_ref / evidence_freshness / stop_time`

- `stage_review_mode` 基于本 START 的集成树**重新判定**，不得继承。
- `REUSE_VALID_TASK_EVIDENCE` 逐边界重算；受本 START 变更影响的旧证据标 `STALE/REVERIFY_REQUIRED`。
- 未豁免 P0/P1 → verdict BLOCKED，链暂停。
- 写 handoff、释放租约、记录 STOP；STOP 是记录点，不等于等用户。

## 6. 必须停下问用户（不得自动继续）

1. 无本协议/无获批计划，或下一 START 不在计划内。
2. 新需求、范围变化、业务/合规/资金决策未决。
3. P0/P1、安全事件、未知外部副作用，或支付/通知/发布状态不明。
4. 高危操作不在 allowlist，或需生产发布/真实交易/不可逆迁移/付费资源。
5. 预算耗尽，或同一门禁重试超限。
6. 证据 `STALE/REVERIFY_REQUIRED` 且影响无法界定。
7. 环境/权限/Provider 缺失导致阶段结论不可信。
8. 规范或项目真源 digest 不一致。
9. 新会话且 `cross_session_continuation=false`：只续未完成 START。
10. 用户要求 Release/部署/生产：链不覆盖，转 08 独立授权。

## 7. 自动继续判定（仅此处可 CONTINUE）

```yaml
from_start: S_n
to_start: S_{n+1}
checks:
  previous_verdict: CLOSED_DONE
  plan_membership: true
  budget_remaining: true
  high_risk_precheck: PASS
  entry_gate: PASS
  no_stop_condition: true
decision: CONTINUE | PAUSE
reason:
```

全真且 S_{n+1} 已在获批计划中才 `CONTINUE`；否则 `PAUSE` 并合并成一个问题请用户裁决。禁止后台/异步继续；用户中途插话即暂停。

## 8. 链级账本（可追溯，不防同权限篡改）

```yaml
chain_id / status(ACTIVE|PAUSED|BLOCKED|COMPLETED|ABORTED) / plan_version
authorization_ref / budget_consumed{starts,tasks,commits,wall_clock}
current_start / current_task
completed_starts: [{start_id, verdict, integrated_tree, commits[], handoff_ref, stage_review_mode, evidence_freshness}]
resume_point: {start_id, last_completed_gate, first_incomplete_gate, candidate_tree, active_leases}
open_findings: [{id, severity, disposition, owner, expiry}]
scope_changes: [{source, decision, impact, approval_ref}]
stop_reason / next_legal_action / last_verified_from{HEAD, tree, time}
```

`status` 只是授权容器，不是 Task/START 生命周期，不能当 07.2 证据或 DONE/GO。`completed_starts` 只追加；修正用新条目。

## 9. 防止「连续」变「跳过门禁」的硬不变量

- 连续 = 多次独立闭合；禁止一次闭合多个 START。
- 每个 START 仍有入口卡 + 05.6 收口 + handoff；缺一即 PAUSE。
- 禁止跨 START 继承 `stage_review_mode`、证据复用或旧 A/B 回执。
- 禁止批量 Task Commit；每个 Task 的 `HEAD^{tree}` 等于其已审 `candidate_tree`。
- 预算剩余不是缩短测试/审查/理由化 N/A 的许可。
- 链授权不覆盖未列明高危操作，也不覆盖 Release GO/LIVE。
- 证据缺失/不确定即暂停；链台账不能替代 run/review/commit。

## 10. 链终点

`PACKAGE_DELIVERED`：计划内全部 START 为 DONE；包级 `coverage_gate`、一条命令启动、真实测试、证据清单、未验证清单通过；生成 release handoff。之后 STOP；Release/Production 按 08.6 重新授权。
