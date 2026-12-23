# Domain gate model（G0）

> 目的：把“域包审计”从散文评审升级为可执行的缺陷模型、机读协议和门禁矩阵。
> 这是 G0 设计产物；G1 起才实现解析，G2 才有语义 lint。当前 `audit_domains.py` 仍只是 `STRUCTURAL_ONLY`。

## 1. 三层防线

| 层 | 负责 | 不能替代 |
|---|---|---|
| `lint`（确定性） | 结构、引用、权限、状态、schema、覆盖、UI、ownership | 业务语义、设计审美、法律判断 |
| `REVIEW_A/B`（独立上下文） | 产品/业务/UX 与工程/安全/数据的语义判断 | 机器覆盖率；评审必须留下 finding JSON |
| `DOMAIN_GATE`（门禁） | 汇总 lint + review + coverage + digest；P0/P1 阻断 L3.6 | A/B；gate 不能关闭 Task/START |

## 2. 八类缺陷

| class | 定义 | 典型错误 | 主要拦截 |
|---|---|---|---|
| `OWNERSHIP` | 一个事实有多个写主、委派目标不存在、投影越权 | 双 LIVE、双写账本、consent 双真源 | `lint_ownership` + A/B |
| `PERMISSION` | action 不存在、角色越权、read 要求写权限、create 依赖 post-state、调用方自报授权事实 | dashboard 全员可读、回滚演练自阻塞 | `lint_permissions` + B |
| `STATE_EVENT` | 状态不可达、转移无命令、事件无 producer/consumer、UNKNOWN/FAILED 发成功事实 | `UNKNOWN → paid`、缺 `IN_PROGRESS` | `lint_state_events` + B |
| `SCHEMA_ENTITY` | schema 拒绝合法 payload、自引用、`format:null`、实体键/关系缺失、append-only 冲突 | `allOf` + `additionalProperties:false`、缺 `mutable_fields` | `lint_schema` / `lint_entities` + B |
| `ACCEPTANCE` | case 无 oracle、statement 未覆盖、把外部事实写成自己的验收、覆盖虚高 | 一个 happy chain 覆盖 42 条 MUST | `lint_acceptance` + A |
| `UI` | 写 action 无真实命令、readback 等于写命令、publish 用 preview 证明、设计身份未绑定、gap 被隐藏 | UI 报成功但服务端未确认 | `lint_ui` + A/B |
| `CROSS_PACK` | 引用对象在拥有方不存在、`PENDING_*` 漂移、委派不一致 | `PlanRevision` 实际叫 `OperatingPlan` | `lint_ownership` + registry |
| `STATUS_HONESTY` | manifest/ledger/README 计数或状态与事实不符、review 自报、residual P1 消失 | 计数与事实不一致 | `audit_domains` + 生成器 |

## 3. 严重度

| 级别 | 定义 | 门禁 |
|---|---|---|
| `P0` | 不安全：越权、资金/权益错误、双写、不可逆事实错误 | 永远 FAIL；不允许 waiver |
| `P1` | 阻断 L3.6：合同不可执行、P1 未关闭、覆盖缺口、跨包冲突 | FAIL；必须 fix + recheck |
| `P2` | 有 owner/到期的事实限制、外部阻断、非阻断不一致 | WARN；允许进入 L3.6，但必须显式 |
| `P3` | 信息/清理项 | 记录 |

**Waiver**：只允许 P2，且必须有 `owner`、`expires_at`、`reason`。`OWNERSHIP`/`PERMISSION`/资金/权益类 P1 不允许 waiver。

## 4. 机读协议

```text
CURRENT_SPEC/domains/<domain>/
  REVIEW_A.json / REVIEW_B.json     # kind=REVIEW
  RECHECK_A.json / RECHECK_B.json   # kind=RECHECK
  FIX_MAP.json                      # P1 -> change -> recheck
```

最小 finding：

```json
{
  "id": "A-01",
  "class": "PERMISSION",
  "severity": "P1",
  "location": "openapi.yaml:123",
  "issue": "create requires post-create state",
  "required_fix": "split create and approve",
  "status": "CLOSED",
  "fix_ref": "FIX_MAP#F-01",
  "recheck_ref": "RECHECK_A#A-01"
}
```

