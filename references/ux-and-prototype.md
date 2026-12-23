# 前端、原型与设计输入合同

> 规范 02.2–02.5、03.1、06.4–06.5 要求：设计必须可施工、可测试、可审查。
> 本文件把“PRD 自带原型/设计稿/设计系统”转成施工包产物；不适用于无 UI 项目，按 `N/A` + 事实理由处理。

## 0. UX 设计合同（v5.3，包阶段机检）

有 UI Task 的 hardened 包必须在 `ONEPACK_PLAN.json` 声明 `ux_design_contract`，并由 `build_onepack` 生成：

- `EXECUTION/UX_CONTRACT.json`：设计源、设计系统、基线、Skill 采用；
- `EXECUTION/UI_CONSTRUCTION_POLICY.json`：框架、复用顺序、Token、外部 Skill 可选策略；
- `EXECUTION/UX_GATES.json`：G0–G12/V01–V16 证据槽，包阶段全部 `NOT_RUN`。

```json
"ux_design_contract": {
  "applicability": "REQUIRED",
  "design_inputs": [
    {"input_id": "UX-1", "kind": "PRD_UX|DESIGN_PASS|DESIGN_SYSTEM|TOKENS|FIGMA|PROTOTYPE|SCREENSHOT|EXISTING_CODE|BRAND|EXTERNAL_SKILL",
     "candidate_id": "required only for EXTERNAL_SKILL",
     "source": "PRD §/file/URL", "authority": "AUTHORITATIVE|EVIDENCE|REFERENCE",
     "status": "USED|PARTIAL|REJECTED|NOT_AVAILABLE", "digest": null, "license": null}
  ],
  "design_system": {
    "design_system_id": "DS-1",
    "tokens_ref": "CURRENT_SPEC/tokens.json",
    "components_ref": "CURRENT_SPEC/components.json",
    "themes": ["light", "dark"], "locales": ["zh-CN"],
    "breakpoints": ["mobile", "tablet", "desktop"],
    "a11y": "labels/focus/keyboard/contrast/aria-live/reduced-motion"
  },
  "baseline": {"baseline_id": "DB-1", "status": "PROPOSED|APPROVED|MISSING",
               "source": "design direction/screens", "review_role": "UX_DESIGN"},
  "skill_adoption": [
    {"problem_id": "checkout-error-focus", "candidate_id": "ui-skill-x",
     "source": "host registry", "version": "locked", "license": "checked",
     "decision": "DISCOVERED|EVALUATED|SELECTED|INSTALLED_AND_PROBED|READ_AND_USED|INVOKED|ADOPTED_IN_DECISION|ADOPTED_IN_ARTIFACT|VERIFIED_IN_RUNTIME|REJECTED|DEFERRED|FAILED",
     "artifact": null, "runtime_evidence": null}
  ],
  "no_external_skill_reason": "existing design system/components sufficient",
  "gaps": ["PRD has no mobile breakpoint; supplemented"]
}
```

规则：

- **有 PRD UX/设计系统/Token**：按 PRD/项目设计系统优先吸收；映射为 routes/tokens/components/states；缺失的响应式、a11y、空/错/未知态必须分析补充，不能假装 PRD 已有。
- **没有设计输入**：agent 必须做设计 pass（IA、路由、方向、Token、组件、状态、内容、断点、a11y），以 `kind=DESIGN_PASS` + source/review 记录，并在 `gaps` 记录补充；不能自动生成 `/group/page`、空 `entry_source` 或固定电商字段。
- **外部 UI Skill 可选**：先查现有设计系统/组件；外部候选按 02.3 采用链记录 `problem_id → candidate → source/version/license/security → decision → artifact → runtime_evidence`。安装/读取不等于采用；`VERIFIED_IN_RUNTIME` 必须有真实运行证据。
- **外部 Skill 可选**：`UI_CONSTRUCTION_POLICY.external_skill.mandatory` 缺省按 `false` 处理；显式值必须是布尔，`true` 报 P1。外部 Skill 是项目级候选，组件始终来自包内设计系统，运行时不拉取。
- **证据**：`ADOPTED_IN_DECISION` 要有 decision ref；`ADOPTED_IN_ARTIFACT` 要有真实产物；`VERIFIED_IN_RUNTIME` 要有真实产物 + `run_id/result` 回执；`APPROVED` 基线要有批准证据，reviewer 不能是 `USER/HUMAN/CUSTOMER/OWNER`。
- **基线**：包阶段可以是 `PROPOSED`；`MISSING` 是 P1。视觉基线/截图必须来自同候选并由独立 reviewer agent 审核，不能由用户审图。

