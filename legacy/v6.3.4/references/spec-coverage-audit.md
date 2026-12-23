# 规范机制覆盖审计（不是路由表）

> **当前账本（2026-12-08）**：`references/spec-coverage-current.json`，17 CORE（15 FULL / 2 PARTIAL）、42 OPTIONAL、1 N/A。`CORE/PARTIAL` 必须有 `next` 或 `boundary`，`CORE/FULL` 必须有 `basis`；`OPTIONAL` 属于项目/宿主职责，不是技能债务。历史快照 `references/spec-coverage.json` 保持原样，不再作为当前债务或完成证明。发布/打包时 `references/spec-coverage-current.json` 必须纳入版本控制；只存在于工作区时，干净 checkout 会回退到历史快照并让 `--strict` 失败。
>
> **HISTORICAL SNAPSHOT（v2.5）：不是当前覆盖证明。** 本文件与 `spec-coverage.json` 停在 2026-11-25，早于 v5.25 的 execution_gate/TDD/Release 证据门禁和 2026-12-07 的 v5.26.2 全链路审计。当前结论必须从代码重新推导；不要把本文件当作“已覆盖”证据。最近一轮独立审计与 v5.26.2 整改记录保留在源仓库 `docs/audits/`，不随安装 zip 分发。

> 规范：`references/spec.md`，948 行，sha256 `1d138ccb…01e97`。
> 本文件回答一个具体问题：**规范里的机制，哪些真的进了 skill 的机器流程，哪些只是文档/模板，哪些还没落点。**
> `spec-alignment.md` 是路由表，不是覆盖证明；本文件才是覆盖审计。

## 判定口径

- `CORE`：由 `build_onepack.py` / `onepack.py` / `quality_rules.py` 实际生成或检查。
- `LEGACY`：只由旧 `audit_package.py` / fixtures 检查，或只在新包兼容路径中存在；不是新包主链。
- `DOC`：只有 reference/template 说明，没有机器执行。
- `MISSING`：skill 没有对应实现，或只有一句口号。

## 72 条路由的覆盖结论

`spec-alignment.md` 有 72 条机制路由；本审计把它们按机制组折叠为 **60 组**：

| 状态 | 数量 | 说明 |
|---|---:|---|
| `CORE` | 32 | 包/链结构、Task/START 字段、质量族/Q/V/E2E、system gates、发现/Delta/切片/证据槽、运行时数据/Provider/UX 静态合同 |
| `OPTIONAL` | 27 | 施工/发布期协议（A-B/候选/Fresh/Provider LIVE/能力采用等），有文档/命令但不进包门禁 |
| `N/A` | 1 | 附录 34 项是参考索引，不是安装义务 |
| `MISSING` | 0 | v2.5 已清零 |

> 机器可读账本：`spec-coverage.json`（60 组，字段 `status/coverage/artifact/owner/due/reason`）。v2.5 后 `verify_spec_coverage.py --strict` 只接受 `CORE/OPTIONAL/N/A`，并检查 `CORE` 的 artifact/coverage、`OPTIONAL` 的 artifact/owner、`N/A` 的 reason/approved_by。
> 2026-11-25 审计：把只做了字段/结构检查却标 `FULL` 的 CORE 组降为 `PARTIAL`（M001/M005/M021/M023/M024/M025/M032/M034/M040/M041/M048/M049）；`CORE` 数量不变，避免把“有字段”冒充“全语义检查”。
> 下方逐组表是 v2.2 审计快照；当前最终状态以 `spec-coverage.json` 为准。

## 逐组审计

