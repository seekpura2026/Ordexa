# 项目真源 — `<project / PRD 版本>`

> 由 PRD 编译生成；项目「做什么」以本文件背后的 PRD 为唯一权威。所有条目有稳定 ID，供 Task/测试/证据回查。

## 0. PRD Intake

先完成 `docs/PRD_INTAKE.md` 与 `--mode prd`；未完成不得生成 CHAIN-PLAN。本文件只承载已提取/已裁决的项目真源。

## 1. Source Register

| source_id | class | 来源（PRD/合同/访谈/法规） | 版本 / digest | statement | owner | status |
|---|---|---|---|---|---|---|
| SRC-001 | `MUST/SHOULD/COULD/NON_GOAL/OPEN/ASSUMPTION/DECISION` | | | | | `ACTIVE/SUPERSEDED/PROPOSED/DEFERRED` |

## 2. 决策、假设、开放问题

| decision_id | 类型 | 内容 | 状态 | 影响范围 | 负责人 | 验证 case |
|---|---|---|---|---|---|---|
| DEC-001 | 业务/技术/设计 | | `DECIDED/ASSUMED/OPEN` | | | |

**准入规则**：影响资金、权限、不可逆操作或合同义务的 `OPEN` 阻断 ADMITTED；`ASSUMED` 必须写假设、验证 case、Review 触发条件。

## 3. 需求追踪图

| source_id | class | authority_digest | user_job | 不变量 | affected_consumer | surface/command | service/auth | data/event | observable | test_case | observable_oracle | task_id | case_id | coverage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| SRC-001 | | | | | | | | | | | | | `COVERED/PARTIAL/DEFERRED/UNCOVERED` |

## 4. Delta

| 类型 | source_id | 变更前 | 变更后 | 受影响消费者 | 回归责任 |
|---|---|---|---|---|---|
| `ADDED/MODIFIED/REMOVED/RENAMED` | | | | | |

## 5. 权限矩阵

| 角色 | 对象 | 动作 | 允许/拒绝 | 服务端校验点 | 负例 case |
|---|---|---|---|---|---|
| | | | | | |

## 6. 关键不变量

| invariant_id | 业务事实 | 权威真源（DB/账本/事件/Provider） | 违反后果 | Oracle 查询 |
|---|---|---|---|---|
| INV-001 | | | | |

## 7. 发现模式

- `product_discovery`：正向推导来源、用户任务、权限/商业风险与覆盖率。
- `system_discovery`：`PRESENT` / `ABSENT_GREENFIELD`；记录实际扫描范围、工具、覆盖率、盲区与未知依赖。
- `reconciliation`：两路来源差异、冲突、决策与残留风险；不得用同一份自述复制两张表。
- 绿地补扫：首个纵切后、每个 START 收口前做真实代码反向扫描；Release 前独立反向审计。
- 盲区与未扫描范围：

## 8. UX / 设计方向（适用）

- 是否已有批准设计方向：`DESIGN_DIRECTION_APPROVED` / `PENDING`
- `design_baseline_id`：
- 未批准前不得把当前截图当黄金基线。

## 9. 覆盖汇总

- Must 总数 / `COVERED` / `PARTIAL` / `DEFERRED`（含授权）/ `UNCOVERED`
- 未覆盖项与下一合法入口：
