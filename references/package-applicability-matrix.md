# 一体包适用性矩阵（先判 R/C/N，再生成）

> 目的：把“这个包到底需要哪些合同、Task、测试、部署、验收、交接”从口头举例变成**可审的适用性矩阵**。
> 原则：用户举例是证据线索，不是需求；每个机制都必须从 PRD/SHAPE/真实输入推导 `REQUIRED / CONDITIONAL / N/A`。

## 1. 什么时候做

- PRD 复核通过、`SHAPE` 确定后，**先做适用性矩阵**，再写 `CURRENT_SPEC`、Task capsules、gates。
- PRD/SHAPE/输入变化 → 重算受影响行；旧证据标 `STALE`。
- 矩阵不是第二套需求；它只回答“这个机制对本包是否适用、为什么、由谁负责、要什么证据”。

## 2. 每行必须有什么

| 字段 | 说明 |
|---|---|
| `mechanism_id` | 稳定 ID，如 `MECH-API` / `MECH-DEPLOY` |
| `decision` | `REQUIRED / CONDITIONAL / N/A` |
| `reason` | 事实理由，引用 PRD statement / SHAPE surface / 输入 |
| `trigger` | `CONDITIONAL` 的触发条件；未触发不等于 PASS |
| `owner_tasks` | 哪个 Task/START 承担；不能只写“平台” |
| `evidence_required` | 真实证据形态（contract/test/receipt/screenshot/ledger 等） |
| `status` | `PLANNED / IN_PROGRESS / VERIFIED / NOT_RUN / NOT_TRIGGERED / OBSERVED_NOT_RETAINED / EXTERNAL_EPHEMERAL / N/A_APPROVED` |
| `source_refs` | PRD 行/statement、SHAPE surface、输入 digest |

## 3. 常见机制与默认裁决

| 机制 | 何时 REQUIRED | 何时 CONDITIONAL | 何时 N/A |
|---|---|---|---|
| PRD 全量覆盖 | 任何项目 | — | 无 PRD 的纯维护任务（须事实理由） |
| SHAPE/表面分类 | 任何项目 | — | — |
| OpenAPI/命令合同 | 有自有 HTTP/RPC/CLI/SDK 公共接口 | 仅内部调用且无外部契约 | 纯静态/纯本地脚本/纯设计 |
| Typed/event/error 合同 | 有跨模块/异步/公共类型 | 单模块小脚本 | 无代码/无接口 |
| DB schema/migration | 有持久化/关系数据 | 仅文件/内存 | 无持久化 |
| 权限矩阵 | 多主体/对象级授权 | 单用户本地工具 | 无权限概念 |
| UX routes/components/tokens/states | 有 UI/页面/交互 | 仅 CLI/TUI/邮件模板 | 无 UI |
| 原型/设计输入 | 有原型/Figma/截图且用于验收；保留时建 refs，不保留时记 `OBSERVED_NOT_RETAINED`/`EXTERNAL_EPHEMERAL` | 设计输入缺失但产品要求 UI（`NOT_TRIGGERED`） | 无 UI/无原型要求 |
| 自动化 a11y | 有 UI 且 PRD 要求可访问性 | 内部工具/低风险页面 | 无 UI |
| 视觉回归 | 有视觉设计/品牌要求 | 纯功能后台 | 无视觉界面 |
| E2E 旅程 | 有跨角色/跨端/真实交易 | 单 API/单页面 | 无用户旅程 |
| 性能/容量 | 有并发/时延/容量要求 | 低流量内部工具 | 无运行时 |
| 安全/隐私 | 有账号/资金/隐私/外部输入 | 本地无敏感数据 | 无数据/无外部输入 |
| AI eval | 有 AI/Agent/RAG 输出 | AI 仅辅助草稿 | 无 AI |
| Provider 模拟/真实 | 有支付/物流/消息/存储/AI 等外部能力 | 仅内部服务 | 无外部 Provider |
| 数据质量/血缘 | 有分析/报表/迁移/对账 | 仅事务数据 | 无数据管线 |
| 设备矩阵 | 有 IoT/固件/多设备 | 仅浏览器多尺寸 | 无设备 |
| 自动安装/部署 | 有可部署服务/应用/包 | 纯库/CLI 只需包安装 | 纯设计/文档/本地一次性脚本 |
| Fresh Local/Remote | 有可部署运行时 | 单机/私有化可只做本地 fresh | 无运行时 |
| Staging/RC/Smoke | 有多环境/生产发布 | 单机/内部工具可 CONDITIONAL | 无生产环境 |
| Post-release/观测/备份/DR | 有生产运营/SLA/数据 | 内部低风险工具 | 无生产 |
| 交接/支持 | 有接管方/运维方 | 个人一次性脚本 | 无交接 |
| 迁移/切换 | 有旧系统/存量数据 | 新系统但未来可能迁移 | 纯绿地无迁移 |
| 法律/合规/发票 | 有交易/合同/消费者/资金 | 内部工具 | 无商业承诺 |
| i18n/本地化 | 多语言/多地区 | 仅邮件模板多语言 | 单语言单地区 |
| 弱网/离线 | 移动/现场/网络不稳定 | Web 低风险 | 始终在线稳定环境 |
| 通知/许可 | 有营销/服务消息 | 仅事务邮件 | 无消息 |
| 搜索/推荐质量 | 有搜索/推荐/策展 | 简单筛选 | 无搜索/推荐 |
| 分析/指标 | 有经营/产品指标 | 仅技术监控 | 无分析需求 |