UI Task 还需绑定 `route_ids / design_system_id / tokens_ref / component_refs / design_baseline_id`（或从合同继承 tokens），并保留现有 `ux_journeys / ux_decisions / form_friction_contract`。`onepack` 检查 `UX_CONTRACT_*`、`UX_DESIGN_SOURCE_*`、`UX_DESIGN_SYSTEM_*`、`UX_BASELINE_*`、`UX_TASK_*`、`UX_SKILL_*`、`UX_GATE_FALSE_PASS`；包阶段不运行浏览器。

## 1. 输入分类与权威

| 输入 | 提取产物 | 能证明 | 不能证明 | 许可/安全 | 冲突处理 |
|---|---|---|---|---|---|
| HTML/可运行原型 | 保留时：`routes/components/states/content/tokens`、`prototype_refs`；不保留时：`PROTOTYPE_OBSERVATION` + `INPUTS.retention` | 交互意图、页面/动作骨架、可观察行为 | 业务规则、权限、数据、生产实现、a11y/视觉合格 | 源许可、字体/图片、脚本沙箱；不自动执行；默认不复制进包 | PRD 业务 > 原型；采用需 Review A |
| Figma/设计稿 | tokens、components、routes、states、content、prototype_refs | 视觉/布局意图 | 交互、响应式、a11y、业务 | 文件权限、字体/图片/库许可 | 设计缺 PRD 必需状态 = 缺口，不是豁免 |
| 截图/录屏 | `prototype_refs`（SCREENSHOT/VIDEO）+ 观察 | 仅观察证据 | DOM、交互、a11y、当前构建 | PII 脱敏、使用许可 | 不得作基线；记录 `OBSERVED_VARIANT` |
| 设计系统 | tokens（primitive/semantic/component）、主题/断点/动效 | 其支持范围内的设计权威 | 项目业务事实 | DS/字体/图标许可 | 项目品牌/PRD > 外部 DS |
| 组件库/Storybook | 包版本/锁、components、states、tokens 映射 | 实现参考 | 用了组件 ≠ 页面正确 | 依赖许可、安全公告 | 项目 token/API > 库默认 |
| 交互原型 | routes、states（触发/守卫/下一状态/返回）、components、动效 | 行为假设/交互意图 | 业务规则、数据、实现 | 同源许可 | PRD/API > 原型；负状态必须补齐 |
| API 契约 | openapi、operation 绑定、permissions、errors、mock | 已确认接口权威 | 业务行为/实现 | 规范许可、样例 PII | PRD > 合同；源变→STALE |
| 现有代码 | 从路由/组件/主题/i18n 提取 contracts、现状截图 | 当前实现事实 | 需求；现状可能是 bug | 仓库许可、密钥扫描 | PRD > 现有；既有 API/DB 经确认可成权威 |
| 品牌资产 | 品牌 tokens、媒体/许可、语气/法务文案 | 许可范围内品牌表达 | PRD 业务事实 | 商标/字体/肖像/期限 | 用户/品牌 owner 裁决；许可冲突阻断 |
| 文案/多语 | content（key/源文/上下文/占位/复数/locale/法务） | 已批准文案/法务 | 业务规则 | 文案/翻译权利、PII | 法务/PRD > 营销 |

### 1.1 原型保留级别（先裁决，再提取）

