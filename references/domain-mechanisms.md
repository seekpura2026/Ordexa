# 业务机制专项合同（按 APPLICABILITY 启用）

> 目的：补上“有适用性裁决、但没有合同/证据模板”的业务机制。
> 这些机制仍由 PRD 定“做什么”；本文件只规定“怎么证明、最小合同字段、反模式”。
> 不适用于无对应业务的项目；N/A 必须有事实理由，CONDITIONAL 必须有触发与 owner。

## 1. 原型/设计输入（MECH-PROTOTYPE）

- **先判保留级别**：`RETAINED`（文件入包）/ `NOT_RETAINED`（只读观察，记录 digest/observed_at）/ `EXTERNAL_REF`（Figma/URL）/ `NOT_PROVIDED`。
- **RETAINED**：才需要 `CURRENT_SPEC/ux/prototype_refs.json`；`authority=design_evidence`，不是业务权威。
- **NOT_RETAINED**：不复制源文件；在 `INPUTS.json` 记 `retention=NOT_RETAINED`、`digest`、`observed_at`、`can_prove/cannot_prove`；可另写 `docs/PROTOTYPE_OBSERVATION.md`（非合同）。`prototype_refs` 可为 `EXTERNAL_EPHEMERAL`。
- **NOT_PROVIDED**：`prototype_refs` 可 `ABSENT`/`N/A`；`MECH-PROTOTYPE=NOT_TRIGGERED`，不得记成缺陷。
- 能证明：交互意图、页面/动作骨架、可见状态；不能证明：业务规则、权限、数据、生产实现、a11y/视觉合格。
- 分类：`COVERED / PARTIAL / PROTOTYPE_ONLY / PRD_ONLY / CONFLICT`；`PROTOTYPE_ONLY` 不自动进 Task；`PRD_ONLY` 不是缺口。
- 只有 PRD 明确要求时，才做 `demo_action → api_command → event → read_model → test_id` 的动作级映射；它是 Task 证据，不是全包必交文件。

## 2. Provider（MECH-PROVIDER）

- **合同字段**：`capability_id / provider_id / version / environment / auth_ref / quota / cost / timeout / retry / fallback / receipt_schema / live_status`；再加 `development_mode=REAL_CLIENT / client_status / credential_source / configuration_status / runtime_fallback=FAIL_CLOSED / mock_in_runtime=false`。
- **状态分层**：`NOT_CONFIGURED / CONFIG_READY_LIVE_NOT_VERIFIED / TESTED_SIMULATED / LIVE_VERIFIED / FAILED / DISABLED`。
- **证据**：沙箱/模拟回执、真实回执、超时/未知/重复回调、重试幂等、配额/成本、人工接管。
- **反模式**：配置存在=已连通；一个 Provider 成功=全部能力可用；Mock 当 LIVE；无凭据返回假成功；runtime 加载 demo 数据。

## 3. 法律/合规（MECH-LEGAL-COMPLIANCE）

- **合同字段**：`jurisdiction / seller_or_issuer / consumer_rights / contract_version / invoice_tax / marketing_consent / privacy_retention / complaint_channel / legal_review_ref`。
- **必须回答**：谁卖、谁开票、适用哪版条款、退款/撤销/冷静期、消费者投诉与召回、营销同意与撤回、数据保留/删除、跨境/行业许可（如适用）。
- **证据**：合同/条款版本、法务或合规 owner 批准、发票/税率映射、同意/撤回记录、消费者权利可执行路径。
- **反模式**：Agent 自签法律结论；用 UI 文案代替合同；把“已配置”写成“合法”；忽略发票/退款/撤销义务。

## 4. 通知/许可（MECH-NOTIFICATIONS-CONSENT）

- **合同字段**：`purpose / channel / consent_status / consent_evidence / template_id / template_version / suppression / frequency_cap / unsubscribe / receipt / service_vs_marketing`。
- **必须回答**：服务通知与营销推广是否分目的、分渠道、分同意；谁可发、发给谁、何时发、频控/退订/拒收；微信/短信/邮件/站内各自授权与回执。
- **证据**：同意账本、发送前二次校验、抑制/退订、频控、Provider 回执、失败/重试、撤回后只保留合法服务通知。
- **反模式**：关注=营销同意；平台站内同意=微信订阅；审核通过=已发送；撤回后仍发营销。

## 5. 搜索/推荐（MECH-SEARCH-RECOMMENDATION）

- **合同字段**：`query_or_context / index_revision / filters / supply_constraints / ranking_policy / explanation / feedback / fallback`。
- **必须回答**：可搜什么、不可搜什么；结果是否受真实供给/资格/地区/库存约束；推荐理由是否可核；空结果/下架/无供给如何恢复；不得虚构热度/销量/评价。
- **证据**：查询/筛选 E2E、供给约束负例、推荐理由可解释、相关性/排序基线、空态/降级。
- **反模式**：把搜索当无限货架；用假销量/假评价补排序；推荐理由与真实供给无关。

## 6. 分析/指标（MECH-ANALYTICS）

- **合同字段**：`metric_id / definition / dimensions / event_schema / attribution_window / source_of_truth / reconciliation / privacy_threshold / freshness`。
- **必须回答**：指标口径、分子分母、时间窗、归因、去重、样本不足、数据延迟、权限/聚合、与账本对账。
- **证据**：指标字典、事件 schema、归因/去重测试、账本对账、样本不足显示不确定性、权限过滤。
- **反模式**：GMV 当收入；访问当兴趣；演示计数当商业结论；指标不可回查。

## 7. 支持/运营（MECH-SUPPORT-OPS）

- **合同字段**：`case_id / source / severity / owner / sla / handoff / compensation / audit / customer_visibility`。
- **必须回答**：谁接手、多久响应、何时升级、如何补偿、如何告知用户、如何复盘、如何防止重复发生；人工接管与自动化的边界。
- **证据**：工单生命周期、SLA/升级、人工接管、补偿/退款/替代、事故复盘、用户可见状态。
- **反模式**：客服口头承诺代替工单；事故只改配置不恢复；没有 owner/SLA；用户看不到进度。

## 8. 与包/审计的关系

- `EXECUTION/APPLICABILITY.json` 的每个 `REQUIRED` 行至少有一个 owner Task 和 evidence kind；上述机制启用时，对应合同/证据必须出现在 Task capsule。
- `CONDITIONAL` 未触发要写 `NOT_TRIGGERED`；不保留的原型写 `OBSERVED_NOT_RETAINED`；外部引用写 `EXTERNAL_EPHEMERAL`。
- 这些机制不能被“通用六件套”替代；没有对应合同就写 `N/A` + 事实理由 + 非 Builder 批准，不得静默省略。
