# 主规范 → skill 映射（升级用）

> 规范正文：`references/spec.md`，948 行，sha256 `1d138ccb…01e97`。
> 升级时必须更新本表、`SKILL_VERSION.json` 和对应规则/模板；不能只改 `SKILL.md` 文案。

| 规范章节 | 规范要求 | skill 落点 | 机器检查/测试 |
|---|---|---|---|
| 00 阅读/执行语义 | 9 编组、状态分离、无附带执行器、四种渐进 | `SKILL.md`、`references/package-model.md` | `onepack` 报告 `STATIC/LINT_ONLY`；不声称执行 |
| 01 项目真相/覆盖 | 双向发现、责任闭包、source→delta→capsule、稳定 ID | `EXECUTION/PRD_INDEX`、`ONEPACK_PLAN`、`package-model`；`CHANGES/`/`openspec/changes/` | 包阶段覆盖映射；`onepack verify` 不要求 `COVERED`；CHANGE 模式要求 active change；`changes_check` 校验/验证/归档 delta |
| 02 宿主/能力/Skill | 14 类能力、采用链、渐进加载、A/B 独立 | `references/professional-capability-plan.md`、`execution-contract.md`；可选 `CAPABILITY_PLAN` | 包阶段不伪造 `HOST_PROVEN`；`ux`/execution 模式 |
| 03 产品/UX/API/数据/AI/安全/NFR | UX 决策、渐进披露/增强、表单/结算、纵向合同、数据/AI/安全/性能 | `CURRENT_SPEC` 或 `contracts/`、`ux_design_contract`、Task `impact_profile/quality_selection/ux_*` | `quality_rules.py`；`onepack` UX 设计源/Token/组件/基线/缺族检查 |
| 04 Task/START/授权 | Task 一个可观察结果；START 授权/依赖/STOP；04.3/04.4/04.5 输入合同 | `ONEPACK_PLAN`、`build_onepack.py`、Task/START contexts | `onepack verify` 的 `spec-inputs`；`build_onepack` 生成字段 |
| 05 Task/START 执行 | 状态机、TDD、正式测试/冻结候选、A/B、最终 Commit、START 集成/复用/STOP | `references/execution-contract.md`（施工期）；Task `TDD_or_equivalent_check`；START `regression_scope` | 包阶段生成合同/证据槽；施工期 `evidence_check.py` 校验 RED/GREEN/REFACTOR（RED 行为失败且 `failure_type` 合法、GREEN/REFACTOR 必通过、阶段命令/断言/候选/测试数据齐全、run 不同、无重构需 reason、EQUIVALENT 需 reason + 独立 reviewer + 候选绑定）；`verify_work.py` 输出收敛缺口；`review_check.py` 校验两阶段独立 Review；`onepack` 不执行 |
| 06 动态测试/UX/视觉 | 影响选测、五种 E2E、16 视觉面、专项 | `quality_rules.py`；Task `quality_selection`/`formal_test_plan`；`UX_GATES` | UI/API/DB/事件/AI/安全/性能族 P1；UX 合同/视觉基线槽 |
| 07 证据/状态/反作弊 | 原生证据、三状态、P0–P3、DONE/Release、机器合同不等于执行 | `references/execution-contract.md`；`onepack` `limitations` | `STATIC/LINT_ONLY`、`can_close_*=false`；包阶段不冒充 PASS |
| 08 发布/运维 | Fresh/Staging/RC/Production/Smoke/恢复 | `system_gates` / `START_SYSTEM_VERIFY`；`deployment-and-full-system-verification.md` | `onepack` 检查系统门层/测试/依赖；shape release 缺门 P1 |
| 09 采用/交接 | 控制面逻辑职责、handoff、唯一入口 | `onepack.py start/dispatch/status`；`HANDOFF` | `onepack start` 生成当前 START 上下文；`verify_skill` 链测试 |
| 附录 34 机制 | 候选/可选 Provider，不是安装清单 | `CAPABILITY_PLAN`/`tooling-portfolio.md`（可选） | 不把安装/引用当采用 |

## 升级流程（必须按顺序）

1. **换规范快照**：用新的 `references/spec.md` 替换，记录 `sha256/lines/version`；更新 `SKILL_VERSION.json`、`SKILL.md` 顶部 digest。
2. **改映射**：更新本表；标出新增/修改/删除的职责。
3. **改机器规则**：优先改 `quality_rules.py`/`onepack.py`/`build_onepack.py`/`ONEPACK_PLAN` schema；不要只改文案。
4. **保持三形态兼容**：execution-ledger（`EXECUTION/STARTS+TASKS`）、effective-plan（`construction/effective-plan.json`）、state-tasks（`state/STATE+tasks`）必须继续 `onepack verify` 无 P0/P1（PASS 或 WARN；legacy 包可能因无 gate 文件 WARN）。
5. **跑回归**：
   ```bash
   python3 -I checks/verify_skill.py
   python3 -I checks/fixtures/run_fixtures.py
   python3 -I checks/onepack.py verify --root <execution-ledger>
   python3 -I checks/onepack.py verify --root <effective-plan>
   python3 -I checks/onepack.py verify --root <state-tasks>
   ```
6. **版本/回滚**：更新 `SKILL_VERSION.json` 与 `CHANGELOG.md`；保留旧 skill 备份；`SKILL_VERIFY.json` 必须是 PASS 才能发布。
7. **安装**：skill 目录即安装体；替换 `~/.claude/skills/engineering-delivery`，无额外构建步骤。
8. **收口（v2.5）**：`verify_spec_coverage.py --strict` 只接受 `CORE/OPTIONAL/N/A`；`MISSING/LEGACY/DOC` 均为失败。`OPTIONAL` 必须有 artifact/owner，`N/A` 必须有 reason/approved_by。
9. **外部机制吸收（v3.1/v3.2/v3.3）**：见 `references/absorption-superpowers-openspec.md` 与 `references/framework-research.md`。v3.1 TDD 执行证据；v3.2 `changes_check` 变更生命周期；v3.3 change verify、`verify_work` 收敛、`review_check` 两阶段 Review、START `regression_scope`、`skill_lint`。只吸收执行/变更层，不换 one-pack 底座；吸收项必须有机器检查，不能只写文档。
10. **执行层检查不进门禁**：`evidence_check`/`verify_work`/`review_check`/`changes_check verify` 只输出证据/缺口/告警，不关闭 Task/START/Release；包门禁仍是 `onepack verify`。

## 禁止

- 只改 `SKILL.md` 文案，不改规则/生成器/测试。
- 把施工期门禁塞进 `onepack verify`。
- 要求 `COVERED`/`CURRENT_SPEC`/固定 START 数量。
- 用单个参考包的固定 START/Task 编号硬编码；用 `system_gates` 表达拓扑。
- 修改用户包来让 skill 通过。
