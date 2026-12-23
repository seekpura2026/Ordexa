# 全链路再审计（v3.4.0）

> 6 个独立只读审计组：控制面/架构、规范对齐、测试/质量/证据、安全/发布、UX/视觉、文档与全新 PRD 包。
> 审计后已修复 P0/P1；剩余项在 §5 明确列出。规范快照：`references/spec.md` 948 行 v1.1，sha256 `1d138ccb…01e97`。

## 1. 结论

- 生成包主链：`build_onepack → onepack verify/status/doctor/start/dispatch → 状态 overlay → verify_work/evidence/review → changes verify/archive` 已跑通。
- 当前 `verify_skill` **66 步 PASS**，fixtures **19/19**，coverage strict **60 组 / CORE 27 / OPTIONAL 32 / N/A 1**。
- 三种参考形态均为 **PASS 或 WARN，无 P0/P1**；WARN 原因是 legacy 包没有可执行 acceptance gate 文件，按 P2 记录，不是本次回归失败。
- 包阶段仍只输出 `STATIC/LINT_ONLY`、`gate_eligible=false`、`can_close_*=false`，不运行测试/浏览器/部署/Release。
- 已清除旧包名称、旧专属 ID/计数与对比式行文；`references/spec.md` 使用项目采用的 948 行 v1.1，未私改正文。

## 2. P0（已修复）

| 问题 | 修复 |
|---|---|
| 规范快照不一致：skill 为 901 行，项目采用 948 行 v1.1 | 同步 948 v1.1；`SKILL_VERSION`/`SKILL.md`/`spec-index`/coverage 账本同步；新增 v1.1 八组（GREENFIELD_NO_SYSTEM、chain 授权、START 状态机/回退、candidate identity、可信恢复、release authorization/rc_receipt、同制品、chain 对象） |
| 零 acceptance gate / 悬空 case 可通过 build+verify | build 要求 acceptance 非空、Task↔gate 双向绑定、case 闭包；onepack 拒绝空 ACCEPTANCE/未知 case；新增零 gate 负例 |
| 伪造 `release_status=GO` / `product_status=COMPLETE` 可 PASS | onepack 扫描所有 state/RELEASE 视图；GO 缺 artifact/auth/RC/same_artifact 直接 P0；新增 false-completion 负例 |
| Task 依赖环未检查 | build/onepack 增加 Task DAG 环检测 P0 |
| 依赖缩进错误导致门禁崩溃 | 修复 `TASK_UNKNOWN_DEP` 分支；回归覆盖 |

## 3. P1（已修复）

- **START/授权**：`start`/`dispatch` 必须当前 START；legacy 形态无 current 指针 fail-closed；`--force` 仅预览，`--force --write` 拒绝；`dispatch` 要求 `AUTHORIZATION.json` 为 GRANTED 且 scope 覆盖该 START；生成包写 PENDING 授权。
- **身份/清单**：`HANDOFF.json` 移出不可变 manifest；manifest 路径必须相对且包内；空 manifest、未列文件、路径穿越均报错；source 指向上游 `ONEPACK_PLAN.json`，`capsule_path/capsule_sha256` 单独校验。
- **包构建**：缺少 discovery/delta/合同/acceptance 时 build 不写“就绪”入口；不再硬编码 `CONTROL_PLANE_READY`（L6 未达成时只标 `PREPARED_NOT_EXECUTED` scaffold）。
- **system gates**：要求已知 layer、真实 command、test paths；SYSTEM START 依赖全部领域 START；LAYER_DUE 增加 LOCAL_FRESH/MIGRATION_RECOVERY。
- **保护路径**：生成默认 `POLICY.json`；Task 写/测试范围不得与 `EXECUTION/`、`state/`、manifest、合同及 secret patterns 相交；绝对路径/`..` P0。
- **Task/质量**：Task 必须绑定真实 gate；checkout 自动要求 `CONCURRENCY_IDEMPOTENCY`；partial impact 会合并默认值并从 `affected_layers` 推导 UI；host-aware UI 族（Web 键盘/布局，小程序触控）；Q10 只由 SECURITY 覆盖；未知 Q/V/technique/layer 报错；N/A/CONDITIONAL 必须有 reason/trigger。
- **TDD/证据**：RED 与 GREEN 允许不同候选（RED 实现前、GREEN 实现后）；最终候选等于 GREEN 或 REFACTOR；空证据 NOT_RUN，损坏证据 FAIL；`verify_work` 校验 evidence 的 Task/case/gate 绑定。
- **变更**：`archive` 默认要求 verify PASS；WARN/CRITICAL 拒绝；`--allow-unverified` 仅结构归档；`--specs CURRENT_SPEC` 支持扁平布局。
- **回归**：新增 shape detect、system gate、force-write、authorization、zero-acceptance、task-cycle、policy、false-completion、state/start 等负例。

