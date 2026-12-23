# 模式路由（Mode Router）

> 目的：让 Agent 在入口**按事实选模式**，而不是按感觉选；模式一旦锁定，不能在任务中途
> 静默切换。三种名字拆成两个正交维度加一个 profile，避免“三选一”把 Agent 点乱。

## 1. 两个维度 + 一个档

| 维度 | 取值 | 管什么 |
|---|---|---|
| `rigor_mode` | `START_GATED` / `SINGLE_MAINLINE` | 阶段门与交付节奏 |
| `package_mode` | `IN_PACKAGE` / `MOTHER_PACKAGE` | 产品工程在包内还是包外 |
| `profile` | `DEMO` / `DELIVERY` / `REGULATED` | 证据深度与可宣称的交付级别 |

`MOTHER_PACKAGE` 不是“更快/更松”的模式，只是拓扑；它可以和任一 `rigor_mode` 组合。
`SINGLE_MAINLINE` 是“单活动任务、少阶段仪式”的执行节奏，不是“降低验收”。

## 2. 入口必须做的 Step 0

`SKILL.md` 的入口固定为：

```text
Step 0 — Mode route（不可跳过）
读用户意图与项目事实 → mode_route.py route → EXECUTION/MODE.json
如果 AMBIGUOUS：问用户一个具体问题，或默认 START_GATED 并记录 OPEN
没有 MODE.json，build_plan/build_onepack 拒绝继续
```

```bash
python3 -I checks/mode_route.py route --request mode-facts.json --write --root .
python3 -I checks/mode_route.py check --root .
```

事实文件建议：

```json
{
  "user_intent": "demo|internal|delivery|regulated",
  "builder_count": 1,
  "team_count": 1,
  "task_count": 24,
  "multi_instance": false,
  "regulated": false,
  "external_audit": false,
  "ci_available": false,
  "delivery_claim": false,
  "design_fidelity_required": false,
  "requested_rigor_mode": null,
  "requested_package_mode": null,
  "requested_profile": null,
  "user_confirmation": {"required": false, "confirmed": false, "ref": null}
}
```

## 3. 确定性决策表

| 条件 | 结果 |
|---|---|
| 用户明确说“演示/原型”，且接受不交付 | `SINGLE_MAINLINE + IN_PACKAGE + DEMO` |
| 单 Agent/单团队、任务少、无外部审计、无多实例、无交付声明 | `SINGLE_MAINLINE + IN_PACKAGE + DEMO` |
| 单 Agent、但有交付声明且无 CI | **拒绝** `SINGLE_MAINLINE`；改 `START_GATED` 或先补 `CI_REVIEW_RECEIPT` |
| 多团队、多实例、受监管、关键资金 | `START_GATED + DELIVERY/REGULATED` |
| 一套规格多个产品实例 | `MOTHER_PACKAGE`（叠加到任一 rigor） |
| 事实缺失/不确定 | **默认最严**：`START_GATED + IN_PACKAGE + DELIVERY`，记录 `OPEN` |
| 用户明确要快模式但条件不满足 | `REJECTED`，给出原因和允许的替代 |

默认原则：**strict by default，speed by explicit exception**。任何“不确定”都落到
`START_GATED`，不允许 Agent 猜快模式。

## 4. `EXECUTION/MODE.json`

```json
{
  "schema_version": "1.0",
  "rigor_mode": "START_GATED",
  "package_mode": "MOTHER_PACKAGE",
  "profile": "DELIVERY",
  "decision_basis": {
    "user_intent": "delivery",
    "builder_count": 3,
    "team_count": 2,
    "task_count": 154,
    "multi_instance": true,
    "regulated": false,
    "ci_available": true,
    "delivery_claim": true,
    "defaulted": false
  },
  "evidence": ["USER:...", "SCOPE:...", "TEAM:..."],
  "user_confirmation": {"required": true, "confirmed": true, "ref": "..."},
  "allowed_transitions": ["SINGLE_MAINLINE->START_GATED"],
  "locked_at": "2026-12-12T...",
  "review": {"decision": "APPROVE", "review_mode": "INDEPENDENT_AGENT",
             "reviewer": "...", "finding": "..."}
}
```

- `defaulted=true` 只允许 `START_GATED + DELIVERY`；不允许默认成快模式。
- `SINGLE_MAINLINE` 任务数超过阈值或带交付声明时，必须有 `user_confirmation`。
- `REGULATED` 必须有独立 review 或 `ci_review.receipt`。
- `DEMO` 不得有 `RELEASE.json=RELEASED` 或 `PACKAGE_STATUS` 的 delivered/released 声明。
- `MOTHER_PACKAGE` 不得包含 `apps/`、`packages/`、`src/` 的产品代码（README 除外）。

## 5. 防“点乱”的五条硬规则

1. **入口唯一**：只从 `SKILL.md` 的 Step 0 进入；没有第二个“选模式”的入口。
2. **默认最严**：没明确理由就是 `START_GATED + DELIVERY`。
3. **包级锁**：`MODE.json` 在第一个 `build_plan`/`begin` 前锁定；不是任务级选项。
4. **只能升级**：`SINGLE_MAINLINE → START_GATED` 可随时升级并重新基线；反向必须走
   `MODE_TRANSITION`，有独立 review、影响分析和重新取证。
5. **门禁一致**：`onepack verify/start/dispatch` 和 `status/next` 都读 `MODE.json`；
   缺文件、模式与包结构不符、未授权切换，直接拒绝。`status/next` 每次打印模式和
   允许的下一步。

## 6. 模式切换

`MODE_TRANSITION.json`（或 `CHANGE_CONTROL.control_plane_extensions` 中的
`MODE_TRANSITION` 行）必须记录：

- `from` / `to`；
- `base_commit`；
- `reason`；
- `affected_tasks`；
- `rebaseline_required`（降级必须 true）；
- `review`（独立 review）；
- `evidence_refs`；
- `status=APPLIED`。

禁止：中途把 `START_GATED` 降成 `SINGLE_MAINLINE` 以绕过阶段门；把 `DELIVERY` 降成
`DEMO` 以绕过交付证据；切换后继续使用旧模式的 PASS 结论。

## 7. 与 TradeOS 1.5.7 的关系

TradeOS 的“单入口 + 单活动任务”对应 `SINGLE_MAINLINE`；它的“纯净母包 + 外部工程”
对应 `MOTHER_PACKAGE`。它的 `SELF_REVIEW + CI 后置` 只能用于 `SINGLE_MAINLINE + DEMO`
或已有 `CI_REVIEW_RECEIPT` 的内部交付；不能用于 `DELIVERY/REGULATED` 的本地验收。
