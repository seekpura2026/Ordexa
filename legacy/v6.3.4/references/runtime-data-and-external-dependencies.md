# 运行时数据与外部依赖

> 适用：02（能力/Provider）、03（数据/API）、06（验证）、07（证据/状态）、08（发布）。
> 原则：**运行时真实、测试隔离、外部依赖真实封装、无凭据 fail-closed、LIVE 单独验收。**

## 1. 三个不同概念

| 概念 | 允许位置 | 不允许 |
|---|---|---|
| 产品运行时数据 | 真实 DB/存储/API/对象 | `mock`/`demo`/`sample` 数据被生产入口加载；无 key 时返回假成功 |
| 测试 fixture | `tests/`、隔离 schema/namespace、测试容器 | 被 runtime 入口 import；提交成产品种子；复制生产 PII 到 prompt |
| 外部 Provider | 真实 SDK/HTTP client、sandbox 或 LIVE | 运行时 mock、内存假存储、假支付回执、假 AI 回答 |

“最终提交也是真数据”应落成：**交付代码的真实执行路径没有 demo fallback**。测试 fixture 不是产品数据，但必须隔离且不随运行时启动。

## 2. 包级 `runtime_data_policy`

`ONEPACK_PLAN.json`：

```json
"runtime_data_policy": {
  "mode": "REAL_ONLY",
  "runtime_mock": "FORBIDDEN",
  "demo_fallback": "FORBIDDEN",
  "final_commit": "NO_DEMO_RECORDS",
  "test_fixtures": "TESTS_ONLY_ISOLATED",
  "seed_data": "REFERENCE_ONLY",
  "external_unconfigured": "FAIL_CLOSED"
}
```

`mode`：

- `REAL_ONLY`：默认。真实 DB/存储/API；空数据用空态，不用 demo 填充。
- `STATIC_CONTENT`：仅 `FRONTEND_STATIC`。必须有 `content_source`（真实/已批准内容）；不能是 lorem、假商品/假订单。
- `EXPLICIT_DEMO`：PRD 明确要求的演示构建。必须有独立 `demo_artifact_path`；不能获得生产 GO。

`seed_data=REFERENCE_ONLY` 只允许权限、套餐、税率、分类等 PRD 明确要求的参考数据；不得伪造用户、订单、支付、权益流水。

## 3. 外部依赖合同

Provider 是**能力**，不是安装清单。每项独立记录：

```json
{
  "provider_id": "resend",
  "capability": "email",
  "development_mode": "REAL_CLIENT",
  "client_status": "REAL_CLIENT_IMPLEMENTED",
  "credential_source": "USER_PROVIDED",
  "configuration_status": "CONFIGURED",
  "production_mode": "NOT_CONFIGURED",
  "runtime_fallback": "FAIL_CLOSED",
  "mock_in_runtime": false,
  "contract_test": "tests/providers/resend.contract.test.ts",
  "task_ids": ["T12"],
  "probe": {"command": "pnpm probe:resend", "oracle": "accepted message id/readback"},
  "probe_receipt": null,
  "disabled_reason": null
}
```

字段语义：

- `development_mode`：`REAL_CLIENT`；模拟器/桩只能存在于测试，不能成为运行时开发模式。
- `client_status`：`REAL_CLIENT_IMPLEMENTED` / `IMPLEMENTATION_PLANNED` / `NOT_IMPLEMENTED` / `DISABLED_BY_DESIGN`。包阶段可诚实记录待实现，但必须有 `implementation_task_id`/`contract_test` 义务；`LIVE_VERIFIED`/`CONFIG_READY_LIVE_NOT_VERIFIED` 必须已实现真实 client。
- `credential_source`：`USER_PROVIDED` / `HOST_ENV` / `ABSENT` / `UNKNOWN`。
- `configuration_status`：`CONFIGURED` / `NOT_CONFIGURED`。
- `production_mode`：`NOT_CONFIGURED` / `CONFIG_READY_LIVE_NOT_VERIFIED` / `TESTED_SIMULATED` / `LIVE_VERIFIED` / `FAILED` / `DISABLED`。
- `runtime_fallback`：只能是 `FAIL_CLOSED`。
- `mock_in_runtime`：必须 `false`。
- `contract_test`：真实 client 的请求/响应/错误/签名契约测试槽；允许测试专用 transport 替身，但证据只标 `CONTRACT_VERIFIED/SIMULATED`。
- `probe` / `probe_receipt`：`LIVE_VERIFIED` 必需；缺失回执是 P1，路径必须存在且是真实运行回执；sandbox 不能升级为 LIVE。
- `disabled_reason`：关闭的 Provider 必须有事实理由；可选 Provider 可以关闭，不强迫用户提供密钥。