> 表是默认判断，不是强制；每行仍要写本包的事实理由和 owner。
> 法律/合规、通知/许可、搜索/推荐、分析/指标、支持/运营、Provider、原型这些行，只有裁决不够；必须按 `references/domain-mechanisms.md` 落合同与证据。

## 4. 与包生成的关系

```text
PRD + SHAPE + INPUTS
→ APPLICABILITY.json（R/C/N + reason + owner + evidence）
→ CURRENT_SPEC（只写 REQUIRED/CONDITIONAL 触发的合同）
→ TASKS/capsules/gates（每 Task 只背自己适用的机制）
→ 验收/部署/交接（按矩阵，不按口头举例）
```

- `REQUIRED` 没有合同/Task/证据 → 包不完整。
- `CONDITIONAL` 没有 trigger/owner → 视为未评估，不能算 N/A。
- `N/A` 没有事实理由 → 不得写 N/A；用 `NOT_RUN/ENVIRONMENT_MISSING/BLOCKED` 区分。
- 用户举例只用于发现候选机制；最终裁决必须回到 PRD/SHAPE。
- `CONDITIONAL` 未触发写 `NOT_TRIGGERED`；临时原型写 `OBSERVED_NOT_RETAINED`；外部引用写 `EXTERNAL_EPHEMERAL`；不得用 `ABSENT` 当缺陷。
- `REQUIRED` 的 7 个业务机制（原型、Provider、法律、通知、搜索、分析、支持）没有合同/证据时，包不算完整；见 `domain-mechanisms.md`。

## 5. 反模式

- 用户提了部署，就给所有 Task 加部署；
- PRD 没写 UI，却生成 routes/components/tokens；
- 纯库项目套 Staging/RC/Smoke；
- 有真实支付却把 Provider 标 N/A；
- `CONDITIONAL` 没触发条件，最后既不验也不 N/A；
- 用 `N/A` 掩盖未运行/环境缺失；
- 矩阵与 TASKS/COVERAGE/ACCEPTANCE 不交叉引用。

## 6. 输出

- `EXECUTION/APPLICABILITY.json`：机制级矩阵。
- `docs/APPLICABILITY.md`：人读摘要与理由。
- 每个 Task capsule 的“适用机制”只列本 Task 的行；不把整包矩阵复制进每个 Task。
