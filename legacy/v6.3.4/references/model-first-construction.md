# 模型先行施工（MODEL-first construction）

> 适用：commerce / hardened 包，或任何需要真实业务对象、事务、页面、Provider、账本的项目。
> 目的：先让 agent 产出并评审业务/技术模型，再让生成器渲染施工包；业务语义由 PRD 与评审后的 MODEL 决定。

## 1. 为什么

PRD 是业务真源，不是 Task 清单。把 PRD 直接按章节/关键词/条数切片，会得到：

- 一个 Task 混合管理费、供货、佣金、支付、年度权益；
- 117 个实体里 112 个共用五字段模板；
- 每个 Task 一套 `execute/read`；
- 41 个 UI Task 压成 8 个路由；
- 5,000 个 gate 共用模板 oracle。

正确顺序是：

```text
PRD → 冻结 statement 台账
→ MODEL（对象/事务/角色/旅程/页面/Provider/账本）
→ 独立评审
→ build_plan（按事务切 Task）
→ build_domains（按模型渲染合同）
→ build_onepack（组装）
→ 域 A/B + 团队审计 + onepack verify
```

## 2. `MODEL/` 目录

模板 schema 在 `templates/model/`；复制到包内 `MODEL/` 后填写。

```text
MODEL/
  objects.json      业务对象、字段、状态、命令、事件、读模型、消费者、不变量
  transactions.json 业务事务、参与对象、命令、读回、幂等、失败场景、权限
  roles.json        角色、作用域、可做/不可做
  journeys.json     跨角色旅程、对象、页面、验收
  pages.json        页面族、路由、入口、信息优先级、动作、状态、读回、设计版本
  providers.json    外部 Provider、能力、真实 client、fail-closed、实现责任
  ledger.json       账本账户、分录类型、冲正、对账、不变量
  COGNITION.md      派生 FRAS 读图（由 model_index.py 生成，不是第二真源）
  COGNITION.json    机器索引（source_digest/index_digest/status）
```

### 2.1 `objects.json`

```json
{
  "schema_version": "1.0",
  "objects": [
    {
      "object_id": "order",
      "title": "订单",
      "authority": "commerce-orders",
      "responsibility": "订单聚合，承载报价快照、销售主体和支付状态",
      "relations": ["order_line", "payment_intent", "payment_transaction", "offer"],
      "fields": [
        {"name": "order_id", "type": "string", "required": true},
        {"name": "seller_of_record_id", "type": "string", "required": true},
        {"name": "amount_minor", "type": "integer", "required": true},
        {"name": "currency", "type": "string", "required": true}
      ],
      "states": ["DRAFT", "PENDING_PAYMENT", "PAID", "FULFILLING", "COMPLETED", "CANCELLED"],
      "commands": ["order.confirm", "order.cancel"],
      "events": ["order.confirmed", "order.cancelled"],
      "read_models": ["OrderSummary", "OrderDetail"],
      "consumers": ["fulfillment-service", "economics-ledger"],
      "invariants": [
        "one order line has exactly one seller_of_record",
        "paid amount equals captured payment amount"
      ]
    }
  ]
}
```

### 2.2 `transactions.json`

```json
{
  "schema_version": "1.0",
  "transactions": [
    {
      "transaction_id": "payment_capture",
      "title": "支付捕获",
      "responsibility": "在已确认订单上捕获支付并产出官方回执",
      "owner_domain": "commerce-orders",
      "owner_task": "T-PAY-001",
      "objects": ["order", "payment_intent", "payment_transaction"],
      "write_objects": ["order", "payment_intent", "payment_transaction"],
      "write_classes": {
        "order": "DIRECT_OWNER",
        "payment_intent": "ATOMIC_PARTICIPANT",
        "payment_transaction": "ATOMIC_PARTICIPANT"
      },
      "consistency": "ATOMIC",
      "command": "payment.capture",
      "readback": "payment.get",
      "idempotency": "required",
      "states_before": ["PENDING_PAYMENT"],
      "states_after": ["PAID"],
      "events": ["payment.captured"],
      "permissions": ["consumer", "enterprise_customer"],
      "failure_cases": ["provider timeout", "duplicate callback", "amount mismatch"]
    }
  ]
}
```

**写类（v5.23.0）**：`write_classes` 为每个写对象声明一种真实写路径。`DIRECT_OWNER` 由对象 owner Task 在同一事务直接写；`ATOMIC_PARTICIPANT` 是同一命令的原子多聚合参与，必须 `consistency=ATOMIC` 且对象 `writer_tasks` 包含该 Task；`SYSTEM_SHARED` 仅限 outbox/audit/idempotency 并声明 `shared_authority`；`COMMAND_TO_OWNER` 通过 `owner_commands` 声明请求/响应 schema、幂等和目标 handler；`EVENT_TO_OWNER` 通过对象 `event_routes` 声明 event→to_task→handler→payload/idempotency/ordering/retry/denial；`SCHEMA_TRIGGER` 通过 `trigger_writes` 声明 trigger/function、executor_task、before/after（或 `non_lifecycle`）；`BOOTSTRAP` 显式声明 seed/migration 豁免。对象 `owner_task`/`writer_tasks`/`event_routes` 与事务 `deferred_writes`/`trigger_writes` 一起构成跨 owner 写账本；缺声明、未知类、同对象 direct+deferred/trigger、handler 不存在、event 不匹配都 fail closed。旧模型可用 `migrate_cross_owner.py --dry-run` 查看、`--write` 备份后补类；已冻结或已审计包拒绝迁移。

