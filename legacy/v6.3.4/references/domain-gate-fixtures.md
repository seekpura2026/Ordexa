# Domain gate fixtures（G0 冻结清单）

> 每个缺陷类至少一个负例；G1/G2 实现时必须让 `audit_domains.py --self-test` 或 `checks/fixtures/` 拒绝。
> 负例只证明“门禁能识别该结构”，不证明业务语义。

| ID | 类 | 构造 | 期望错误码 | 批次 |
|---|---|---|---|---|
| `DG-01` | OWNERSHIP | 两个 pack 的 operation 都声明 `x-write-authority: fact_runtime` | `OWNERSHIP_MULTI_WRITER` | G2A |
| `DG-02` | OWNERSHIP | `x-delegates-to` 指向不存在的 domain/operation | `OWNERSHIP_DELEGATE_MISSING` | G2A |
| `DG-03` | PERMISSION | `create` condition 要求 `approved=true`（post-state） | `PERMISSION_POST_STATE_PRECONDITION` | G2A |
| `DG-04` | PERMISSION | READ action 要求 `dual_control`/`independent_approval` | `PERMISSION_READ_DUAL_CONTROL` | G2A |
| `DG-05` | PERMISSION | route/action role 不是 owning-domain role 子集 | `PERMISSION_ROLE_ELEVATION` | G2A |
| `DG-06` | PERMISSION | 敏感请求字段 `accountId/role/org/grade/productKind` 没有 `x-authority-resolved` | `PERMISSION_CALLER_AUTHORITY` | G2A |
| `DG-07` | STATE_EVENT | `UNKNOWN` 转移 emit `*.paid`/`*.succeeded` | `EVENT_SUCCESS_FROM_UNKNOWN` | G2A |
| `DG-08` | STATE_EVENT | 状态没有入边/出边，或转移没有 command | `STATE_UNREACHABLE` / `STATE_TRANSITION_NO_COMMAND` | G2A |
| `DG-09` | STATE_EVENT | event 没有 producer 或 consumer | `EVENT_PRODUCER_MISSING` / `EVENT_CONSUMER_MISSING` | G2A |
| `DG-10` | SCHEMA_ENTITY | `allOf` 子 schema `additionalProperties:false` 拒绝合法 family 字段 | `SCHEMA_ALLOF_REJECTS_VALID` | G2B |
| `DG-11` | SCHEMA_ENTITY | `$ref` 自引用/循环；`format:null` | `SCHEMA_SELF_REFERENCE` / `SCHEMA_BAD_FORMAT` | G2B |
| `DG-12` | SCHEMA_ENTITY | append-only 实体有 status/completed_at 但无 `mutable_fields` | `ENTITY_APPEND_ONLY_NO_MUTABLE` | G2B |
| `DG-13` | ACCEPTANCE | case 只有 test_id，没有 positive/negative/readback | `ACCEPTANCE_ORACLE_MISSING` | G2B |
| `DG-14` | ACCEPTANCE | statement 未覆盖，或同一 statement 被两个 pack 声明 | `ACCEPTANCE_STATEMENT_GAP` / `ACCEPTANCE_STATEMENT_DUPLICATE` | G1/G2B |
| `DG-15` | ACCEPTANCE | 外部账本事实由错误域声明通过 | `ACCEPTANCE_EXTERNAL_FACT_OWNER` | G2B |
| `DG-16` | UI | `writes:true` 且 `command_refs:[]` | `UI_WRITE_WITHOUT_COMMAND` | G2B |
| `DG-17` | UI | `readback_query` 等于写命令，或 publish 用 preview 证明 | `UI_READBACK_NOT_INDEPENDENT` / `UI_PUBLISH_READBACK_PREVIEW` | G2B |
| `DG-18` | UI | publish/preview 没有 `design_identity_ref`/`BLOCKED_IF_UNSELECTED` | `UI_DESIGN_IDENTITY_MISSING` | G2B |
| `DG-19` | CROSS_PACK | 引用对象在拥有方不存在；`PENDING_*` 指向已存在命令 | `CROSS_REF_UNKNOWN_OBJECT` / `CROSS_REF_STALE_PENDING` | G2A |
| `DG-20` | STATUS_HONESTY | manifest 计数/哈希/README 与事实不一致 | `STATUS_COUNT_MISMATCH` / `DOMAIN_PACK_HASH_MISMATCH` | G1/G3 |
| `DG-21` | STATUS_HONESTY | review 标 PASS 但 finding 有 OPEN P1 | `REVIEW_OPEN_P1` | G1 |
| `DG-22` | STATUS_HONESTY | `DOMAIN_REVIEWS` 与 finding JSON 不一致 | `REVIEW_LEDGER_MISMATCH` | G1 |

## 通过标准

- 每个负例只触发目标错误码（可附带基线 P2），且不得 PASS。
- 正例（当前 10 包）在这些 lint 下 0 P0/P1；P2 必须有 owner/到期。
- 同一负例在 G1/G2 实现前后都保持可复现；不允许“规则改了负例也改”来掩盖回归。
