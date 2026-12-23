# 自动安装部署与全系统验证

> 来源：施工/规格包中的 Fresh Local/Remote E2E、部署就绪/Provider 分层、合同/执行证据边界。只借机制，不复制其规模或业务。
> 目标：把“本机能跑”升级为“从 reviewed commit 可全新安装、可部署、可验证、可回滚、可观测、可交接”。
> **先判适用性**：不是每个项目、每个 Task 都需要自动安装/部署、Fresh、Staging、RC、Smoke 或全系统矩阵；按 `SHAPE` 与真实 surface 判 `REQUIRED / CONDITIONAL / N/A`。

## 0. 机器合同（v4.0）

本文件的机制由 `deployment_contract` 编译，不是只读文档：

- `applicability: REQUIRED`：必须声明 `LOCAL_FRESH → STAGING_FULL → RC_INDEPENDENT → RELEASE → PRODUCTION_SMOKE`，有 `MIGRATION_RECOVERY`（除非事实 N/A）；每个 stage 绑定 gate/SYSTEM Task/command/oracle/tests/evidence。
- `CONDITIONAL`：必须有 trigger/reason；未触发不等于 PASS。
- `NOT_APPLICABLE`：必须有事实理由，且不得存在 staging/RC/production gate。
- `release` 必须有独立授权、独立 RC、同制品、Smoke registry；`inventory` 必须有 deployed-runtime 导出契约；`providers` 区分 SIMULATED 与 LIVE。
- `post_release` 可选；启用时必须声明观测/回滚检查。

`build_onepack` 只生成合同/阶段任务/证据槽；`onepack` 只做静态一致性检查，不执行部署、不宣称 GO/LIVE。

## 0. 适用性（先于任何部署动作）

| 形态/项目 | 安装/部署 | Fresh | Staging/RC | Production Smoke | 全系统矩阵 |
|---|---|---|---|---|---|
| `FULL_STACK_MULTI_SURFACE` / 多端全栈 | REQUIRED | REQUIRED | REQUIRED | REQUIRED | REQUIRED（surface×journey） |
| `FULLSTACK_WEB` / 托管 Web 服务 | REQUIRED | REQUIRED | REQUIRED | REQUIRED | REQUIRED（Web/API/DB） |
| `BACKEND_API_SDK_LIB_CLI` | 包/API 安装 REQUIRED；服务部署按是否托管 | 包/契约 Fresh REQUIRED | CONDITIONAL（有托管环境才做） | CONDITIONAL（有生产才做） | API/CLI/SDK 矩阵；不套 UI 矩阵 |
| `FRONTEND_STATIC` | 静态托管 REQUIRED | clean build REQUIRED | CONDITIONAL | 公开站点 REQUIRED | route/组件/a11y/视觉；无 DB |
| `MOBILE_MINIAPP_DESKTOP` | 商店/小程序发布 REQUIRED | clean build REQUIRED | CONDITIONAL | CONDITIONAL（提审/灰度） | 设备/OS/商店矩阵 |
| `AI_AGENT_RAG` | 模型/提示/索引/服务部署 REQUIRED | eval 环境 Fresh REQUIRED | CONDITIONAL | CONDITIONAL | eval/工具/检索/成本矩阵 |
| `DATA_ETL_BI_SEARCH` | 管线/仓库部署 REQUIRED | 源/仓 Fresh REQUIRED | CONDITIONAL | CONDITIONAL | 数据质量/血缘/回填 |
| `DEVICE_IOT_EMBEDDED` | 固件/OTA REQUIRED | 空设备 Fresh REQUIRED | CONDITIONAL | CONDITIONAL | 设备/协议/HIL |
| 纯本地脚本/库/文档/设计 | 包安装或 N/A | 包 Fresh 或 N/A | N/A | N/A | 只做该形态可观察项 |

规则：

- `N/A` 只能因为该形态客观上没有该 surface/部署，不得用“未运行/环境缺失”冒充。
- `CONDITIONAL` 必须写触发条件、owner、证据；未触发不等于 PASS。
- **部署/全系统验证是 Release/部署 Task 的责任，不是每个业务 Task 都要做**；业务 Task 做自己的 focused E2E。
- 一个竖切没有可部署运行时（如纯设计/文档/库），L7 用该形态的等价验证（包安装/CLI 契约/设备矩阵/视觉），不强行造 Fresh/Staging。
- 私有化/单机交付可以没有 Staging/Production，但仍需 clean install/升级/回滚；写 `N/A` 或 `CONDITIONAL` 的事实理由。

