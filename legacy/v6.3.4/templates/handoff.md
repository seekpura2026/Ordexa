# Handoff — `<date / start_id>`

> 机器+人可读的同源交接。接手的第一个动作是验证，不是施工。

## 包身份

- **as_of**：
- **package / version / phase**：
- **package_digest / manifest_verified**：`sha256:<...>` / `PASS|FAIL`
- **audit_mode / result / checked_digest**：
- **checks_last_run**：
- **current_spec_status**：`ABSENT / CONTRACTS_READY / STALE`
- **shape / shape_digest**：
- **inputs_digest / design_baseline_id**：
- **capability_plan_status / na_register_status**：

## 真源与规范

- **master_spec_digest**：
- **project_truth_digest**：
- **PRD_digest**：
- **工程根**：
- **branch / HEAD / tree**：
- **当前工作区脏文件 / 排除项**：

## 链与状态

- **chain_id / plan_version / chain_status**：
- **current_start_index / current_start / start_status**：
- **current_task / task_state / gate**：
- **authorized_scope / authorization_ref**：
- **continuation_mode**：`STOP` / `CHAIN_CONTINUE`（引用 continue decision）
- **budget_consumed**：`{starts,tasks,commits,wall_clock}`
- **resume_point**：`{start_id, last_completed_gate, first_incomplete_gate, candidate_tree}`

## 已完成与未完成

- **completed_start_verdicts**：
- **completed_commit_trees**：
- **integrated_tree / build_digest**：
- **coverage_summary**：`{must_total, covered, partial, deferred, uncovered, unassigned}`
- **failed_or_stale_checks**：
- **reviewer_runs（host_call_ref / context_id / candidate_tree）**：
- **known_external_side_effects**：
- **active_locks / leases**：
- **environment_and_provider_limitations**：

## 冲突、阻塞与禁止

- **conflicts**：`CONFLICTS.md` 中未裁决项
- **blockers**：`BLOCKERS.json` 中 OPEN 项
- **do_not_touch**：受保护路径 / 未授权对象
- **contacts / decision_owner**：用户/法务/运维/安全

## 下一合法入口

- **next_legal_action**：`{id,type,target,preconditions,command,owner}`
- **未获授权时**：`ASK_USER` / `STOP`，不得自动开下一 START。

## 最后可用命令

```bash
sha256sum -c MANIFEST.sha256
python3 -I checks/audit_package.py --mode onboarding
<pnpm install / pnpm dev / pnpm test if implemented>
```

## 外部副作用回查

## 失败补偿 / 恢复步骤