生成包同时写出 `EXECUTION/PROVIDER_CONTRACT.json`（provider 账本）和 `EXECUTION/DATA_POLICY.json`。

## 4. 实现与验收拆分

外部 Provider 的 Task 至少分两类：

1. **Adapter/实现 Task**：真实 client、鉴权、超时、重试、幂等、错误映射、Webhook 验签、secret 隔离、fail-closed 行为、合同测试。无凭据时可完成，验收是**实现验收**。
2. **Live 验收 Task**：真实发信/上传/扣款/模型调用/回执/对账。用户提供凭据后执行；否则 `NOT_RUN`/`ENVIRONMENT_MISSING`，不得写 DONE。

禁止把“adapter 完成”写成“Provider 已上线”。`SIMULATED/CONTRACT_VERIFIED` 只能证明开发合同，不能关 live 验收。

## 5. 无凭据时的行为

- 返回类型化配置错误（如 `PROVIDER_NOT_CONFIGURED` / HTTP 503），并记录 correlation id。
- UI 明确不可用/待配置，不显示假成功、不伪造支付成功、不写假业务账本。
- 可选能力可 `DISABLED_BY_DESIGN`；核心支付/邮件/存储/AI 在启用状态下 `NOT_CONFIGURED` 会阻断生产 GO。
- 不要求用户开发期提交密钥；包阶段只声明 `ABSENT`，发布阶段再补 live probe。

## 6. 检查与审计

包阶段 `onepack`：

- `DATA_POLICY_MISSING/FIELD/MODE`；
- `DATA_POLICY_RUNTIME_MOCK`、`DATA_POLICY_DEMO_FALLBACK`、`DATA_POLICY_EXTERNAL_BEHAVIOR`；
- `DATA_POLICY_STATIC_SHAPE`、`DATA_POLICY_CONTENT_SOURCE`、`DATA_POLICY_DEMO_ARTIFACT`；
- `PROVIDER_CLIENT_STATUS/NOT_IMPLEMENTED`、`PROVIDER_DEV_MODE_NOT_REAL`；
- `PROVIDER_RUNTIME_MOCK`、`PROVIDER_FALLBACK_NOT_FAIL_CLOSED`；
- `PROVIDER_ABSENT_BUT_CONFIGURED/LIVE`、`PROVIDER_LIVE_WITHOUT_PROBE`；
- `PROVIDER_LEDGER_*`、`TASK_UNKNOWN_PROVIDER`。

施工/团队审计：

- 生产入口 import mock/demo 模块 → 拒绝；
- `if (!API_KEY) return fakeSuccess()` → 拒绝；
- fixture 被 runtime 加载 / fixture 进发布种子 → 拒绝；
- Provider 无凭据时没有配置错误负例 → 拒绝；
- 支付/邮件/存储/AI 的真实回执、验签、幂等、未知结果恢复缺失 → 拒绝。

发布阶段：

- 核心启用的 Provider：`LIVE_VERIFIED` 或 `DISABLED_BY_DESIGN`；
- `NOT_CONFIGURED` 的核心 Provider 阻断 GO；
- `LIVE_VERIFIED` 需要真实 probe + 回执 + 当前候选/环境身份；
- 生产 smoke 只用授权测试对象，不碰真实客户资金/数据。

## 7. 明确允许

- 测试专用 stub/transport，用于请求结构、错误分支、超时/重试/验签；标 `SIMULATED/CONTRACT_VERIFIED`，不进入运行时。
- 官方 sandbox，标 `TESTED_SIMULATED`/`SANDBOX_VERIFIED`，不升级为 LIVE。
- 纯前端 `FRONTEND_STATIC` 的已批准内容源；不是假后端成功。
- 可选 Provider 的 `DISABLED_BY_DESIGN`，有事实理由，不强迫接入。

## 8. 明确禁止

- 运行时 mock/demo/sample fallback；
- 无密钥返回成功、假支付、假邮件、假 AI；
- 把测试 fixture 当产品种子；
- 把 sandbox/合同测试写成 LIVE；
- 用一个 Provider 成功代表全部 Provider；
- 把 `ENVIRONMENT_MISSING/NOT_RUN/SIMULATED` 写成 N/A 或 PASS。