## 0.1 来源与采用边界（先裁决，不照搬）

| 机制 | 来源 | 裁决 | 适用 |
|---|---|---|---|
| Fresh Local/Remote E2E | 参考机制 | `METHOD_ADOPTED` | 有可部署运行时；库/CLI 用包安装等价验证 |
| 运行时部署清单/核心探针 | 参考机制 | `METHOD_ADOPTED` | 有部署环境；从 deployed runtime 导出 |
| Provider 能力状态分层 | 参考机制 | `METHOD_ADOPTED` | 有外部 Provider |
| 晚期发布/系统门分层 | 参考机制 | `REFERENCE_ONLY` | 借分层，不复制固定 START 编号/数量 |
| Post-release 30 天 | 参考机制 | `PATTERN_TO_VALIDATE` | 有生产运营/客服/对账的项目 |
| 合同/执行证据边界 | 参考机制 | `REFERENCE_ONLY` | 借用合同与证据分离，不引入代理框架 |
| 全系统矩阵 | 参考机制 | `METHOD_ADOPTED` | 多端全栈；单形态按真实 surface 裁剪 |

- `METHOD_ADOPTED` 只表示方法采用；具体工具/环境仍按 `CAPABILITY_PLAN` 发现与验证。
- 不复制任何参考包的固定 START/Task 数量、部署脚本或代理框架。
- 不是每个项目都要 Fresh/Staging/RC/Smoke：先判 R/C/N，再写合同/证据。

## 1. 就绪阶梯（不等于 GO）

```text
PACKAGE_DELIVERED
→ DEPLOYMENT_CONFIG_READY
→ FRESH_LOCAL_VERIFIED
→ FRESH_REMOTE_VERIFIED
→ STAGING_FULL_VERIFIED
→ RC_INDEPENDENT_VERIFIED
→ AUTHORIZED_PRODUCTION
→ PRODUCTION_SMOKE_GREEN
→ POST_RELEASE_STABLE
```

- `PACKAGE_DELIVERED` 只表示包/制品可交接，不表示已部署。
- `DEPLOYMENT_CONFIG_READY` 只表示配置/探针/迁移/密钥引用就绪，不表示 GO。
- `PRODUCTION_GO` 只能由真实制品、Fresh/Staging/RC、迁移/回滚、授权、Smoke/观测共同证明。
- `LIVE_VERIFIED(capability)` 按能力逐项记录；不得用一个支付/邮件成功推断全部 Provider。

## 2. 全新安装合同（Fresh Install）

必须从 **reviewed commit + frozen lockfile** 开始，不能复用开发机状态：

```text
clean checkout <commit>
→ install (lockfile, no cache assumptions)
→ configure env/secrets by reference
→ migrate empty DB
→ seed minimum fixtures
→ start services/workers
→ health/readiness probes
→ core read/write/negative journey
→ restart and read back same object
```

必须保存：

- `install_command` / `start_command` / `exit_code` / `run_id` / raw log；
- lockfile digest、Node/runtime/OS、DB 版本；
- 空数据存储证明（新 DB/新 bucket/新队列）；
- 迁移版本、回滚结果、重启后同一对象回查；
- 失败分类：`FAIL`（逻辑）vs `ENVIRONMENT_MISSING`（缺环境）vs `BLOCKED`（权限/依赖）。

反例：CI 绿、开发机曾启动、单页截图、手工点过，都不算 Fresh Install E2E。

## 3. 部署就绪清单（从 deployed runtime 读取）

`DEPLOYMENT_INVENTORY.json` 必须由**已部署运行时**导出，不得静态猜：

- `source_sha` / `deployed_at` / `environment_id` / `artifact_digest`；
- 域名/TLS、PostgreSQL 连接/迁移/时区/池化、Auth 密钥、初始管理员、Worker、对象存储、日志、备份、监控；
- 启用的 Provider 与 `NOT_CONFIGURED / CONFIG_READY_LIVE_NOT_VERIFIED / TESTED_SIMULATED / LIVE_VERIFIED / FAILED / DISABLED`；
- 每个能力的 `CapabilityProbe` 结果、时间、证据 ref；
- 配置 ≠ 测试通过；模拟 ≠ LIVE；静态开关 ≠ 已接线。

## 4. Provider/外部能力分层

