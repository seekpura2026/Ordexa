# 反机械化施工合同门禁

> 适用：commerce / hardened 包，或任何带 `CURRENT_SPEC/domains/` 的生成包。
> 目的：防止“结构完整、语义空壳”的施工包通过。一个包可以有 5,000 个 gate，却仍然只是把 PRD 按条数切片、每个 Task 套一个通用 CRUD。

## 1. 为什么需要这道门

`private-commerce-v3` 的独立审计抓到了典型失败形态：

- 117 个实体中 112 个使用同一组 `id/status/version/owner_scope/updated_at`；
- 每个 Task 一套 `execute/read`，API 路径带 Task 编号；
- 37 个 Task 恰好各 80 条 statement；
- 41 个 UI Task 只落 8 个路由；
- 5,664 个验收 gate 共用模板 oracle；
- 域 A/B 和团队审计都已 REJECT，但 `onepack verify` 一度只剩 2 个 P1。

这不是“覆盖不够”，是**施工合同没有表达业务对象、事务、状态、权限和页面**。新增门禁的目标是把这种包直接判为不可施工，而不是让作者继续补 receipt。

## 2. 硬规则

### 2.1 实体按业务对象，不按 Task

每个 domain pack 的 `entities.json` 必须表达真实业务对象。允许一个 Task 只服务一个对象，但必须显式声明 `manifest.model_basis`，说明对象、事务、生命周期和为什么 1:1。

机器检查：

- `DOMAIN_ENTITY_PER_TASK`：`tasks > 3` 且实体数等于 Task 数、没有 `model_basis` → P1。
- `DOMAIN_ENTITY_TEMPLATE`：超过 50% 的实体共用同一字段集合 → P1。

正确方向：订单、订单行、支付意图、支付交易、退款、销售主体、优惠分摊、库存预占、积分批次、年度权益期次、佣金分录、结算批次等对象分别建模；字段来自 PRD，不是五字段模板。

### 2.2 API 按业务动作，不按 Task 编号

每个写操作必须声明：

```yaml
x-owner-task: T-...
x-permission: <domain>.<object>.<action>
x-write-authority: FACT-...
x-business-object: order | payment | entitlement | ...
x-transaction: checkout-confirm | payment-capture | refund-approve | ...
x-idempotency: {required: true, key: idempotency_key, replay_status: 200}
x-readback-operation: <distinct query operation>
```

机器检查：

- `DOMAIN_API_TASK_SHELL`：超过 50% 的 operationId 是 `*.t-*.execute/read` → P1。
- `DOMAIN_API_BUSINESS_BINDING`：写操作缺 `x-business-object` / `x-transaction` / `x-write-authority` → P1。

路径和 operationId 应来自业务对象和动作，例如 `POST /orders/{id}/payments`、`POST /settlements/{id}/reconcile`，而不是 `/v1/d4/t-d4-01/execute`。

### 2.3 验收必须能失败

每个 acceptance case 至少要有：

- `scenario`：谁在什么前置状态下做什么；
- `input`：具体字段、金额、数量、版本；
- `operation`：真实 command/query；
- `assertion`：可观察的正向/负向/并发/恢复结果；
- `readback`：从权威模型/账本读回的对象、状态、金额或版本。

机器检查：

- `DOMAIN_ACCEPTANCE_TEMPLATE`：超过 20% 的 case 共用同一 positive 文本或模板句 → P1。
- `ACCEPTANCE_TEMPLATE_ORACLE`（onepack）：超过 20% 的 gate oracle 只是 `Statement <id>: ... positive/negative/readback assertions pass.` → P1。

零佣金、重复支付、未知 Provider 结果、部分退款、权益重复核销等，必须各自有独立场景和读回，不用一句“正/反/读回通过”代替。

### 2.4 Task 按事务切，不按条数切

每个 Task 必须有：

- `business_object`：本 Task 改变的权威业务对象；
- `transaction_boundary`：事务/一致性边界；
- `observable_readback`：施工后从哪里读回什么事实。

机器检查：

- `TASK_SEMANTIC_BOUNDARY_MISSING`：≥60 条 statement 的 Task 缺上述字段 → P1。
- `TASK_COUNT_SLICING`：超过 10 个 Task 恰好拥有同一 statement 数（如 80）→ P1。