## 4. 全链实测

### 4.1 全新 PRD 包

- 输入：11,334 行生产 PRD（sha `6f1053…`）。
- 抽取：651 section、2,014 条句级摘录（965 MUST / 1,049 SHOULD）；2,014/2,014 locator 合法；1,540 条连续逐字、283 空白差异、191 条多句拼接，故报告不再声称“全部逐字”。
- 输出：11 START / 76 Task / 232 gates / 2,246 source rows。
- `onepack verify` PASS；包内 runner PASS；`build_onepack --check` PASS；`start S1` 正常，`start S2` 在 S1 未闭合时拒绝。

### 4.2 三种参考形态

- execution-ledger / effective-plan / state-tasks 均能被识别；`onepack verify` 均为 PASS 或 WARN，无 P0/P1。
- 三者均无 gate 文件，报告 P2 `ACCEPTANCE_NOT_FOUND`；不伪称可执行验收。
- 旧包内自带 runner 缺少 `quality_rules.py`，属于旧工件问题；skill 新生成包已修复并自带依赖。

## 5. 残余风险（未用假检查掩盖）

- **R-01 完整 A/B**：`review_check` 只校验两阶段回执形状/同候选/不同 context-run，不证明 reviewer 真实独立、host receipt、P0/P1 原审复验。
- **R-02 Change 语义**：`changes_check verify` 只查结构化证据表，不做代码搜索/实现证明；默认 archive 已验证，但仍是文本级。
- **R-03 收敛**：`verify_work` 只读状态/证据文件，不运行测试/DB/Provider；当前 START 的收敛不代表全系统完成，需 `--scope all`。
- **R-04 Legacy**：三种参考形态的 source/manifest/quality/state 严格检查按生成包启用；legacy 仅结构 PASS/WARN。
- **R-05 UX 产物**：自动补齐质量族已修，但设计基线 `design_baseline_id`、UX_GATES、UI_CONSTRUCTION_POLICY、页面/组件/Token/状态合同仍主要靠执行层提供；本审计只加了 N/A/条件检查，未伪造基线。
- **R-06 每技术族独立 case**：`quality_selection` 共享 Task acceptance IDs，`checks[]` 未生成独立 case/证据；这是下一步。
- **R-07 外部机制**：repo map/impact scan、MCP 安全清单、live 工作流 eval 仍未实现（P1-7/8/9）。
- **R-08 发布**：`RELEASE.json` 的 GO 缺证已能 P0 拦截，但 Fresh/Staging/RC/Smoke 的真实执行仍属发布环境；包内只规划 system gates。

## 6. 回归

| 检查 | 结果 |
|---|---|
| `verify_skill` | **PASS，66 步** |
| fixtures | **19/19** |
| coverage strict | **60 组：CORE 27 / OPTIONAL 32 / N/A 1** |
| `skill_lint` | PASS |
| 三种参考形态 | PASS/WARN，无 P0/P1 |
| 全新 PRD 包 | PASS（11 START / 76 Task / 232 gates） |
| 模板 manifest | 78 条，`--check` PASS |
| 冻结示例包 zip | 校验和 `0ccee7e2…` 未变 |

## 7. 结论

v3.4.0 的主链控制面已从“结构能跑”推进到“域/验收/状态/身份/授权/发布声明有机器边界”。剩余风险集中在真实执行、完整 A/B、UX 设计产物和外部环境，不应在包阶段伪装为已完成。