| 级别 | 适用 | 包内记录 | 合同 |
|---|---|---|---|
| `RETAINED` | 用户明确要求把 HTML/Figma 作为包内设计输入保留 | `INPUTS.retention=RETAINED`、digest、license | 可建 `prototype_refs.json`，`authority=design_evidence` |
| `NOT_RETAINED` | 用户只提供临时 HTML/截图，供 PRD/交互核对 | `INPUTS.retention=NOT_RETAINED`、digest、`observed_at`、`can_prove/cannot_prove` | 不建合同；可写 `PROTOTYPE_OBSERVATION`（非合同） |
| `EXTERNAL_REF` | Figma/URL/外部设计系统 | `INPUTS.retention=EXTERNAL_REF`、版本/权限/digest(可得时) | `prototype_refs` 可为 `EXTERNAL_EPHEMERAL` |
| `NOT_PROVIDED` | 无原型/设计输入 | `INPUTS` 不写该行或写 `NOT_PROVIDED` | `prototype_refs` 可 `ABSENT`/`N/A`；`MECH-PROTOTYPE=NOT_TRIGGERED` |

规则：

- **默认不复制**源 HTML/Figma 到包；保留必须由用户明确要求。
- `prototype_refs.json` 是设计证据；`authority` 仅取 `design_evidence`。
- 不保留时，记录 digest 和观察时间即可；不要为了“有合同”而保存源文件。
- 原型观察只能证明交互意图/页面骨架；不能证明业务规则、权限、数据、生产实现或 a11y 合格。

### 1.2 `PROTOTYPE_OBSERVATION`（不保留时）

字段建议：

```text
source_digest / observed_at / retention=NOT_RETAINED
roles[] / screens[] / actions[] / states[] / fixtures[] / test_controls[]
prd_sections[] / task_refs[] / coverage: COVERED|PARTIAL|PROTOTYPE_ONLY|PRD_ONLY|CONFLICT
can_prove[] / cannot_prove[]
```

- 只在需要交叉核对 PRD 17.7/UX 章节时生成；是观察记录，不是交付合同。
- `PROTOTYPE_ONLY` 进 `OPEN/DECISIONS`，不自动进 Task；`PRD_ONLY` 是必须独立设计的 Task，不是缺口。
- `TEST_CONTROL`（如 reset/seed）不得进产品范围；`FIXTURE` 数值不得变政策常量。
- 若 PRD 明确要求 `demo_action → api_command → event → read_model → test_id`，把动作映射作为 Task 证据；不要把它变成全包必交文件。

## 2. 前端产物（条件适用）

| 产物 | 最小字段 |
|---|---|
| `routes.json` | route_id / path / page_family / roles / scope / entry / return / journey_ids / states / component_ids / prototype_refs / design_baseline_id / authority / source_digest |
| `components.json` | component_id / name / source / version / license / props / variants / events / tokens_used / states_covered / a11y_contract / used_by_routes / adoption_status / artifact_path / test_ids |
| `tokens.json` | token_id / layer / value per theme-mode-breakpoint / contrast / source / license / fallback / status |
| `states.json` | state_id / scope(route-component-object) / type(empty-loading-error-partial-conflict-denied-unknown-success) / trigger / guard / visible_affordance / next-cancel-retry / recovery / copy_ref / case_id / implementation_status |
| `content.json` | content_id/key / locale / source_text / context / placeholders / plural / source_claim / legal_status / max_length / translation_status / a11y_label / case_id |
| `prototype_refs.json` | ref_id / kind / source / version / digest / route-node-state / captured_at / viewport-DPR-locale-theme / license / authority / can_prove / cannot_prove / decision / reviewer / artifacts |
| `design_direction` | direction_id / options A-B-C / difference_axes / preview_evidence / user_choice / review_a / design_baseline_id / approved_at / scope |
| `design_baseline` | baseline_id / candidate_tree / build_digest / screenshots / viewport-device-locale-theme / approved_by-at / diff_policy / allowed_changes / affected_components / stale_trigger |
| `mock_contract` | backend_status(REAL/CONTRACT_ONLY/ABSENT) / contract_source / fixtures / scenarios / SIMULATED / switch_plan |

## 3. 门禁 G0–G12（skill 检查点，不是规范新增门禁）