statement 数量是切分结果，不是切分依据。一个 Task 可以覆盖多个 PRD 段落，只要它们属于同一业务事务和同一可验收结果。

### 2.5 UI 页面族不能压成通用路由

UI Task 必须有真实 `route`、`PageExperienceContract` 字段（actor/task_goal/entry/information_priority/primary_action/secondary_action/source_of_truth/visible_states/empty_and_error/resume/responsive_adapter/design_release/accessibility/acceptance），并按角色/终端拆分。

机器检查：

- `UI_ROUTE_COMPRESSION`：UI Task 数 ≥8，distinct route 少于 `ceil(tasks/3)` → P1。
- `UI_ROUTE_CATCH_ALL`：单个 route 被超过 5 个 UI Task 共用 → P1。
- 小程序 surface 必须有独立运行时/真机验证合同；Playwright Chromium 不能替代微信小程序专项。

### 2.6 冷解压入口

生成包必须有：

```text
AGENTS.md
CLAUDE.md
SPEC_POINTER.json      # spec_version + spec_sha256 + spec_location，不复制规范正文
```

机器检查：

- `PACKAGE_ENTRY_MISSING`：缺 AGENTS/CLAUDE → P1。
- `SPEC_POINTER_MISSING`：缺规范版本/摘要指针 → P2。

### 2.7 Handoff 必须和 gate 一致

`TEAM_AUDIT_GATE` FAIL 时：

- `HANDOFF.json.blockers` 不能为空；
- `next_legal_action` 不能还是 `authorize <START>`。

机器检查：

- `HANDOFF_BLOCKERS_EMPTY` → P1。
- `HANDOFF_NEXT_ACTION_STALE` → P1。

### 2.8 生成器一起改

修派生合同不修 `build_prd_index.py` / `build_plan.py` / `build_domains.py`，下一次生成会覆盖。生成器必须：

- 先冻结 PRD 分类和 section/statement 台账；
- 按业务对象/事务输出 Task 和 domain pack 目标；
- 不自动生成实体/API/oracle 模板；
- 生成后运行 `onepack verify` 与域门，失败即停。

## 3. 错误码与处理

| 错误码 | 含义 | 处理 |
|---|---|---|
| `DOMAIN_ENTITY_PER_TASK` | Task 与实体 1:1 模板 | 按业务对象重建，或写 `model_basis` 并独立评审 |
| `DOMAIN_ENTITY_TEMPLATE` | 实体字段模板化 | 按对象字段/约束/状态重建 |
| `DOMAIN_API_TASK_SHELL` | API 按 Task 编号生成 | 改为业务对象/动作 API |
| `DOMAIN_API_BUSINESS_BINDING` | 写操作没有业务对象/事务/写主 | 补 `x-business-object/x-transaction/x-write-authority` |
| `DOMAIN_ACCEPTANCE_TEMPLATE` | 验收 case 模板化 | 补 scenario/input/assertion/readback |
| `TASK_SEMANTIC_BOUNDARY_MISSING` | 大 Task 没有事务边界/读回 | 按事务重切或补合同 |
| `TASK_COUNT_SLICING` | 按条数切片 | 重切 Task |
| `UI_ROUTE_COMPRESSION` | UI 路由压缩 | 按页面族/角色/终端拆分 |
| `UI_ROUTE_CATCH_ALL` | 单路由收口过多任务 | 建真实页面入口 |
| `PACKAGE_ENTRY_MISSING` | 冷解压无 agent 入口 | 重新生成 AGENTS/CLAUDE |
| `HANDOFF_BLOCKERS_EMPTY` | gate FAIL 但 handoff 无阻塞 | 同步 handoff |
| `HANDOFF_NEXT_ACTION_STALE` | gate FAIL 却让用户授权 | 改为 FIX/BLOCK |

## 4. 边界

这些是静态合同门禁，不证明业务正确、代码可运行、测试通过或生产可用。它们只保证：施工包没有把“生成数量”冒充“业务建模”。真正的验收仍由 Task 证据、独立 A/B、真实运行和发布门禁完成。