### 2.3 其他文件

- `roles.json`：每个角色的 scope、can、cannot；权限不是 Task 级全集。
- `journeys.json`：覆盖本项目 PRD 的全部 P0/P1 旅程（actor、steps、objects、pages、acceptance）；旅程主题与数量由 PRD 决定。
- `pages.json`：每个页面族的 route、actors、task_goal、entry、information_priority、primary_action、secondary_action、source_of_truth、visible_states、empty_error、resume、responsive、design_release、accessibility、acceptance。
- `providers.json`：provider 能力、真实 client、credential source、fail_closed、implementation_task_id、contract_test、fallback。
- `ledger.json`：accounts、entry_types、reversal、reconciliation、invariants。

## 2.4 FRAS 索引

`MODEL/*.json` 是规范真源；`MODEL/COGNITION.json/.md` 是 `model_index.py` 从 MODEL 字段确定性渲染的派生读图：

- `OBJECT`：F=`responsibility`，R=`relations`，A=`commands`+`read_models`，S=`invariants`。
- `TRANSACTION`：F=`responsibility`，R=`objects`，A=`command`+`readback`，S=`idempotency`+`failure_cases`+`permissions`。
- `PAGE`：F=`task_goal`，R=`actors`+`objects`，A=`primary/secondary_action`+`readback`，S=`visible_states`+`accessibility`+`design_release`。
- `PROVIDER`：F=`capability`/`responsibility`，R=`consumers`，A=`operations`，S=`fail_closed`+`credential_source`+`fallback`。

`COGNITION.json` 带 `source_digest`/`index_digest`/`status`；MODEL 改动后未重跑 `model_index.py --write` 即 `STALE`，旧 cognition receipt 失效。索引覆盖所有对象/事务/页面/Provider；缺条目/缺 F/R/A/S 均 P1。`model_check.py` 会重算存储条目的 `index_digest`，被篡改的条目是 `INVALID`；`cognition brief` 在索引非 `ALIGNED` 时拒绝输出，避免把旧图当权威。

Task 的 `index_ref` 解析为 `MODEL/COGNITION.json#<entry_id>`，与 `model_refs`/`business_object`/`transaction_boundary` 一样进入 brief；未命中的引用报 `COGNITION_MODEL_REF_UNKNOWN`。

## 3. 生成器的职责

生成器只做三件事：

1. **读取 MODEL + 冻结的 PRD 台账**；
2. **确定性渲染** START/Task/domain pack/acceptance；
3. **校验引用**：每个 Task 绑定事务，每个事务绑定对象/命令/读回，每个页面绑定对象/命令，每个 Provider 绑定实现 Task。

生成器不得：

- 从章节标题猜业务对象；
- 按 statement 条数切 Task；
- 为每个 Task 生成同名实体/API；
- 生成模板 oracle；
- 在 MODEL 缺失时用占位符补全。

MODEL 缺失或未评审时，`onepack verify` 必须报 `MODEL_MISSING`/`MODEL_GATE_FAILED`，不能继续。

## 4. Task 规则

每个 Task 至少：

```json
{
  "business_object": "order",
  "transaction_boundary": "payment_capture",
  "observable_readback": "payment.get returns captured amount, status, provider receipt",
  "model_refs": ["order", "payment_capture"],
  "index_ref": "MODEL/COGNITION.json#payment_capture",
  "depends_on": ["..."],
  "source_requirements": ["PRD-..."],
  "acceptance_ids": ["A-..."]
}
```

Task 可以覆盖多个 PRD section，但必须属于同一事务和同一可验收结果。

## 5. 门禁

- `MODEL/APPLICABILITY.json`：单一适用性裁决（`REQUIRED` / `NOT_APPLICABLE`），逐 section 写 `REQUIRED` 或 `N/A`，N/A 必须有 `reason`、`source_refs` 和独立 review PASS。`objects`/`transactions` 在 `REQUIRED` 下永远必填；commerce 的 `roles`、`ledger` 必填；commerce 不得声明 `NOT_APPLICABLE`。
- `model_check.py`：按 applicability 校验必填文件/集合/账本字段、引用、对象字段多样性、事务/页面/Provider 完整性；缺声明报 `MODEL_APPLICABILITY_MISSING`。
- `build_plan.py`：`model_check` PASS/WARN，applicability profile 与 mapping.profile 一致；`NOT_APPLICABLE` 走明确的 mapping-only 编译器路径，不伪造 MODEL。
- `onepack check_model_gate`：消费同一份 applicability；`model_required=false` 不能豁免 commerce；N/A 需要 review；MODEL FAIL → P1。
- 反机械化门：实体/API/验收/Task/UI 路由模板 → P1。
- 域 A/B、团队审计、认知门仍是独立层，不替代 MODEL 评审。

## 6. 最小采用顺序

1. 先写 `APPLICABILITY.json`，逐 section 声明 REQUIRED/N/A 及理由；
2. 先写 `objects.json` 和 `transactions.json`，由业务/领域评审；
3. 再写 `roles.json`、`journeys.json`、`pages.json`；
4. 再写 `providers.json`、`ledger.json`；
5. 运行 `model_check.py`；
6. 再由生成器渲染 plan/domain packs；
7. 最后跑反机械化门和域/团队审计。
