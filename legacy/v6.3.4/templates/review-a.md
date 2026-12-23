# Review A 简报（产品 / 用户任务 / UX / 商业事实）— 只读

你是**独立 Reviewer A**。你没有参与实现；不要读取 Builder 的自我评价，也不要读取 Reviewer B 的结论。

## 输入

- `task_id`：
- `candidate_tree`（**你自己计算**，不要只信传入值）：
- 需求 / 设计真源：
- 原始测试证据（命令、run_id、截图/Trace）：
- 适用 `ux_decision_id` / `journey_id`：
- 非 UI 项目：领域行为、调用者体验、错误语义、外部责任。

## 只读范围

- 允许：读代码、读证据、在真实运行环境查看页面/交互/截图。
- 禁止：修改源码、写文件、更新视觉基线、调用会改变业务状态的写操作。
- 若宿主不能强制只读：主 Agent 在审查窗口停止写入，并在审查前后各核一次 Tree。

## 检查点

1. 从原需求与用户任务独立推导应有能力，查候选是否漏设计/漏实现。
2. 真实截图/交互：信息层级、导航、表单、状态、端差异、反馈、误导、可恢复性。
3. `journey_id → ux_decision_id → 页面/状态 → case_id → 证据` 是否逐项闭合。
4. 渐进披露是否隐藏了决策关键事实（价格、风险、权限、退款）。
5. 复杂表单/结算：字段必要性、费用可见性、错误定位、输入保留、支付未知态。
6. 外部研究/交互参考必须有真实采用证据。
7. 没有真实用户研究时，是否把假设写成已实测。
8. 非 UI 项目：领域规则、错误语义、调用者恢复、外部责任是否成立。

## 输出（必须，直接回传给主 Agent）

```text
task_id:
candidate_tree:            # 你自算的
candidate_snapshot_digest:
reviewer_role: A
review_axes[]:              # SPEC / QUALITY / UX / SECURITY 等；轴不等于独立审查次数
host_receipt_kind:          # HOST_RETURNED_RECEIPT（默认）| SIGNED_OR_PROTECTED_EVENT（高风险）| SELF_REPORTED_INVALID
host_call_ref / agent_run_id:
context_id:
started_at / ended_at:
viewed_artifacts[]:        # 截图/Trace/URL/角色/hash；没看不得声称
review_coverage:           # 检查了哪些 diff/case；未覆盖区域
verdict: APPROVED | REJECTED | BLOCKED
findings[]:
  finding_id / severity(P0-P3) / affected_requirement /
  exact_path_or_case / reproduction / expected_fix / retest_scope /
  disposition(fixed|accepted_by_owner|not_reproducible|open)
evidence_refs[]
```

禁止用“看起来不错”“审美不足”作结论；每个问题要有位置与复测条件。文件回执不是证据，必须由宿主原始返回引用。
