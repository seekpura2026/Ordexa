# 验收计划（执行前冻结）— `<task_id / start_id>`

> 在正式测试前冻结；执行结果写入 `acceptance.md`。计划 case 与实际结果必须一一对应；新增/删除 case 需记录理由并重算影响。

- **plan_version / frozen_at**：
- **source / requirement 范围**：
- **candidate 预期身份**（稍后由执行记录补齐）：
- **environment / seed 计划**：

## Case 表

| case_id | source_id | risk | 目的 | 前置 | 动作 | expected_oracle | technique | 判定 | 触发条件 | 环境/seed | 证据类型 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| CASE-001 | SRC-001 | P0-P3 | | | | | `E2E_BEHAVIOR` 等 | `REQUIRED/CONDITIONAL/N/A` | | | `INTEGRATED/LIVE/SIMULATED` |

## CONDITIONAL 触发评估

| case_id | 触发条件 | 评估者 | 评估结果 | 证据 | 转为 REQUIRED？ |
|---|---|---|---|---|---|
| | | | `TRIGGERED/NOT_TRIGGERED/UNEVALUATED` | | |

**规则**：未评估 = 按 REQUIRED 处理并阻断 `TESTED_CANDIDATE`。

## N/A 批准

| case_id | 事实理由 | 批准人（非 Builder） | 补偿控制 | 到期 |
|---|---|---|---|---|
| | | | | |

## UX 验证计划

| ux_decision_id | case_id | 可观察行为 | 验证方式 | 研究状态 / claim_limitations |
|---|---|---|---|---|
| | | | | `HYPOTHESIS/EXPERT/USER_RESEARCH` |

## 业务 Oracle 计划

| invariant_id | case_id | 权威真源 | 查询 | object_id | 期望后置 |
|---|---|---|---|---|---|
| INV-001 | | | | | |

## 反向/负例

- 越权 / 未认证 / 跨租户：
- 重复提交 / 并发 / 幂等：
- 超时 / 重试 / 乱序 / 死信：
- 迁移中断 / 回填 / 旧客户端：
- 上传 / 注入 / 敏感输出：

## 覆盖检查

- 每个 REQUIRED 有 case、runner、断言、Oracle：
- 每个高风险 N/A 有批准：
- 未覆盖项与下一合法入口：
