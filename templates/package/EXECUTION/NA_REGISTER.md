# N/A 登记册

> `N/A` 只表示“该形态/该项目客观上没有此义务或表面”，**不是**环境缺失、未运行、被阻断、暂缓或模拟。
> 禁止用 `ENVIRONMENT_MISSING / NOT_RUN / BLOCKED / DEFERRED / SIMULATED / UNVERIFIED` 作为 N/A 理由。

| ID | 对象（产物/测试） | reason_code | 事实依据 | 影响 | 补偿控制 | 批准人（非 Builder） | 到期 | Review B 核对 |
|---|---|---|---|---|---|---|---|---|
| NA-001 | `<artifact/test>` | `ABSENT_SURFACE` 等 | `<证据>` | | | `<user/reviewer-b>` | | `PENDING/PASS/FAIL` |

## 允许的 reason_code

`ABSENT_SURFACE`、`NO_AUTHORITATIVE_STATE`、`NO_MULTI_PRINCIPAL`、`NO_VISUAL_UI`、`NO_WEB_DOM`、`NO_ASYNC`、`NO_MODEL`、`NO_DEVICE`、`NO_EXISTING_DATA`、`NOT_PROMISED`（产品明确不支持，须产品决策）、`EXTERNAL_OWNER`（外部系统拥有，须边界说明）。

## 必须升级为阻断/环境状态的场景

- 缺浏览器/DB/设备/模型账号 → `ENVIRONMENT_MISSING`；
- 未实现/未运行 → `NOT_RUN`；
- 权限/安全/外部依赖阻断 → `BLOCKED`；
- 用户暂缓 → `DEFERRED` + 授权；
- 模拟依赖 → `SIMULATED`，不得写 LIVE。

## 规则

- 高风险 N/A 必须由非 Builder 批准，并写补偿控制/到期/复审触发。
- 条件（`CONDITIONAL`）必须逐项评估；未评估按 `REQUIRED` 处理。
- 形态变化（新 surface/持久化/设备/AI/数据源）必须重开相关 N/A。