| 门禁 | 时点 | 通过条件 |
|---|---|---|
| `G0 INPUT_ADMISSION` | PRD 编译/Task 前 | 来源/版本/digest/许可/安全/类型/置信度已记录；外部脚本隔离 |
| `G1 DESIGN_DIRECTION` | 首个页面族前 | ≥2 个实质不同方向；真实预览；用户选择（如要求）；Review A；`design_baseline_id` |
| `G2 PROTOTYPE_EXTRACTION` | CONTRACTS_READY / 首个 UI Task 前 | 有原型且保留：六类产物存在或逐项 N/A + 事实，`prototype_refs` 有采用/拒绝决定；有原型但不保留：`INPUTS.retention=NOT_RETAINED` + digest/observed_at + `PROTOTYPE_OBSERVATION`（可为非合同）；无原型：`NOT_TRIGGERED`/`N/A` + 事实理由 |
| `G3 CONTRACT_XREF` | 首个 UI Task 前 | routes↔openapi/permissions/status_machines；components↔tokens；states↔errors；content↔validation |
| `G4 DESIGN_SYSTEM_MULTIEND` | 首个页面族前 | 语义 token、主题/响应式/i18n/a11y 矩阵、组件许可、无硬编码色值 |
| `G5 TASK_UX_SELECTION` | Task READY / TESTED_CANDIDATE | impact_profile + quality_selection；CONDITIONAL 已评估；form_friction 合同 |
| `G6 VISUAL_BASELINE_REGRESSION` | 首次设计批准及每次视觉变更 | 基线来自同候选真实截图；Review A；基线不可自动更新；受影响组件复验 |
| `G7 UX_VISUAL_ACCEPTANCE` | Task DONE / START close 前 | 关键旅程验收；按影响选 V01–V16；claim limitations；真实用户研究状态。视觉验收由独立 `REVIEWER_AGENT`/`VISION_AGENT` + 截图/AT 证据完成，**不是用户作业**；`reviewer_role` 不得为 USER/HUMAN/OWNER；优先用 `AGENT_REVIEWED` 状态 |
| `G8 FRONTEND_ONLY_MOCK_CONTRACT` | 后端缺失时 | 合同/mock 场景/SIMULATED/真实 API 切换计划；不得伪造成功 |
| `G9 HANDOFF` | 包交付/交接 | 产物、基线、prototype_refs、偏差、未验证清单、digest 齐全 |

## 4. 纯前端 / 后端未就绪

- 声明 `backend_status = REAL | CONTRACT_ONLY | ABSENT`；无后端是受限交付，不是 N/A。
- 用 OpenAPI/GraphQL 契约生成 mock server/fixtures，覆盖 empty/loading/error/partial/conflict/denied/unknown/success。
- 所有 mock 标 `SIMULATED`；`200`/Toast/静态 JSON 不是业务 Oracle。
- 合同测试覆盖字段/错误码/授权拒绝/幂等/分页排序；前端动作→请求→状态→错误恢复。
- 后端接入后用同一合同做契约回归；未替换前不得称 `PILOT_USABLE` 的业务闭环。

## 5. UX 验收与 claim limitations

- 旅程链：`journey_id → barrier → ux_decision_id → route/component/state/copy → case_id → runner+oracle → review`。
- 渐进披露四层：`DECISION_CRITICAL_VISIBLE / TASK_PRIMARY / CONDITIONAL / ADVANCED`；价格/风险/责任/退款不得藏在折叠层。
- 渐进增强：声明支持的运行模式；脚本/网络/输入受限时的最低路径、降级、恢复；不得渲染假成功按钮。
- 表单：逐字段必要性、默认/复用、错误位置、保存返回、隐私披露、支付未知态。
- 无真实参与者：不得声明理解率/完成率/转化率改善；专家评审只输出可证伪假设与后续验证计划。

## 5.1 UI 施工策略、交付交接与视觉真源