| 规范机制 | 状态 | 实际落点/缺口 |
|---|---|---|
| 00 状态五轴分离、MUST/SHOULD、N/A≠ENVIRONMENT_MISSING≠NOT_RUN | `CORE`（部分） | `onepack` 输出 `STATIC/LINT_ONLY`、`can_close_*=false`；没有逐检查状态机 |
| 00 四种渐进、无附带执行器 | `DOC` | `SKILL.md`/`package-model.md`；无机器检查 |
| 01.1 入场真实状态探测 | `DOC` | `onboarding-probe.md` 模板；`onepack` 仅看包文件 |
| 01.2 正向/反向两路发现 | `CORE`（部分） | `onepack.check_discovery_delta`：product/system source 必须不同，merged 行解析 Task |
| 01.2 覆盖闭包 `source→task→case→evidence` | `CORE`（弱） | `build_onepack` 生成 coverage；`onepack` 只查 coverage 源存在，不逐 MUST 对账 |
| 01.2 Delta/稳定 ID/双向编译 | `CORE`（部分） | `onepack.check_discovery_delta`：GREENFIELD/CHANGE、added/modified/removed/renamed、affected_consumers；CHANGE 模式要求 active change；`changes_check` 校验/归档 delta |
| 01.3 用户行为/不变量/服务蓝图 | `DOC` | `package-model`/`ux-and-prototype` 提及；无机器字段 |
| 01.4 架构合同/所有权/事务/幂等 | `DOC` | `current-spec-contract.md`；无核心检查 |
| 02.1 14 类能力状态、HOST_PROVEN | `LEGACY` | `audit_package.check_capability`；`onepack` 不查 |
| 02.2 六类专业输入、can_prove/cannot_prove | `DOC` | `professional-capability-plan.md`；无核心检查 |
| 02.3 采用链/渐进加载/一次有效使用 | `LEGACY` | `CAPABILITY_PLAN` 旧检查；新包未强制 |
| 02.4 UX 研究→决策→页面→断言 | `CORE`（PARTIAL） | `ux_design_contract` + `onepack` 设计源/基线检查；研究→断言仍部分文档 |
| 02.5 交互参考/组件迁移/原型保留 | `CORE`（PARTIAL） | `skill_adoption`/`UI_CONSTRUCTION_POLICY` + `UX_SKILL_*`；完整原型保留仍文档 |
| 02.6 A/B 独立/同候选/只读 | `DOC`/`LEGACY` | 执行合同与旧 receipts；`onepack` 不查 |
| 03.1 UX/UI/渐进披露/渐进增强/表单 | `DOC` + `CORE`（质量族） | `quality_rules` 只保证族存在；设计语义不在核心 |
| 03.2 API/权限/事务/事件/Provider | `CORE`（PARTIAL） | `runtime_data_policy` + `provider_contract` 静态合同；完整 API/权限/事务/事件语义仍为文档 |
| 03.3 数据/迁移/保留/删除/备份 | `CORE`（PARTIAL） | `runtime_data_policy` 禁止 runtime mock/demo；迁移/保留/删除/备份仍为文档 |
| 03.4 AI/模型/评测/工具权限/成本 | `DOC` + `CORE`（族名） | `AI_EVAL` 只作为质量族；无 eval 合同检查 |
| 03.5 安全/隐私/供应链 | `DOC` + `CORE`（族名） | `SECURITY` 只作为质量族；无威胁/扫描检查 |
| 03.6 性能/SLO/RTO/RPO/观测 | `DOC` + `CORE`（族名） | `PERFORMANCE` 只作为质量族；无预算检查 |
| 04.1 Issue/Task/START/BUILD/Release 层级 | `CORE`（部分） | `package-model`/`onepack` 区分 Task/START；BUILD/Release 仅 system gates |
| 04.2 Task 纵切/过大过小/动态切片 | `CORE`（部分） | `onepack.check_task_slicing`：单结果、case、write scope、无自依赖；不按 LOC 硬阈值 |
| 04.3 START 分组/依赖/集成边界/STOP | `CORE`（结构） | `build_onepack` 生成 DAG/字段；无分组合理性检查 |
| 04.4 Task 输入合同 | `CORE`（P2） | 生成包字段缺失报 P2；legacy 包不查 |
| 04.5 START 输入/唯一授权/默认单 START | `CORE`（字段）/`DOC`（授权） | 字段生成；`onepack` 不执行授权/STOP 机检 |
| 04.6 共享资源/七类隔离/并行 | `DOC` | `dynamic-plan-and-ownership.md`；无核心检查 |
| 05.1 Task 状态机/失败不改生命周期 | `LEGACY` | `audit_package` task-gate；`onepack` 不查状态机 |
| 05.2 有意义 TDD/RED→GREEN→REFACTOR | `CORE`（部分） | `onepack` 核心 TDD 字段 + `evidence_check.py` 的 RED 行为失败/`failure_type`/GREEN 必通过/REFACTOR 保持通过（或 reason）/阶段命令与测试数据检查 |
| 05.3 正式测试/冻结候选/同源 | `CORE`（部分） | Task `e2e_binding`/cases + `deployment_contract`；candidate_tree 仍主要靠执行层 |
| 05.4 一组 A/B/同 Tree/修复复验 | `OPTIONAL` | receipts 旧检查；`review_check.py` 校验两阶段独立回执（可选执行层） |
| 05.5 最后独立 Commit/Tree 一致 | `LEGACY` | 旧 task-gate；核心无 |
| 05.6 START 集成/证据复用/条件阶段 A/B | `CORE`（规划+可选执行） | `system_gates`/START `regression_scope`；`verify_work.py` 输出收敛缺口 |
| 05.7 失败分类/有限重试/恢复 | `DOC` | `execution-contract.md`；无核心 |
| 06.1 风险驱动选测/12 族 | `CORE`（部分） | `quality_rules` 覆盖常见族；不是完整 12 维 |
| 06.1 Q01–Q12 质量维度 | `CORE`（部分） | `quality_rules.TECH_DIMENSIONS`；`onepack.check_quality_metadata` 检查映射 |
| 06.2 五种 E2E 身份 | `CORE`（部分） | `E2E_LAYERS/LAYER_DUE` + `e2e_binding`/`journey_registry` + `onepack.check_delivery_bindings` |
| 06.3 正反/边界/异常/恢复用例族 | `DOC` | `acceptance-plan` 模板；无核心 |
| 06.4 UX 可用性验收/claim limitations | `CORE`（PARTIAL） | `UX_GATES`/`UX_CONTRACT` 静态槽；真实验收仍施工期 |
| 06.5 V01–V16 视觉面/基线 | `CORE`（部分） | `quality_rules.TECH_VISUAL_FACES`；`onepack.check_quality_metadata` 检查 visual_faces |
| 06.6 多端/i18n/a11y/输入环境 | `CORE`（部分） | `quality_rules` 有 touch/zoom/i18n/motion 标志；无宿主矩阵 |
| 06.7 API/数据/事件/AI/安全/性能专项 | `CORE`（族名） | 只保证族存在；无专项合同/证据 |
| 07.1 原生证据链/业务 Oracle | `CORE`（部分） | `evidence_check.py` 查 run/source/exit/artifacts/Oracle；`onepack.check_evidence_slots` 查 oracle/artifacts 槽；`verify_work.py` 对照 coverage/acceptance 输出缺口 |
| 07.2 三态分离/P0–P3/DONE/START/GO | `DOC`/`LEGACY` | 旧 task-gate/start-close；核心只报 STATIC |
| 07.3 主动反作弊负例 | `LEGACY` | fixtures 19 条；核心 `onepack` 未覆盖证据伪造 |
| 07.4 机器合同≠执行 | `CORE`（声明） | `onepack` 固定 `STATIC/LINT_ONLY/can_close_*=false` |
| 08.1–08.8 制品/Fresh/Staging/RC/Production/Smoke/形态 | `CORE`（部分） | `deployment_contract` + 阶段 gates/SYSTEM Task + inventory/provider 检查；不执行部署 |
| 09.1 首次采用 7 步 | `DOC` | `SKILL.md` 主链；无机器 |
| 09.2 控制面十类逻辑职责/宿主原生 | `CORE`（部分） | `onepack` 提供 verify/status/start/dispatch/doctor；不是十类全实现 |
| 09.3 adoption/task/start/acceptance/release 对象 | `CORE`（部分） | 生成 task/start/acceptance/state；adoption/release 不生成 |
| 09.4 handoff/续工/唯一入口 | `CORE`（部分） | `build_onepack` 生成 `HANDOFF.json`；`onepack` 检查 current 与 state 一致；外部副作用/resume 深度仍靠执行层 |
| 09.5 最终约束/五段输出 | `DOC` | `SKILL.md`；无机器 |
| 附录 34 机制 | `DOC` | `spec-alignment.md` 路由；不是已安装/已运行 |

## 结论

**没有全部对应。** 当前真正进入新包主链的，主要是“包/链结构 + Task/START 输入字段 + 质量族存在性 + system gates 结构 + 运行时数据/Provider/UX 静态合同”；施工、证据、发布、能力采用、UX 研究、A/B、候选身份、handoff 等大部分仍是文档或 legacy。

## 下一步优先级

1. **覆盖闭包机检**：MUST→Task→START→case→evidence 逐条对账，不只查存在。
2. **Task/START 输入字段 P1**：生成包缺 04.3/04.4/04.5 必需字段不应只是 P2；N/A 要有事实理由。
3. **五种 E2E 身份 + 16 视觉面映射**：把 `layer`/`first_run_due` 与质量族绑定。
4. **handoff/续工**：`build_onepack` 生成 `HANDOFF.json`，`onepack` 检查 resume point。
5. **证据链/反作弊**：把旧 fixtures 的核心负例迁入 `onepack`。
6. **施工/发布语义**：Fresh/Staging/RC/Production/恢复的检查从文档变成可选 execution 模式。
