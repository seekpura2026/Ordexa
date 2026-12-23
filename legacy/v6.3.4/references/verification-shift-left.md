# 验证左移与晚期复验（规范 05.6 / 06.1 / 08.5）

> 结论：**首次验证放在最低可观察层；Staging/RC 是集成复验，首次验证在更低层。**
> 晚期仍需要真实环境、全量 Journey、独立 RC 和生产 Smoke；这些不能被“左移”取消，只能被更早的聚焦证据支撑。

## 1. 测试层级与首次运行责任

| 层 | `first_run_due` | 内容 | 后期如何复验 |
|---|---|---|---|
| `TASK_FOCUSED` | Task 的 `TESTED_CANDIDATE` | 单元、合同、受影响 Journey 的 focused E2E、负例/恢复、迁移 dry-run、UI/a11y/视觉（适用） | START 集成树重跑受影响项 |
| `START_INTEGRATION` | 本 START `CLOSED_DONE` 前 | 本 START 新增跨 Task 旅程、共享合同/角色流/数据组合、集成边界 | Staging 复验 |
| `STAGING_FULL` | Staging 部署后 | 全量 Journey、跨服务/Provider、真实 DB/浏览器/队列 | RC 独立复跑 |
| `RC_INDEPENDENT` | RC 冻结后 | 独立环境/上下文复现、全量或风险抽样、制品同源 | 生产前核对 RC 回执 |
| `PRODUCTION_SMOKE` | 生产发布后 | 只读 Smoke、适用合成写、观测 | 运营期持续 |

一条测试可以有多个复验层，但**第一次运行必须尽可能低**。如果某条核心 Journey 的 `first_run_due=STAGING_FULL` 或 `RC_INDEPENDENT`，必须证明它在 Task 层不可观察（例如只有真实 Provider/全系统才成立），否则是验证债务。

## 2. 左移规则

1. **第一条纵切尽早端到端**：Bootstrap 后第一个真实用户旅程就要有 focused E2E，不等到 Staging。
2. **谁改谁证**：每个 Task 对受影响 Journey 负 first-run 责任；Staging/RC 只做聚合复验，不是唯一 Owner。
3. **START 闭合即集成**：每个 START 关闭前跑本 START 的集成 Journey；不能把跨 Task 组合全部推到最后一个 START。
4. **Journey 有 canonical owner**：`TEST_OWNERSHIP` 指定 owner Task/START 与 consumer；consumer 只读并证明正/反/恢复。
5. **发布阶段只复验**：同一行为在 Task/START 已有当前候选证据，Staging/RC 重跑受影响项与全量风险项；不是第一次发现。
6. **测试债务门禁**：新增 P0/P1、关键 Journey `NOT_RUN`、flaky 未定位、迁移未 dry-run → 阻断 START `CLOSED_DONE`；不得“留到晚期一起修”。
7. **缺陷趋势 STOP**：每个 START 的修复量/回归量持续上升，说明切片、合同或集成边界有问题；停下一 START，重切/补合同，不把债务推到发布。
8. **不可左移的项**：生产专属证据、真实 Provider LIVE、实机/OTA、商店审核、法务/隐私批准、生产规模性能；这些标 `PRODUCTION_ONLY`/`HOLD_EXTERNAL`，不得伪造早期 PASS。

## 3. 反模式：晚期大爆炸验证

**症状**：

- 前面 Task 只做单元/合同测试，Staging 才第一次跑全量 E2E；
- Staging/RC 一次出现大量修复，修复又改变候选，导致全量重跑；
- 关键 Journey 直到 Staging 才第一次被真实浏览器/DB/Provider 验证；
- 发布前“修一周”，RC 回执与最终 Tree 对不上；
- 用“后面会全量测”作为当前 Task 不做 focused E2E 的理由。

**修复**：

- 把 Journey 的 canonical owner 分配到最早能观察它的 Task/START；
- 每个 Task 的 `acceptance` 加受影响 Journey 的 focused E2E；
- 每个 START 的 `INTEGRATION_GATES` 设 `due_start`，到期未证明就阻断；
- Staging/RC 只保留聚合、跨系统、真实环境、独立复验价值；
- 用 `recheck_of` 记录复验来源，不把复验写成 first-run。

## 4. 层级结合原则

| 层 | 责任 | 不足 | 结合方式 |
|---|---|---|---|
| Task | TDD、focused E2E、单 Commit/worktree、合并后复验、有界重试 | 只有执行器/合同测试时，产品 E2E 仍缺位 | 保留 Task 纪律，补真实 focused E2E |
| START | 集成闭合、共享合同/角色流/数据组合 | 把所有组合推到最后一个 START 会放大晚期修复 | 每个 START 关闭前完成本层集成 |
| Staging / RC | 全量 Journey、跨服务/Provider、独立复验 | 首次验证放到这里会形成晚期大爆炸 | 只做聚合、环境、独立复验 |
| Production | 只读 Smoke、运行观测、恢复 | 生产专属证据不可左移 | 标 `PRODUCTION_ONLY`，不得伪造早期 PASS |

**规则**：Task 早证、START 集证、Staging/RC 复证、Production 只读 Smoke；每层有 `first_run_due` 与 `recheck_of`，不把“左移”变成取消晚期真实环境验证。
