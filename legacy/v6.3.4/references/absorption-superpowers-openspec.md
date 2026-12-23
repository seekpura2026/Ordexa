# 吸收 Superpowers / OpenSpec：准确分工与升级路线

> 结论：**不换底座，按层吸收**。我们的 one-pack/START/合同/验收是独有层；Superpowers 强在执行纪律；OpenSpec 强在变更生命周期。
> 研究来源：Superpowers README + `subagent-driven-development`/`test-driven-development`/`verification-before-completion` SKILL.md；OpenSpec README + `openspec-propose`/`openspec-verify-change`/`openspec-archive-change` SKILL.md。

## 1. 三层定位

| 层 | 我们 | Superpowers | OpenSpec |
|---|---|---|---|
| 包/链 | PRD→一体包、START/Task、合同、验收、system gates | 无 | 无（按 change 文件夹） |
| 执行 | 合同/证据槽 + 可选协议 | Brainstorm→plan→worktree→subagent per task→TDD→review→finish | tasks checklist；无执行器 |
| 变更 | `delta` 字段/检查 | 弱（plan 变了就改） | proposal/delta/design/tasks→verify→archive |

## 2. 我们已经有 TDD，但只到合同层

- 规范 05.1/05.2：`RED_VERIFIED / EQUIVALENT_CHECK`；
- `task-capsule.md`：`TDD_or_equivalent_check`；
- `build_onepack.py`：写入 Task 合同/上下文；
- `onepack`：已把 `TDD_or_equivalent_check` 作为生成包核心字段 **P1**；
- `evidence_check.py` 已加 TDD 证据门禁：
  - RED 必须 `exit_code != 0`；
  - GREEN 必须 `exit_code == 0`；
  - REFACTOR 必须 `exit_code == 0`，或在无重构时写 `refactor_reason`；
  - 同一 Task/候选，red/green run 不同，refactor run 再不同；
  - 三阶段都要有命令、断言、候选与测试数据；
  - `EQUIVALENT_CHECK` 必须有 reason。

**TDD 合同层已有；本轮补的是执行证据门禁：REFACTOR 在 GREEN 之后、正式测试之前执行；R6 起 GREEN/REFACTOR 期间冻结候选保持不变，改源必须重新 freeze。**

## 3. 吸收 Superpowers（只吸收执行纪律）

| 机制 | 我们现状 | 决定 |
|---|---|---|
| TDD Iron Law（无失败测试不写实现） | 合同有，执行门禁已补；v5.30 起按行为而不是按 gate | **已吸收**：`evidence_check` RED/GREEN/REFACTOR；每条 reviewed DER 生成一个 `BEH-*`，一行为一 gate/测试节点/循环；详见 `references/tdd-behavior.md` |
| Verification before completion | `evidence_check` 有 run/source/exit/artifacts | **已吸收/加强** |
| 每 Task 独立实现 + 审查 | 我们有 A/B 合同/旧 receipts，但没有执行器 | **v3.2**：可选 `execution_check` 逐 Task 审查回执 |
| Worktree/隔离 | `dynamic-plan-and-ownership` 文档 | **OPTIONAL**，不强制 |
| Brainstorm/design sign-off | 我们不要求用户 brainstorm；PRD 是权威 | **不吸收为硬门禁** |
| 2–5 分钟 task 粒度 | 我们按可观察结果切 Task | **不吸收**（规范 04.2 明确反对固定粒度） |
| 自动触发 skills | 我们是显式 skill | **OPTIONAL**，不靠自动触发证明质量 |

## 4. 吸收 OpenSpec（只吸收变更生命周期）

| 机制 | 我们现状 | 决定 |
|---|---|---|
| `changes/<id>/proposal.md` | 无 | **已吸收 v3.2**：`CHANGES/` 或 `openspec/changes/` |
| delta specs（ADDED/MODIFIED/REMOVED/RENAMED） | 有 `delta` 字段/检查 | **已吸收 v3.2**：delta 落到 change 文件夹 |
| `design.md` / `tasks.md` | 有 design/decisions、TASKS | **已吸收 v3.2**：change 级 design/tasks |
| `validate` / `verify-change` | 有 `onepack verify`/`evidence_check` | **已吸收 v3.2**：`changes_check validate` 附加检查 |
| `archive` 合并回主 specs | 无 | **已吸收 v3.2**：`changes_check archive` 文本级合并 |
| brownfield 多仓 stores | 弱 | **OPTIONAL/后续**，不先做多仓 |
| 一个 change 就是全部 | 我们是多 START 系统包 | **不吸收**：change 是包的增量，不是包本身 |

## 5. 版本路线

### v3.1（已完成）
- TDD RED/GREEN/REFACTOR 证据门禁；
- `TDD_or_equivalent_check` 生成包核心字段 P1；
- `verify_skill` 32 步（含 TDD 正/负例）。

### v3.2（已完成）
- `CHANGES/<change-id>/` 与 `openspec/changes/` 双布局：proposal、delta specs、design、tasks；
- `changes_check.py`：`validate`（delta 头、场景、SHALL/MUST、任务清单）与 `archive`（ADDED/MODIFIED/REMOVED/RENAMED 文本级合并 + 历史归档）；
- `onepack` 对生成包的 `delta.mode=CHANGE` 要求至少一个 active change；GREENFIELD 可无；
- `build_onepack` 把 `changes_check.py` 复制进包内 `scripts/`；
- `verify_skill` 增加 `changes-validate` / `changes-archive` / `changes-negative` / `change-mode-gate` / `change-mode-admit`；
- 不把 change 变成第二套 Task/START 计划。

### v3.3（按需）
- `execution_check` 逐 Task 子 Agent 审查回执、候选/Commit 同源；
- worktree/隔离作为可选执行配置；
- 仍不进包阶段门禁。

## 6. 不吸收清单

- 不把 Superpowers 的 2–5 分钟 task、强制 human design sign-off、自动 skill 触发当作硬规则；
- 不把 OpenSpec 的“一个 change = 全部”替代 START/Task/系统门；
- 不引入第二套 Commit/Review 流程；
- 不因为工具数量/安装成功宣称质量。

## 7. 判据

- 吸收后三种参考形态仍 `onepack verify` 无 P0/P1（PASS 或 WARN）；
- `verify_spec_coverage --strict` 仍 PASS；
- Superpowers 吸收项有执行证据门禁（不是文档）；
- OpenSpec 吸收项有 change 文件夹/validate/archive（不是字段摆设）；
- 包阶段仍只 `STATIC/LINT_ONLY`，施工/发布仍由执行层负责。
