# 采用记录（adoption）

- **adoption_id**：
- **状态**：`ADOPTED_PENDING_PRD` / `ACTIVE` / `SUSPENDED`
- **主规范路径**：
- **spec_sha256**：
- **快照状态**：`PINNED` / `SUPERSEDED`（只读；不得编辑）
- **记录日期**：
- **授权来源**（谁、在何处、授权到什么范围）：
- **链授权**：`NONE` / `CHAIN-<id>`（引用 `templates/chain.md` 记录）
- **authorization_ref**：`AUTH-xxx` / `NONE`
- **package_level**：`PRD_REVIEWED / SHAPE_READY / CHAIN_PLAN_DRAFTED / CONTRACTS_READY / DOMAIN_PACKS_REVIEWED / CAPSULES_READY / TASKS_READY / CONTROL_PLANE_READY / SKELETON_RUNNING / PILOT_USABLE / PACKAGE_DELIVERED`
- **package_digest**：`sha256:<MANIFEST>`

## 项目真源

| 对象 | 状态 | 路径 / 摘要 |
|---|---|---|
| PRD / 业务真源 | `PRESENT` / `ABSENT` / `UNKNOWN` | 版本 + digest |
| 项目真源编译 | | `docs/00_项目真源.md` |
| 架构 / ADR | | |
| API / 数据模型 | | |
| 设计系统 / UX 决策 | | `design_baseline_id` |
| 权限 / 合规 | | |
| 部署 / 运行说明 | | |

## 宿主能力（只记实测；按需，不要求 14 类全绿）

| capability_id | status | path(NATIVE/ADAPTER) | provider/version | permitted_scope | issuer | run_id | source_tree_or_artifact | environment | tested_limitations |
|---|---|---|---|---|---|---|---|---|---|
| `REPO_GRAPH` | | | | | | | | | |
| `INDEPENDENT_DISCOVERY` | | | | | | | | | |
| `SKILL_REGISTRY` | | | | | | | | | |
| `WORKSPACE_ISOLATION` | | | | | | | | | |
| `RUNNER` | | | | | | | | | |
| `BROWSER_E2E` | | | | | | | | | |
| `ACCESSIBILITY` | | | | | | | | | |
| `UX_REVIEW` | | | | | | | | | |
| `ENGINEERING_REVIEW` | | | | | | | | | |
| `BUSINESS_ORACLE` | | | | | | | | | |
| `GIT_PROOF` | | | | | | | | | |
| `DATABASE` | | | | | | | | | |
| `RELEASE_DEPLOY` | | | | | | | | | |
| `PRODUCTION_SMOKE` | | | | | | | | | |

状态：`NOT_AVAILABLE / DECLARED_UNVERIFIED / LOCAL_REFERENCE / HOST_PROVEN`。有工具但未真实调用 = `DECLARED_UNVERIFIED`，不是 `NOT_AVAILABLE`。

## 当前状态

- **生命周期层**：发现 / Task / START / Release / 运维
- **链状态**：`NONE / ACTIVE / PAUSED / BLOCKED / COMPLETED`
- **当前 START / Task**：
- **授权范围**：
- **阻断项**：

## 下一唯一合法入口

## 声明

本记录不构成完成证明；未运行、未验证事项不得写成“已完成 / 已交付”。
