# START HERE — 任意 Agent 的第一入口

你接手的是 **<package> 施工包 <version>**，状态 `PREPARED_NOT_EXECUTED`（scaffold；`CONTROL_PLANE_READY` 需 L6 条件全部达成）。先读事实，不要先写代码。

## 读取顺序

1. `ONEPACK_PLAN.json` / `construction/effective-plan.json` — START/Task/DAG。
2. `construction/starts/` / `construction/tasks/` — 当前 START 与 Task 上下文。
3. `CURRENT_SPEC/` 或 `contracts/current/` — 合同。
4. `EXECUTION/STARTS.json` / `TASKS.json` / `COVERAGE.json` / `ACCEPTANCE.json` — 账本；Acceptance 全部 `NOT_RUN`。
5. `state/STATE.json` — 唯一状态、当前 START、下一合法动作。
6. `PACKAGE_MANIFEST.md` / `MANIFEST.sha256` — 包身份。
7. `AGENTS.md` / `POLICY` — 施工硬规则。

## 接手验证

```bash
python3 -I checks/onepack.py verify --root .
python3 -I checks/onepack.py status --root .
python3 -I checks/onepack.py start START_00 --root .
```

`PASS/WARN` 才可 handoff。`AUTHORIZATION=PENDING` 只表示尚未开工；包阶段不需要用户批准包，也不要求用户审图。

## 独立团队审计

`EXECUTION/AUDIT_PLAN.json` 与角色 packet 由 `python3 -I scripts/finalize_package.py --phase build` 的 `team-audit-prepare` 步骤（即 `scripts/team_audit.py prepare --root .`）生成。按 packet 为每个必需角色启动 fresh 子 Agent，各自只写 `EXECUTION/AUDIT_RECEIPTS/<ROLE>.json`，然后：

```bash
python3 -I scripts/team_audit.py verify --root . --write
```

`TEAM_AUDIT_GATE.json` 为 `PASS/PASS_WITH_LIMITATIONS` 且无 P0/P1，`start`/`dispatch` 才可执行；缺失或失败会被 `TEAM_AUDIT_NOT_PASSED` 拒绝。

执行期可选：`scripts/evidence_check.py`（证据/TDD）、`scripts/verify_work.py`（收敛缺口）、`scripts/review_check.py --strict`（两阶段独立 Review）、`scripts/changes_check.py verify`（变更验证）。它们不是包门禁。

## 模式（Step 0，不可跳过）

先读 `EXECUTION/MODE.json`。没有就先按 `references/mode-router.md` 生成：

```bash
python3 -I checks/mode_route.py route --request mode-facts.json --write --root .
python3 -I checks/mode_route.py check --root .
```

模式是包级锁：`rigor_mode`（`START_GATED`/`SINGLE_MAINLINE`）、`package_mode`
（`IN_PACKAGE`/`MOTHER_PACKAGE`）、`profile`（`DEMO`/`DELIVERY`/`REGULATED`）。
默认 `START_GATED + IN_PACKAGE + DELIVERY`；`SINGLE_MAINLINE` 只用于单 Agent/小团队
且满足事实条件；`MOTHER_PACKAGE` 只用于包外 workspace。不要在任务中途静默换模式。

## 变更控制（施工开始后）

施工中出现测试需要合法改写、工具新增/升级、设计分区/组合页变化、实际页面与设计稿
不一致，或需要新增控制面命令时，先写 `EXECUTION/CHANGE_CONTROL.json`，不要临时改
控制面或覆盖历史证据：

```bash
python3 -I checks/change_control.py validate --root .
```

账本包含 `test_revisions`、`tooling_register`、`design_revisions`、
`design_conformance`、`control_plane_extensions`。`design_conformance` 必须逐页逐
分区标 `IMPLEMENTED / MAPPED_EQUIVALENT / DEFERRED / GAP`，用来区分真缺口与映射
问题。规则和降本方式（基线批处理、页面级设计观察复用、DEMO/DELIVERY/REGULATED）
见 `references/change-control.md`。账本通过只是结构检查，不等于测试/运行/业务验收。

## 边界

- 包阶段只保证：计划、合同、验收槽、START/Task 上下文、状态、manifest 齐全，能按 START 执行。
- 施工/发布（代码、测试、浏览器、UX/视觉、A11y、性能、A/B、部署、Release）由施工 Agent 执行，不属于 `onepack verify`。
- 每个 START 完成后 STOP + handoff；不要自动进入下一个 START。
- `PASS/WARN` 是 `LINT_ONLY`，不能关闭 Task/START/Release。
