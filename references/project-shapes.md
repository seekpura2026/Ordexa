# 项目形态、产物适用性与动态切片

> 规范本身就是形态感知的：03 分 UX/API/数据/AI/安全/非功能，06.6 分端，08.8 分末端验证。
> skill 不能默认“全栈 Web + 浏览器 + DB”。先判定形态，再决定产物、测试与 Task/START。

## 1. 形态分类（证据驱动，不靠 PRD 标签）

| 形态 | 主要可观察面 | 典型权威真源 | 核心产物 | 核心测试 |
|---|---|---|---|---|
| `FULLSTACK_WEB` | 浏览器前台/后台 + API/DB/事件 | DB/账本/事件 | 六类合同、events/jobs、components/tokens、prototype_refs、release | E2E、axe、键盘、几何、视觉、Oracle、API、DB、并发、事件、安全 |
| `FRONTEND_STATIC` | DOM、内容、本地状态 | 内容源/mock contract | routes/components/tokens/states/content/prototype_refs、静态打包 | E2E、axe、键盘、几何、视觉、响应/触控/多语/动效、性能、内容真值 |
| `BACKEND_API_SDK_LIB_CLI` | API 响应、CLI 退出码/stdio、SDK 调用 | 返回值/DB/账本 | OpenAPI/SDK/CLI 合同、entities/SQL、permissions、events/jobs、packaging | API 合同、AuthZ、DB/迁移、并发/幂等、CLI/SDK、干净安装、兼容、性能、安全 |
| `MOBILE_MINIAPP_DESKTOP` | 宿主屏幕、权限、后台/推送 | 服务端+本地状态+平台回执 | screens/routes、permissions、device/OS matrix、签名/升级、API | 宿主 UI、平台 a11y、设备矩阵、权限、生命周期、离线、深链、签名/安装/升级 |
| `AI_AGENT_RAG` | 结构化输出、引用、工具副作用、成本/延迟 | 后端对象/账本 + 检索来源 | AI eval、模型/提示/检索/工具合同、permissions、observability | eval（正常/边界/冲突/长上下文/注入）、结构/事实/引用、工具权限、成本/延迟、漂移 |
| `DATA_ETL_BI_SEARCH` | 数据集、报表、搜索、新鲜度 | 源系统+对账后的仓库/索引 | pipeline 合同、entities/SQL、jobs/events、permissions、backfill、observability | 源合同、幂等加载、去重/乱序、回填、质量/血缘、对账、行列权限、搜索相关性、SLA |
| `DEVICE_IOT_EMBEDDED` | 遥测、命令/ACK、固件、物理状态 | 设备+服务端影子/账本 | 协议/命令、设备身份/配网、遥测 schema、OTA、device matrix、security | 协议、配网/身份、ACK/重试/幂等、断连/离线、掉电/看门狗、OTA/回滚、HIL/实机、长稳 |
| `HYBRID_MULTIEND_MIGRATION` | 逐表面 + 跨端一致性 + 迁移账本 | 逐表面 | 逐表面产物 + 跨端合同 + 兼容矩阵 + migration/cutover/rollback | 逐表面 + 跨端连续性 + 旧客户端/Worker 兼容 + 双读/回填 + 切换/回滚 |

`HYBRID` 不是“第八种技术栈”，必须分解为 1–7 的主/次形态，逐表面判定；不得用一个端的 N/A 覆盖另一个端。

## 2. 产物适用矩阵

`R=REQUIRED`、`C=CONDITIONAL`、`N=N/A`、`P=按表面逐项`。