规则：

- `reviewer` 必须不同于 `builder`；`reviewer` 必须有独立上下文标识。
- 每个 `P0/P1` 必须有 `required_fix`；关闭必须有 `fix_ref` + `recheck_ref`。
- `RECHECK` 只能把 finding 标为 `CLOSED/PARTIAL/OPEN`；`PARTIAL/OPEN` 仍算 P1。
- `legacy_bootstrap=true` 只允许迁移旧包；新包不得使用。
- `DOMAIN_REVIEWS.json` 只做汇总；门禁以 finding JSON 为准。

## 5. 所有权模型

`EXECUTION/OWNERSHIP.json`：

```json
{
  "facts": [
    {
      "fact_id": "fact_runtime",
      "description": "公开参与与可支付入口的唯一运行状态",
      "authority_domain": "domain-a",
      "write_authority": ["domain-a"],
      "projections": ["domain-b", "domain-c"],
      "consumers": ["domain-d"],
      "conformance_cases": ["XCONF-001"],
      "invariants": ["only one LIVE authority", "projection cannot authorize payment"]
    }
  ]
}
```

操作声明：

- `x-write-authority`: 该 operation 写入哪个 fact；必须等于 `authority_domain` 的写主。
- `x-delegates-to`: 委派目标 `domain/operationId`；目标必须存在，且不能形成第二写主。
- 投影 operation 只能 `x-projection-of`，不能声明 `x-write-authority`。

## 6. 门禁矩阵

| 检查 | 层级 | 失败级别 | 输入 |
|---|---|---|---|
| pack 必需文件/哈希/状态 | G1 | P1 | manifest + files |
| REVIEW/RECHECK/FIX_MAP 完整性 | G1 | P1 | finding JSON |
| `residual_p1=0` 且每个 P1 CLOSED | G1 | P1 | finding + recheck |
| Task/statement 恰好归属一个 pack | G1 | P1 | TASKS/PRD_INDEX/registry |
| 跨包 operationId/action 唯一 | G1 | P1 | OpenAPI |
| 单一写主/委派目标 | G2A | P1 | OWNERSHIP + OpenAPI |
| 权限环/角色子集/授权事实 | G2A | P1 | permissions/OpenAPI |
| 状态可达/转移/事件事实类别 | G2A | P1 | entities/events/OpenAPI |
| schema 样例/组合/自引用 | G2B | P1 | OpenAPI/JSON Schema |
| 实体键/关系/append-only | G2B | P1 | entities/DB |
| acceptance oracle/覆盖 | G2B | P1 | acceptance JSON |
| UI action→command→readback | G2B | P1 | routes/read models |
| 计数/状态/视图一致 | G1/G3 | P1 | 生成器 |

## 7. 负例清单（G0）

每类至少一个，G1/G2 实现时必须全部拒绝：

1. `OWNERSHIP`：两个 pack 都声明 `x-write-authority: fact_runtime`。
2. `PERMISSION`：`create` condition 要求 `approved=true`；read action 要求 dual control。
3. `STATE_EVENT`：`UNKNOWN` 转移 emit `paid`；状态无入边。
4. `SCHEMA_ENTITY`：`allOf` 子 schema `additionalProperties:false` 拒绝合法字段；append-only 实体有 status 但无 `mutable_fields`。
5. `ACCEPTANCE`：case 只有 test_id，没有 positive/negative/readback；statement 未覆盖。
6. `UI`：`writes:true` 且 `command_refs:[]`；readback 等于写命令。
7. `CROSS_PACK`：`x-delegates-to` 指向不存在的 operation；引用对象在拥有方不存在。
8. `STATUS_HONESTY`：manifest 计数与 actual 不一致；review 标 PASS 但 finding 有 OPEN P1。

## 8. 迁移规则

- 旧包：`legacy_bootstrap=true` + `legacy_review_ref`，只允许 G1 迁移期；G4 后新包禁止。
- 业务合同只修真实 P0/P1；不为了 lint 通过而改语义。
- 每次修复写 `FIX_MAP`；复审只针对 finding + 受影响合同。
- 计数/registry/traceability/manifest 由生成器产出；不手改。
