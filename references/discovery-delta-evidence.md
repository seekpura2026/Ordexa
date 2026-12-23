# 两路发现、Delta、Task 切片与证据槽

> 规范 01.2 / 04.2 / 07.1 的包阶段落点。包阶段只检查“有没有可执行的发现/变更/切片/证据槽”，不运行测试、不伪造业务 Oracle。

## 1. 两路发现（01.2）

`ONEPACK_PLAN.discovery`：

```json
"discovery": {
  "product": {"source": "PRD / 用户旅程", "findings": ["..."]},
  "system":  {"source": "代码/API/DB/事件扫描", "findings": ["..."]},
  "merged":  [{"source_id": "REQ-1", "task_id": "T00", "case_ids": ["A-T00-1"]}]
}
```

`onepack.check_discovery_delta`：

- product/system 两个 source 都必须存在且**不能相同**；同一份自述复制两次不算独立发现；
- merged 行必须解析到存在的 Task/case；
- 缺 discovery / merged 为空 / 来源相同 → P1；
- 只证明“有两条来源不同的发现记录”，不证明发现内容正确。

## 2. Delta / 稳定 ID（01.2）

`ONEPACK_PLAN.delta`：

```json
"delta": {
  "mode": "GREENFIELD",
  "baseline": "ABSENT_GREENFIELD",
  "added": ["REQ-1"], "modified": [], "removed": [], "renamed": [],
  "affected_consumers": []
}
```

- `mode` 只能 `GREENFIELD` / `CHANGE`；
- `CHANGE` 必须有 `added/modified/removed/renamed/affected_consumers` 五个列表；
- `GREENFIELD` 必须有 baseline 说明；
- 稳定 ID 由 `coverage.source_id` 唯一性保证；重命名要在 `renamed` 保留旧/新关系。

## 3. Task 纵切（04.2）

`onepack.check_task_slicing`：

- Task 必须有**一个可观察结果**；出现“所有/全部/整个系统/all interfaces/entire system”等泛化结果 → P1；
- Task 必须有 `slice_basis`，说明为什么这是一个可独立验收的结果、写集/事务边界，以及拆分/合并理由；缺失或明显使用“按字数/段落/每 N 条”规则 → P1；
- 必须有 source_requirements 与 acceptance case；缺 → P1；
- 必须有 write scope；缺 → P2；
- 不得自依赖；→ P0；
- 同一 START 内所有 Task 的 source 数量完全相同 → P2 提示复核，不自动判错；
- 不按文件数/代码行数/人天/段落硬阈值切分（规范 04.2 禁止）。切片是语义判断，机器检查只能拒绝无理由的切法，不能代替规划者/复核者。

**动态重评估**：读完 START/Task 后，如发现新需求、错误边界或跨 Task 消费者，按规范 04.6 做范围决策（纳入当前切片/新增受控 Task/暂缓/拒绝）。一旦计划已冻结，任何 Task/START 增删改都必须走 `PLAN_MIGRATION.json`；`build_onepack` 在没有合法迁移记录时拒绝重写，`onepack verify` 在 plan digest 冲突或迁移未重绑时 P0/P1。不能靠重新 build 静默覆盖旧计划与旧证据。

## 4. 证据槽与业务 Oracle（07.1）

包阶段：

- `EXECUTION/ACCEPTANCE.json` 每个 gate 必须有 `oracle` 与 `required_artifacts`；缺 → P1；
- `quality_selection` 的 `BUSINESS_ORACLE` 必须绑定 case。

施工期可选：

```bash
python3 -I checks/evidence_check.py verify --root . --strict   # 非 legacy；legacy 可省略 --strict
```

检查 `EXECUTION/EVIDENCE_INDEX.json` 记录：

- `run_id/source_tree/command/expected/observed/artifacts`；
- `result=PASS` 必须有 run/source/command/exit=0/artifacts；
- `LIVE` 必须有 provider_live 证明；
- `BUSINESS_ORACLE` 必须有 `object_id/postcondition/readback`；
- `NOT_RUN` 不能当 PASS；
- **TDD**（`kind=TDD` 或含 `red/green/refactor`）：每个阶段必须有 `run_id/command/assertion/candidate_tree/test_data`。RED 必须失败（`exit_code != 0`），且必须有 `failure_type`/`failure_message`；只有 `ASSERTION / EXPECTED_FAILURE / NOT_IMPLEMENTED` 算行为失败，`ENVIRONMENT / COMPILE_ERROR / MISSING_DEPENDENCY / AUTH / TIMEOUT` 不算 RED。GREEN 必须通过（`exit_code == 0`）；red/green run 不同，候选可以不同（RED 是实现前、GREEN 是实现后）；最终候选等于 GREEN（无重构）或 REFACTOR 候选。REFACTOR 必须通过（`exit_code == 0`），run 与 red/green 不同，且必须在同一冻结候选上运行（`refactor.candidate_tree == 最终候选`）；重构若改变源码，必须重新 freeze 并重跑 GREEN/REFACTOR，不能把未冻结的源码当作最终候选。无重构时必须写 `refactor_reason`，此时最终候选必须等于 GREEN 候选。`equivalent_check` 必须有 `equivalent_reason`、独立 `equivalent_review.reviewer` 和 `equivalent_review.candidate_digest`。本地待实现模块缺失记 NOT_IMPLEMENTED；外部依赖缺失记 MISSING_DEPENDENCY，不算 RED。合同（Task `TDD_or_equivalent_check`）不缺，这项检查的是执行证据。

它输出 `STATIC/LINT_ONLY`、`can_close_*=false`；不证明 run_id 来自真实进程，真实 Runner/Git/Provider 仍由施工环境提供。