| 产物 | 全栈 Web | 纯前端 | 后端/CLI | 移动/桌面 | AI | 数据 | IoT | 混合 |
|---|---|---|---|---|---|---|---|---|
| 真源/追踪/Delta | R | R | R | R | R | R | R | R |
| 状态机 | R | C | C | R | R | R | R | P |
| OpenAPI/HTTP | R | C | R | R | C | C | C | P |
| SDK/CLI 公共合同 | C | N | R | C | C | C | C | P |
| entities/数据模型 | R | C | C | C | C | R | C | P |
| SQL/迁移 | R | N | C | C | C | R | C | P |
| permissions | R | N | C | R | R | R | R | P |
| routes/页面 | R | R | N | R | C | C | C | P |
| components/设计系统 | R | R | N | C | C | C | C | P |
| tokens/视觉基线 | R | R | N | C | C | C | C | P |
| 原型/设计方向/UX 决策 | C | C | N | C | C | C | C | P |
| events/异步 | R | N | C | C | C | R | R | P |
| jobs/Worker | R | N | C | C | C | R | C | P |
| AI eval/模型/提示/工具 | C | N | C | C | R | C | C | P |
| device matrix/协议/OTA | C | C | N | R | N | N | R | P |
| 数据管线/质量/血缘 | C | N | C | N | C | R | C | P |
| 打包/分发/签名/升级 | R | R | R | R | R | R | R | P |
| 迁移/回填/切换/回滚 | C | C | C | C | C | R | C | P |
| 安全/隐私/威胁模型 | R | R | R | R | R | R | R | R |
| 可观测/SLO/运行手册 | C | C | C | C | R | R | R | P |
| 发布链映射 | R | R | R | R | R | R | R | R |

判定规则：
- 有持久化关系型数据 → `entities`/`sql` 不得 N/A；有服务端对象授权 → `permissions` 不得 N/A；有 DOM/宿主 UI → E2E/a11y/键盘/视觉不得 N/A。
- 纯前端无自有网络 API → `openapi`/`sql`/服务端 `permissions` 可 N/A，但必须写真实内容源/`mock_contract`；只能标 `STATIC_CONTENT` 与 `SIMULATED`，不得把静态内容伪装成真实后端成功。
- 纯 API/CLI → 浏览器视觉/a11y 可 N/A，但调用者 E2E、API/CLI 合同、兼容、干净安装仍 R。
- AI 使用 → `AI_EVAL` 不得 N/A；缺模型账号记 `ENVIRONMENT_MISSING`。
- IoT → `DEVICE_MATRIX`/`PROTOCOL` 不得 N/A；实机不可用记 `ENVIRONMENT_MISSING`，不是 N/A。
- 有既有数据/旧客户端/切换 → `migration/backfill/cutover/rollback` 不得 N/A。

## 3. 动态 Task/START 规划算法

```text
0. CLASSIFY
   扫描入口/路由/endpoint/package/manifest/model/device/dataset/部署；
   记录 surface(kind/host/consumers/authoritative_truth/criticality/release_channel/evidence_ref)；
   产出 primary_shape + secondary_shapes + absent_surfaces + confidence。
   PRD 标签不是证据；至少一个 surface evidence；无法判定 → UNDETERMINED + discovery Task，
   不得默认全栈 Web。

1. OBLIGATIONS
   对产物注册表逐项判 R/C/N；R 必须有 owner_task；C 必须有 trigger；N 必须有 reason_code +
   事实依据 + 非 Builder 批准。每个需求至少映射一个 surface/command/data/event/observable。

2. TESTS
   对测试族注册表逐项判 R/C/N；R 有 case_id + runner + assertion + evidence + environment；
   C 有 trigger 与评估点；N 有理由与批准。加入形态必测 + Task 影响 + 风险专项。

3. SLICE TASKS
   按“一个可观察结果 + 权威后置 + 写集/事务边界 + 可独立测试/审查/提交 + 环境 + 依赖”切；
   拒绝按层切、按“所有 API/所有页面”切、空壳/DTO/占位测试。

4. GROUP STARTS
   按能力簇 + 可验证结果 + 依赖 DAG + 共享合同/迁移/环境边界 + 集成边界 + 风险 + STOP 分组；
   默认单 START 授权；连续链只在获批 CHAIN-PLAN 后；6–10 START/40–80 Task 是软预算，
   超预算先砍范围，不堆 START。

5. ADJUDICATE
   N/A：reason_code + 事实 + 影响 + 补偿 + 非 Builder 批准 + 到期；
   CONDITIONAL：在 TESTED_CANDIDATE 前评估，触发按 R；
   禁止把 ENVIRONMENT_MISSING/NOT_RUN/BLOCKED/DEFERRED/SIMULATED 写成 N/A。

6. FREEZE
   写 SHAPE.json + STARTS/TASKS/COVERAGE + plan_digest；用户授权引用 shape_digest/plan_digest；
   负例校验：错误形态的产物/测试必须被拒绝。

7. REPLAN
   新 surface/持久化/事件/模型/设备/数据源/分发渠道/迁移 → 受影响证据 STALE，回到 0；
   不继承旧 N/A、旧 stage_review_mode、旧证据复用。
```

