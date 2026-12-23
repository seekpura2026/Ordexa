# 质量维度、E2E 身份与视觉面映射

> 规范 06.1 / 06.2 / 06.5 的机器化落点：`templates/package/checks/quality_rules.py`。
> 这里只列映射与检查边界；真正的测试/截图/axe/Oracle 仍在施工期运行，`onepack verify` 不执行。

## 0. Task 级 E2E ownership（v4.0）

每个 Task 用 `e2e_binding.mode` 选择一种所有权：

| mode | 谁负责浏览器/设备证据 |
|---|---|
| `REQUIRED_FOCUSED` | 本 Task；必须带 cases（test/command/browser/assertion） |
| `DEFERRED_TO_SURFACE` | 指定的后续 surface Task；必须真实存在且有 focused/full 绑定 |
| `NOT_APPLICABLE` | 无浏览器 surface；必须有事实理由，UI 影响不得使用 |
| `ENVIRONMENT_E2E` | Fresh/环境安装 Task |
| `FULL_SYSTEM` | Staging 全量 Task |
| `INDEPENDENT_RECHECK` | 独立 RC 复核 Task |
| `PRODUCTION_SMOKE` | 生产只读 Smoke Task |

`onepack` 检查 owner/deferral/case/浏览器/断言；E2E 范围按 owner/deferral 分配，每个 UI Task 执行其声明的 case 集。axe/键盘/布局/视觉各自是独立 case，不能用一个 artifact 名代替。

## 1. 五种 E2E 身份（06.2）

| `layer` | `first_run_due` | 证明什么 | 不能推断 |
|---|---|---|---|
| `TASK_FOCUSED` | `TASK` | 当前 Task 的行为/权限/数据/受影响界面 | 全站通过 |
| `START_INTEGRATION` | `START_CLOSE` | 本 START 的组合/兼容/跨 Task 边界 | Staging/生产已适配 |
| `STAGING_FULL` | `STAGING` | 冻结候选在 Staging 的全局关键 Journey | 生产已运行 |
| `RC_INDEPENDENT` | `RC` | 另一执行主体/环境对同一制品的独立复核 | 用户已真实使用 |
| `PRODUCTION_SMOKE` | `PRODUCTION` | 生产入口/只读后置/依赖/观测 | 可做破坏性生产回归 |

`onepack.check_e2e_layers`：上述 layer 的 `first_run_due` 不匹配时为 P1（生成包）/P2（legacy）。

## 2. 12 个质量维度（06.1）

| 维度 | 机器落点 |
|---|---|
| Q01 商业事实与责任 | `BUSINESS_ORACLE` → `dimensions:["Q01"]` |
| Q02 用户心智与行为 | `FORM_FRICTION` → `Q02` |
| Q03 IA 与交互 | `E2E_BEHAVIOR/KEYBOARD_FOCUS/FORM_FRICTION` → `Q03` |
| Q04 视觉/品牌 | `VISUAL_* / LAYOUT_GEOMETRY` → `Q04` |
| Q05 跨端与可访问 | `A11Y_AUTOMATED/KEYBOARD_FOCUS/LAYOUT_GEOMETRY` → `Q05` |
| Q06 内容与媒体真实 | `VISUAL_PROFESSIONAL_REVIEW` → `Q06` |
| Q07 前端工程 | `E2E_BEHAVIOR` → `Q07` |
| Q08 API/数据一致 | `API_CONTRACT/DB_MIGRATION/CONCURRENCY_IDEMPOTENCY/EVENTS_ASYNC` → `Q08` |
| Q09 跨域/Provider | `BUSINESS_ORACLE/EVENTS_ASYNC` → `Q09` |
| Q10 安全/隐私 | `SECURITY` → `Q10` |
| Q11 性能/运行 | `PERFORMANCE/RECOVERY` → `Q11` |
| Q12 工程可信 | `RECOVERY/PACKAGE_INSTALL` → `Q12` |

`quality_rules.TECH_DIMENSIONS` 是唯一映射表；`onepack.check_quality_metadata` 对生成包缺 `dimensions` 报 P2。

v5.23.2：触发 Q10（`SECURITY`）或 Q11 中 `PERFORMANCE` 检查的 Task 必须写 `specialist_review_plan`（reviewer_role + checklist）并把角色加入 `review_roles`。Q10 的专项检查至少覆盖授权、越权、重放/幂等、密钥与 fail-closed；Q11 的性能专项至少覆盖预算、N+1/缓存、并发退化和真实测量命令。A/B 双审同时必需。

## 3. 16 个视觉面（06.5）

| 视觉面 | 机器落点 |
|---|---|
| V02 几何/命中、V03 响应/长内容 | `LAYOUT_GEOMETRY` |
| V04 排版、V05 层级、V06 品牌、V15 专业审美 | `VISUAL_PROFESSIONAL_REVIEW` |
| V07 状态可辨、V13 业务行为 | `E2E_BEHAVIOR/BUSINESS_ORACLE/FORM_FRICTION` |
| V08 动效/微交互 | `MOTION_REDUCED` |
| V11 跨端连续性 | `TOUCH_INPUT` |
| V12 可访问性 | `A11Y_AUTOMATED/KEYBOARD_FOCUS` |
| V14 感知性能 | `PERFORMANCE` |
| V16 设计/回归 | `VISUAL_REGRESSION`（需已批准基线） |

V01（运行来源）由证据绑定/截图 Trace 证明，不单独作为质量族；V09/V10 按媒体/专业工作台任务补充。`quality_rules.TECH_VISUAL_FACES` 是映射表；`onepack.check_quality_metadata` 检查 `visual_faces`。

## 4. 规则

- 有实际 Web DOM 交互：`E2E_BEHAVIOR + A11Y_AUTOMATED + KEYBOARD_FOCUS + LAYOUT_GEOMETRY + VISUAL_PROFESSIONAL_REVIEW`；
- 关键旅程加 `BUSINESS_ORACLE`；结算/复杂表单加 `FORM_FRICTION`；
- `VISUAL_REGRESSION` 只在 `approved_visual_baseline` 或 `design_baseline_status=APPROVED` 时启用；`PROPOSED`/仅有 baseline ID 不触发，不能拿坏截图自我批准；
- 每种技术有独立 case/断言/证据；axe 不替代键盘，截图不替代业务 Oracle，视觉 diff 不替代专业审美；
- `CONDITIONAL` 必须声明 `trigger` 和 `trigger_status`（`TRIGGERED`/`NOT_TRIGGERED`）；触发后按 REQUIRED 绑定 case 与证据。
- `required_techniques(task)` 推导出的族只能记 `REQUIRED`，或带 reviewer/evidence 的事实 `N/A`；用 `CONDITIONAL` + 自述 `NOT_TRIGGERED` 降级会被 `TASK_MISSING_QUALITY`/`TASK_QUALITY_DECISION_MISSING` 拒绝。REQUIRED 族的 artifact 必须挂在 TASK_FOCUSED case 上；挂到 START 集成 case 会被 `QUALITY_ARTIFACT_UNOWNED` 拒绝。
- 包阶段只生成 `quality_selection/dimensions/visual_faces/evidence_destination`；运行属于施工。
- 有 UI Task 时还必须存在 `ux_design_contract`（设计源/Token/组件/基线/Skill 采用）；缺设计源或基线是 P1，不能只靠 E2E/axe 通过。见 `references/ux-and-prototype.md` §0。

自动无障碍扫描的用例归属、锁定引擎、原生结果字段与通过范围见 `references/a11y-automation.md`。
