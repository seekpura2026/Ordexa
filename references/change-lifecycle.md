# 变更生命周期（OpenSpec 吸收）

> 规范 01.2 Delta / 09.3 adoption-start-task-acceptance 的增量层。它补的是“包建好之后怎么改”，不是第二套 START/Task 计划。
> 工具：`templates/package/checks/changes_check.py`；模板：`templates/package/CHANGES/`。

## 1. 何时用

- `delta.mode=CHANGE`（改既有系统/契约）时，生成包必须至少有一个 active change；`onepack verify` 检查（P1）。
- `GREENFIELD` 新包可以没有 change；变更生命周期只在需要改的时候启用。
- 包阶段仍只证明结构；change 的 tasks/验收不替代 START/Task/acceptance，也不进包门禁。

## 2. 目录

```
openspec/                      # 原生 OpenSpec 布局，优先识别
  specs/<capability>/spec.md
  changes/<change-id>/
    proposal.md
    design.md                  # 可选
    tasks.md
    specs/<capability>/spec.md # delta
  changes/archive/<date>-<id>/

CHANGES/                       # 自包含替代布局
  specs/<capability>/spec.md   # archive 合并目标
  <change-id>/...
  archive/<date>-<id>/
```

`archive --specs CURRENT_SPEC` 可把合并目标指向包内权威合同；默认用同布局的 `specs/`。

## 3. 校验规则

`changes_check.py validate`：

- change id / capability 名必须 kebab-case；
- `proposal.md` 必须有非空 `## Why`、`## What Changes`、`## Impact`；
- 至少一个 `specs/<capability>/spec.md` delta；
- delta 至少一个 `## ADDED|MODIFIED|REMOVED|RENAMED Requirements`；
- ADDED/MODIFIED：每个 `### Requirement:` 必须有 `#### Scenario:` 且正文含 `SHALL`/`MUST`；
- REMOVED：必须有 requirement 名；
- RENAMED：必须有 `FROM:`/`TO:` 对；
- `tasks.md` 必须有编号 section 与 `- [ ] 1.1` 形式清单。

## 4. 变更验证

`changes_check verify --change <id>` 在结构校验之上做三维检查：

- **Completeness**：`tasks.md` 的所有 `- [ ]` 必须变成 `- [x]`；
- **Correctness**：每个 ADDED/MODIFIED/REMOVED/RENAMED 需求在 `verification.md` 的 `## Requirements` 表中必须有一行，且 `Implementation`、`Test`、`Evidence` 非空、`Status` 为 `VERIFIED`（REMOVED 允许 `Implementation=-`）；
- **Coherence**：`design.md` 中的 `## Decision/Approach/Architecture/Design Decision` 必须在 `## Design Adherence` 表中映射为 `FOLLOWED`/`VERIFIED` + 证据；`DIVERGED`/缺失是 WARNING，不能算通过。

输出 CRITICAL/WARNING/SUGGESTION；`result=FAIL` 表示存在 CRITICAL。它只证明“变更文件里有结构化证据”，不运行代码、不证明实现正确。

## 5. 归档合并

`archive --change <id>`：

1. 默认先跑 `verify`，有 CRITICAL/WARNING 则拒绝归档；`--allow-unverified` 仅允许结构归档；
2. 把每个 delta 按 capability 合并进 base spec：
   - ADDED 追加（同名冲突报错）；
   - MODIFIED 替换（base 缺失报错）；
   - REMOVED 删除（base 缺失报错）；
   - RENAMED 改标题（FROM 缺失报错）；
3. 移动到 `archive/<YYYY-MM-DD>-<id>/`。

合并先在内存里完成全部 capability；任一 capability 失败则**不写任何 base spec、不移动 change**。它是**文本级**合并，不是语义证明；归档后仍要 review base spec，并按包的 START/Task 流程做真实验收。

## 6. change → Task/START 绑定（v4.1）

新包用 `change_bindings` 把 change 生命周期挂到 Task/START：

```json
{"change_id": "add-booking", "tasks": ["T-..."], "start_id": "S1",
 "archive_after": "TASK_CLOSE|START_CLOSE", "rollback": "PLAN_MIGRATION.rollback"}
```

`onepack` 检查：

- CHANGE 模式有 active change 却没有 binding → P2；
- binding 的 change 必须是 active change；
- Task/START 必须存在；
- `archive_after` 只能是 `TASK_CLOSE` 或 `START_CLOSE`。

归档边界：

- `TASK_CLOSE`：相关 Task 的 `execution_gate task` 通过后归档；
- `START_CLOSE`：START 的 `execution_gate start` 通过后归档；
- `archive` 只做 delta 文本合并，不是 rollback；回滚仍走 `PLAN_MIGRATION.rollback` / 数据迁移 / Release 回滚。

## 7. 边界

- 不把 change 当 START/Task/DAG；一个 change 可以跨多个 Task，但每个 Task 仍必须绑定 acceptance case。
- 不因有 change 文件夹就声称需求已实现或测试通过。
- change 的 tasks 是执行清单，不替代 `EXECUTION/TASKS.json` 的合同与证据槽。
- 不在包阶段运行 change 的实现/测试。

## v6
- `PLAN_MIGRATION` carries `replay_required`, `rewind_to_start` and `spec_change_ref`.
- `onepack replay --write` records `EXECUTION/REPLAY.json`; `legal_gate` returns `REPLAY_REQUIRED` or `REWIND_INVALID` until replay is complete.
- Old evidence is read-only; a replayed source/spec change makes prior evidence `EVIDENCE_STALE`.
- `ROUND_LEDGER.epoch` changes with source/spec changes; do not edit the ledger by hand.

## v6.3.3 执行期变更控制

`references/change-control.md` 与 `EXECUTION/CHANGE_CONTROL.json` 补的是 change
生命周期之后的执行期合法入口：测试修订、工具登记、设计修订、竣工符合性和控制面
扩展。它不是第二套 START/Task；业务规格变化仍走本文件的 change/delta，执行层变化
才走 `CHANGE_CONTROL`。两者可以同时存在：change 说明“需求为什么变”，
`CHANGE_CONTROL` 说明“既有测试/工具/设计/控制面如何合法地跟着变”。
