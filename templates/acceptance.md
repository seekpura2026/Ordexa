# Acceptance — `<task_id / run_group>`

- **chain_id / start_id**：
- **plan_ref**（`acceptance-plan.md` 版本与冻结时间）：
- **candidate_tree（git_tree）**：
- **build_inputs_digest[]**：
- **runtime_file_manifest**（文件 → 摘要；必须覆盖测试实际读取的源码/配置/生成物）：
- **build_digest**：
- **environment_id / seed**：
- **frozen_at / tested_at**：

## Checks

| case_id | source_id | risk | technique | command | run_id | started/ended | exit | tests_run/skipped | assertion | observed | result | evidence_level | capability_ref | dependency_realism | report_digest |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| | | | | | | | | | | | `PASS/FAIL/BLOCKED/ENVIRONMENT_MISSING/NOT_RUN/NOT_APPLICABLE(reason)` | `STATIC/SIMULATED/INTEGRATED/LIVE/UNVERIFIED` | capability_id+status | real/mock/absent | |

`dependency_realism` 逐项写：DB、支付、对象存储、消息、AI、设备；整体证据级别取**最弱**子项，不聚合升级。

## CONDITIONAL 评估

| case_id | 触发条件 | 评估结果 | 评估者 | 证据 |
|---|---|---|---|---|
| | | `TRIGGERED/NOT_TRIGGERED/UNEVALUATED` | | |

## Business Oracle

| invariant_id | case_id | object_id | query / 回查方式 | observed_postcondition | correlation / idempotency ID |
|---|---|---|---|---|---|
| | | | | | |

## Reviews

| role | host_call_ref / agent_run_id | context_id | candidate_tree（Reviewer 自算） | verdict | findings | disposition |
|---|---|---|---|---|---|---|
| A（产品/UX） | | | | | | |
| B（工程/安全） | | | | | | |

- 回执必须来自宿主原始子 Agent 返回；文件只做引用，不得单独作为证据。
- 两个 `context_id` 必须不同且互不读取对方产物。

## done_adjudication

| 核对项 | 结果 | 证据 |
|---|---|---|
| reviewer verdict 全部有效 | | |
| 所有 P0/P1 已修复或有 Owner 豁免 | | |
| N/A 有事实理由并由 Review B 核对 | | |
| CONDITIONAL 已评估 | | |
| `HEAD^{tree}` = 已审 `candidate_tree` | | |
| `build_digest(commit)` = `build_digest(tested)` | | |
| 证据 `CURRENT`（非 STALE/REVERIFY_REQUIRED） | | |

## 状态

- **检查结果**：`PASS / FAIL / BLOCKED / ENVIRONMENT_MISSING / NOT_RUN / NOT_APPLICABLE(reason)`
- **证据级别（整体 = 最弱）**：
- **新鲜度**：`CURRENT / STALE / REVERIFY_REQUIRED`
- **交付状态**：`SPECIFIED / IMPLEMENTED / DEV_VERIFIED / STAGING_VERIFIED / DEPLOYED / LIVE_VERIFIED(capability) / DISABLED_BY_DESIGN`

## Limitations

## 声明

报告必须来自真实子进程与当前环境；空 JUnit、全 skip、`echo PASS`、无断言、旧截图、错 Tree、Mock 当 LIVE 不构成证据。
