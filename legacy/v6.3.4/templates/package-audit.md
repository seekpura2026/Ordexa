# 包级审计记录 — `<package / mode>`

- **mode**：`onboarding / shape / inputs / capability / control-plane / contracts / ux / start-entry / task-gate / start-close / handoff / package-delivery / release`
- **kind**：`STRUCTURE / CONTRACT / MIXED`
- **evidence_level**：`STATIC`
- **audit_class**：`LINT_ONLY`；`gate_eligible=false`；`can_close_task/start/release=false`
- **checked_digest**：`sha256:<immutable snapshot>`
- **result**：`PASS / WARN / FAIL`（WARN 不是 PASS）
- **run_at / issuer**：

## 15 问（onboarding）

| # | 问题 | 来源 | 结果 |
|---|---|---|---|
| 1 | 包身份/版本/phase/digest | PACKAGE_STATUS / STATE / MANIFEST | |
| 2 | 项目形态/主次表面/absent surfaces | SHAPE | |
| 3 | 哪些产物/测试 N/A，理由与批准 | SHAPE / NA_REGISTER | |
| 4 | PRD/原型/设计/代码输入、权威与保留级别 | INPUTS.retention / prototype_refs / PROTOTYPE_OBSERVATION | |
| 5 | 设计方向/基线是否批准 | DESIGN_BASELINE | |
| 6 | 选了哪些 Skill/组件/工具，实际调用了吗 | CAPABILITY_PLAN | |
| 7 | START/Task/Must 计数与当前 START | STARTS / TASKS / COVERAGE | |
| 8 | 当前链/任务/门禁唯一权威 | STATE | |
| 9 | 授权范围/预算/有效期 | AUTHORIZATION | |
| 10 | 下一合法动作/命令/owner | STATE + capsule | |
| 11 | 未覆盖 Must 与 capsule | COVERAGE + TASKS | |
| 12 | 禁止事项/保护路径/写范围 | POLICY | |
| 13 | 门禁命令/oracle/证据 | ACCEPTANCE + schema | |
| 14 | 包完整性/负例 | checks + manifest | |
| 15 | 发布链形态映射/进度/证据/handoff | SHAPE.release / HANDOFF | |

## 机制覆盖抽查（按 APPLICABILITY）

- [ ] 每个 `REQUIRED` 机制有 owner Task + evidence kind + 真实证据或 `NOT_RUN`
- [ ] `CONDITIONAL` 有 trigger/owner；未触发写 `NOT_TRIGGERED`
- [ ] 临时原型写 `OBSERVED_NOT_RETAINED`/`EXTERNAL_EPHEMERAL`；没有把 HTML 复制进包
- [ ] 法律/合规、通知/许可、搜索/推荐、分析、支持、Provider 有 `domain-mechanisms.md` 要求的合同/证据
- [ ] 没有把 `PROTOTYPE_ONLY` 自动加进 Task；没有把 `TEST_CONTROL`/fixture 当产品需求

## Findings

| ID | severity | path | issue | fix |
|---|---|---|---|---|
| | `P0-P3` | | | |

## 负例（必须实际运行）

- [ ] 篡改 manifest → FAIL
- [ ] STATE 与 STARTS/TASKS/COVERAGE 冲突 → FAIL
- [ ] 缺 capsule → FAIL
- [ ] scope ∩ protected ≠ ∅ → FAIL
- [ ] 空 JUnit / 全 skip / echo PASS → FAIL
- [ ] Mock 当 LIVE / NOT_RUN 计 PASS → FAIL
- [ ] 错误形态产物/测试（纯前端带 SQL、CLI 带视觉、AI 无 eval、IoT 无设备矩阵）→ FAIL
- [ ] 环境缺失/未运行/阻断/模拟写成 N/A → FAIL
- [ ] 原型当成品 / 截图当基线 / Skill 安装当采用 → FAIL
- [ ] 临时原型被复制进包 / `prototype_refs` 标 `authoritative` / `PROTOTYPE_ONLY` 自动进 Task → FAIL

## 声明

`STRUCTURE/CONTRACT PASS` 不证明产品运行、测试、审查或发布；不得作为 Task DONE / START DONE / Release GO 的证据。