| 状态 | 含义 | 能证明 |
|---|---|---|
| `NOT_CONFIGURED` | 无凭据/未启用 | 只能证明功能开关关闭 |
| `CONFIG_READY_LIVE_NOT_VERIFIED` | 配置存在，未真实调用 | 不能证明连通 |
| `TESTED_SIMULATED` | 模拟器/契约测试通过（仅测试/沙箱） | 不能证明真实 Provider，不能进运行时 |
| `LIVE_VERIFIED` | 真实回执/查询/对账通过 | 该能力在时间窗内可用 |
| `FAILED` | 真实调用失败 | 阻断相关 START/Release |
| `DISABLED` | 明确关闭 | 不得写成已完成 |

支付/物流/内容分发/邮件/短信/AI/对象存储/设备分别记录；不得用一个 Provider 的成功代表全部。每个 Provider 的真实 client 必须实现；无凭据时 `NOT_CONFIGURED` 且 `FAIL_CLOSED`，不能返回假成功。开发阶段不要求用户提交密钥，live 验收保持 `NOT_RUN/ENVIRONMENT_MISSING`。

## 5. 全系统验证矩阵

不能只跑单页/单 API。至少按以下维度组合：

```text
surface（消费者/店长/店员/商家/平台/企业/Agent）
× journey（内容→商品→报价→支付→履约→售后→复购）
× role/permission（合法/越权/字段/租户/时效）
× data/ledger（订单行/付款组/退款/佣金/积分/权益/对账）
× provider（模拟/真实/未知/超时/重复回调）
× nonfunctional（安全/隐私/a11y/性能/恢复）
```

每格至少一个 oracle，证据形态按 surface 区分：

- Web/小程序：Playwright trace + screenshot + DOM/ARIA + network；
- API：OpenAPI contract + status/error/idempotency + DB readback；
- DB/账本：migration + invariant + reconciliation；
- Provider：sandbox/receipt + unknown/retry/dead-letter；
- AI：eval + tool trace + human review；
- 设备：protocol log + device matrix。

## 6. 分层执行

| 层 | 做什么 | 不做什么 |
|---|---|---|
| Task focused E2E | 受影响 journey 的正常/拒绝/未知/恢复 | 不把全量留到晚期 Staging |
| START integration | 本 START 跨 Task/跨端集成 | 不用单 Task 证据代替 |
| Fresh local | 从零安装/迁移/启动/读写 | 不复用开发机 |
| Fresh remote | 独立主机/独立 DB/独立 bucket | 不与 local 共享状态 |
| Staging full | 全 journey/全端/全 Provider 模拟或真实边界 | 不把模拟当 LIVE |
| RC independent | 新鲜上下文复跑关键高风险 journey | 不自签、不复用旧 Tree |
| Production smoke | 只读/合成写、可清理、可回滚 | 不做破坏性写 |

## 7. 自动部署脚本的合同

自动安装/部署不是“隐藏魔法”，必须作为 Task 产物：

- `scripts/install.sh` / `scripts/deploy.sh` / `scripts/migrate.sh` / `scripts/smoke.sh`；
- 参数：目标环境、artifact digest、DB URL ref、secret refs；
- 幂等、可重入、失败可诊断、非零 exit code；
- 不把 secret 写入日志/产物；
- 回滚/前滚脚本与演练记录；
- 脚本本身有测试（shellcheck/干跑/容器化 fresh run）。

Task capsule 必须写：安装/部署命令、依赖、环境变量 refs、健康探针、失败恢复、证据路径。

## 8. 发布后验证

- `PRODUCTION_SMOKE_GREEN`：公开只读页面/健康探针/关键只读 API；合成写必须可清理、幂等、有 object_id。
- `POST_RELEASE_STABLE`：至少 30 天检查表：健康/错误率/延迟/账本对账/Provider 回执/备份恢复/告警/客服事件。
- 回滚/前滚演练；不可逆迁移必须单独授权与恢复点。
- 生产事故/质量事件必须可止损、可恢复、可复盘；不得用“配置已改”当恢复。

## 9. 反模式

- 静态 `DEPLOYMENT_INVENTORY` 猜运行时；
- CI 绿/开发机启动 = Fresh Install；
- 配置存在 = Provider LIVE；
- 单页截图 = 全系统验证；
- Mock 当 LIVE、旧回执当新证据；
- 自动部署脚本无 exit code/无日志/无回滚；
- 只跑 Staging，不做 Fresh/RC/Smoke；
- Post-release 没有观察窗口和对账；
- 把 `PACKAGE_DELIVERED` 写成 `RELEASE_GO`。