- **UI 施工策略**：`UI_CONSTRUCTION_POLICY.json` 把页面/路由映射到 owner Task，定义必需 UI 检查、tokens、主题/变体/locale、组件复用顺序与验收；它是策略，不是页面实现。非 UI Task 不应被强制安装 UI 依赖。
- **外部 UI Skill 按采用链记录**：外部 UI Skill 由用户或已授权 Agent 在项目级安装/使用，并记录 `installed_by` 与 `authorization_ref`；仅在宿主可调用且当前 UI Task 确有价值时参考。业务权威来自 PRD；组件在包内安装/引用，运行时不拉取。
- **交付交接**：`DELIVERY_HANDOFFS.json` 串起 `page/route → owner Task → UI file → authorized API/SDK → consumer → browser test`；SDK 候选需 `openapi / typed contract / generated client / consumer test`，未证明不得登记已实现。
- **视觉真源**：QA 批准的高保真按页面族/视口保存（如 Desktop1440 / Mobile390），记录 `visual_truth_id / viewport / page_family / source / digest / approved_by`。它是设计输入，不是运行证据；运行截图仍需同候选与 Review A。
- **UI 验收**：组件复用与 tokens、真实 API/SDK、角色/字段授权、正/反/恢复、浏览器 E2E、响应式、键盘/焦点、自动 a11y、locale/theme/RTL、loading/empty/error、无 demo 业务副作用。
- **G10/G11/G12**：`G10 UI_POLICY`（页面→Task、Token、可选 Skill）、`G11 DELIVERY_HANDOFF`（UI 文件/API/SDK/消费者往返）、`G12 VISUAL_TRUTH`（批准高保真与运行证据分离）。

## 5.2 设计修订与竣工符合性

设计基线是“要求”，不是“已实现”。真实施工常见两类问题：页面没有实现设计要求的
全部分区，验收时反复核对“真缺口还是映射问题”；或者设计变更没有合法 apply path，
施工方只能临时改控制面。v6.3.3 用 `EXECUTION/CHANGE_CONTROL.json` 的
`design_revisions` 与 `design_conformance` 处理：

- **设计修订**：记录 `base_design_revision`/`new_design_revision`、页面/分区
  before→after、组合页 children/mapping、受影响 PAGE/ACTION、真实 `apply_path`
  和独立 review。修订必须由 apply path 生成新 revision，不能手改生成索引或截图。
- **竣工符合性**：每个页面的每个要求分区必须有状态：`IMPLEMENTED`（当前页面真实
  实现）、`MAPPED_EQUIVALENT`（等价页面/组件承接，记录映射与返回）、`DEFERRED`
  （明确后续 Task/START + 验收）、`GAP`（本版不做，必须有业务裁决）。
- **真缺口 vs 映射问题**：`MAPPED_EQUIVALENT` 必须有真实定位器、入口/返回和读回
  证据；`GAP` 必须有 `decision_ref`，不能由施工 Agent 自行豁免。缺一行即失败。
- **降本**：同一页面/角色/视口/状态的一次真实观察可以支撑多个 ACTION claim，前提是
  ACTION 分区是页面观察分区的子集，并记录 `observation_id`/`covered_action_ids`；
  不同角色/状态/视口不得复用截图。这样不必为每个 ACTION 重复 10 次观察。
- **严格度**：`DEMO` 可延期部署/Provider/原生并明确标注，不能声称交付；`DELIVERY`
  保留全部核心门禁；`REGULATED` 再加外部评审/留存。见
  `references/change-control.md` §4–§6。

## 6. 常见缺口（不要照搬）

- 只有设计意图、没有真实原型/截图/用户研究时，只能算设计意图规格，不能算原型/设计系统施工包。
- 全部页面操作 `DESIGN_ONLY_NOT_RUN`；没有 tokens/components/states/content/prototype_refs，也没有 Skill 采用记录。
- 可借鉴：页面/动作→operation→test_case 的绑定、负状态清单、`no_placeholder`/`fail_closed`、诚实状态。
- 不可借鉴：把 `DESIGN_ONLY` 当设计基线、把页面数量当交互完成、把规格覆盖当产品完成。
- 不把临时 HTML 复制进包、不把 `PROTOTYPE_OBSERVATION` 当合同、不把 `prototype_refs` 标成 `authoritative`、不把 `PROTOTYPE_ONLY` 自动加进 Task。
