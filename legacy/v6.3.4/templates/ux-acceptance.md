# UX 验收卡（规范 06.4）

> 只在有 UI/交互或调用者体验责任时适用；无 UI 项目不伪造浏览器检查，但必须审领域行为、错误语义、调用者恢复与外部责任。
> G0–G12 的机器记录在 `EXECUTION/UX_GATES.json`；G6/G7/G12 与 V12/V15 的 `MANUAL` 必须绑定独立 reviewer 和真实证据，不能被静态审计升级为 PASS。

## 1. 旅程链

`journey_id → barrier（用户障碍）→ ux_decision_id → route/component/state/copy → case_id → runner + oracle → review`

每条关键旅程至少覆盖：入口可发现、关键事实在决策前可见、主操作与下一步清楚、错误可定位、失败可恢复、权限/价格/风险不被隐藏。

## 2. 必查项

| 项 | 通过条件 | 证据 |
|---|---|---|
| 任务完成 | 新用户按真实入口完成目标 | E2E/可用性记录，不用“看起来能点” |
| 信息层级 | 首屏关键事实、主次操作、渐进披露合理 | 真实截图 + Review A |
| 表单 | 字段必要性、默认/复用、错误位置、输入保留、支付未知态 | 正/反/恢复用例 |
| 状态 | 空/加载/错误/部分/冲突/拒绝/未知/成功/恢复 | 真实触发截图/Trace |
| 可访问性 | 语义、键盘/焦点、对比度、错误提示；适用时 axe | 自动结果 + 手工检查 |
| 跨端 | 同一对象在支持的端上行为/状态连续 | 真机/模拟器分开记录 |
| 文案/多语 | 关键文案、占位、复数、长度、locale/RTL | content 合同 + 截图 |
| 无假成功 | 无 demo 业务副作用、无静态 Toast 冒充提交 | 网络/DB/事件后置 |

## 3. 记录

```text
journey_id:
ux_decision_ids[]:
case_ids[]:
reviewer_role: A
candidate_tree:
viewports/devices/locales/themes:
evidence_refs[]:
claim_limitations[]:       # 无真实用户研究时只写可证伪假设，不写完成率/转化率提升
verdict: PASS | FAIL | BLOCKED | NOT_APPLICABLE
```

## 4. 拒绝

- 用页面数量、截图数量或“设计稿已看”代替任务完成。
- 把 mock/静态数据/Toast 当业务成功。
- 无真实用户研究却声明理解率、完成率、转化率改善。
- 坏实现通过更新截图自我批准。

## 谁执行

找出并验证这些 UX 责任是**施工 Agent**的工作；主 Agent 负责真实运行、截图/Trace、axe/键盘、派发独立 Review A。用户只决定产品事实、设计方向与授权，不需要亲自做可用性测试或审美复核。`MANUAL` 指独立 reviewer/专业复核，不等于用户作业；无环境/无 reviewer 记 `BLOCKED/ENVIRONMENT_MISSING`。