## 3.1 Task 测试族推导（不是固定 12 族）

每个 Task 先有 `unit + negative` 基线，再按 `work` 对象与风险追加；没有对应工作对象就不加，不适用写 `N/A` + 理由。

| Task 工作对象/风险 | 追加测试族 |
|---|---|
| `api_operation_ids` / HTTP/RPC | `API_CONTRACT`、`AUTHZ`、错误码/版本 |
| `page_ids` / 交互 UI | `E2E_BEHAVIOR`、`A11Y_AUTOMATED`、`KEYBOARD_FOCUS`、`LAYOUT_GEOMETRY`、`VISUAL_PROFESSIONAL_REVIEW`、`AUTHZ` |
| `entity_names` / 持久化 | `DB_MIGRATION`、`CONCURRENCY_IDEMPOTENCY` |
| `event_names` / 异步 | `EVENTS_ASYNC`、重放/乱序/补偿 |
| `cli` / `sdk` / 包 | `CLI_CONTRACT`、`SDK_COMPAT`、`PACKAGE_INSTALL` |
| AI/Agent/RAG | `AI_EVAL`、工具权限/成本/延迟/注入 |
| 数据/报表/搜索 | `DATA_QUALITY`、`RECONCILIATION`、SLA |
| 设备/IoT | `DEVICE_MATRIX`、`PROTOCOL_HIL`、OTA/恢复 |
| 资金/权益 | 账本 Oracle、幂等/并发/退款 |
| 迁移/切换 | 空库+存量、回填、回滚/前滚 |
| 安全/隐私 | 对象级负例、上传/注入/Webhook/密钥 |
| 性能/可靠性 | 预算负载、故障注入、恢复 |

START 套件 = 纳入 Task 的并集 + 适用的 `integration/security/release`；不得机械把全项目套件跑一遍，也不得用一个绿灯套件替代另一个必需证据。

## 4. N/A 理由码

允许：`ABSENT_SURFACE`、`NO_AUTHORITATIVE_STATE`、`NO_MULTI_PRINCIPAL`、`NO_VISUAL_UI`、`NO_WEB_DOM`、`NO_ASYNC`、`NO_MODEL`、`NO_DEVICE`、`NO_EXISTING_DATA`、`NOT_PROMISED`（产品明确不支持，须产品决策）、`EXTERNAL_OWNER`（外部系统拥有，须边界说明）。

禁止作为 N/A 理由：`ENVIRONMENT_MISSING`、`NOT_RUN`、`BLOCKED`、`DEFERRED`、`SIMULATED`、`UNVERIFIED`。

## 5. 不要写死

1. 形态不是单一枚举：`primary + secondary + absent`，新表面必须重分类。
2. `CURRENT_SPEC` 不是六件套全集：按“有 API/持久化/状态机/角色/UI/DB”逐项判 R/C/N。
3. Task 不按前端/后端/测试层切；按可观察结果切。
4. 测试族不按 Web 一套套用：CLI 用退出码/stdio，设备用协议/HIL，AI 用 eval/工具权限，数据用对账/质量/SLA。
5. 环境缺失不是 N/A；Mock/静态审计/合同存在不是完成。
6. 规模按 PRD 与风险决定；不复制任何参考包的数量。
7. 不强造不存在的层：无 DB 不生成 SQL，无云不造云主机，无 UI 不做视觉。
8. 不让 Builder 自证形态/N/A/覆盖/双审。
