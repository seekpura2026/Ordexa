# 追溯交叉映射（Trace Crosswalk）

> 用途：导入外部施工包（如 TradeOS 1.5.7）、多源 PRD/技术设计，或把既有项目
> 映射进本 skill 时，防止“源里有、目标里丢”或“目标里有、源里找不到”。
> 它是映射账本，不是第二套计划。

## 1. 什么时候必须用

- 导入外部 `tasks.json`/`cases.json`/`branches`/`specs`，而不是从本 skill 的
  `SOURCE_INDEX → DRAFT → build_plan` 重新编译；
- `SOURCE_REGISTRY.mode=MULTI_SOURCE`，且多个源对同一需求/验收有不同命名；
- 既有项目接管，需要把旧 Task/验收/测试映射到新计划；
- 设计稿/原型/旧页面要映射到新的 `MODEL`/`DESIGN_CONFORMANCE`。

没有外部导入时可以不建；一旦建了 `EXECUTION/TRACE_CROSSWALK.json`，校验器就按
本文件执行。

## 2. 账本形状

```json
{
  "schema_version": "1.0",
  "_template": false,
  "source_system": "TRADEOS_1.5.7",
  "source_digest": "sha256:...",
  "rows": [
    {
      "source_layer": "REQUIREMENT|ACCEPTANCE|CASE|BRANCH|TASK|PAGE|ACTION|FORM|TABLE|DESIGN|EVIDENCE|TOOLING",
      "source_ids": ["FIN-01"],
      "target_layer": "PRD_INDEX|MODEL|PLAN_MAPPING|ACCEPTANCE|TASKS|DESIGN_CONFORMANCE|EVIDENCE_INDEX|TEST_MATRIX|CHANGE_CONTROL",
      "target_ids": ["S-001"],
      "status": "MAPPED|PARTIAL|NEW|UNMAPPED|NOT_APPLICABLE",
      "reason": "<required for PARTIAL/UNMAPPED/NEW>",
      "owner": "<required for PARTIAL/UNMAPPED>",
      "source_of_truth": "<required for NEW>",
      "evidence_refs": ["<required for MAPPED/PARTIAL>"]
    }
  ],
  "summary": {"MAPPED": 1, "PARTIAL": 0, "NEW": 0, "UNMAPPED": 0, "NOT_APPLICABLE": 0}
}
```

校验：`python3 -I checks/trace_crosswalk.py validate --root .`。

## 3. 双向规则

1. **每个源 ID 至少出现一次**：需求、验收、CASE、分支、任务、页面、动作、表单、表、
   设计项、证据、工具，不能因为“目标里没有”就静默丢掉。
2. **每个目标 MUST/验收至少有一个源或显式 `NEW`**：不能凭空新增目标而不说明来源。
3. **`PARTIAL` 必须写清缺什么、谁负责、何时补**；`UNMAPPED` 必须有 owner 和理由；
   `NEW` 必须有 `source_of_truth`。
4. **`MAPPED/PARTIAL` 必须有 evidence_refs**；不能只写“已映射”。
5. **已知目标账本存在时，target ID 必须真实存在**：`PRD_INDEX` 的 statement、
   `ACCEPTANCE` 的 gate、`TASKS` 的 task；找不到就报错。
6. **summary 必须与 rows 一致**；手工改 summary 不算。
7. **不是所有层都必须一一对应**：允许一个源需求映射到多个目标 CASE，或一个目标
   CASE 由多个源分支组成；但每行必须有明确状态和证据。

## 4. TradeOS 1.5.7 → 本 skill 的推荐映射

| TradeOS 层 | 推荐目标 | 说明 |
|---|---|---|
| `specs/product` 需求/验收 | `PRD_INDEX` / `ACCEPTANCE` | 必须保留 requirement/acceptance ID；不要把 CASE 当需求 |
| `技术契约`（pages/actions/objects/forms/tables） | `MODEL` / `PLAN_MAPPING` | 字段级映射；表单/表要有 owner |
| `测试规格索引` 的 behavior/operation/page/form-field/boundary | `TEST_MATRIX` / `ACCEPTANCE` | form-field/boundary 应显式建 CASE，不要合并进页面 CASE |
| `cases.json` | `ACCEPTANCE` gates | 每个 CASE 必须反查 requirement/acceptance |
| `behavior_branches.json` | `ACCEPTANCE` 的 case branches | 分支是断言粒度；不要强行为每个项目生成 1612 分支 |
| `tasks.json` / `work/cards` | `TASKS` / task contexts | 扁平 DAG 可映射到 `SINGLE_MAINLINE`；多团队仍用 START |
| `execution_contract.json` | `EXECUTION_CONTRACT.json` | 只读投影；重新计算，不直接信任外部 digest |
| 事实 JSON / 原生报告 | `EXECUTION/FACTS` / `EVIDENCE_INDEX` | `SELF_REVIEW` 只能作为本地自审，独立评审另计 |
| UI 原型 / 逐页清册 | `UX_CONTRACT` / `DESIGN_CONFORMANCE` | 原型是设计证据；逐页还要落分区竣工状态 |
| `reopen --also` | `CHANGE_CONTROL.repair_scopes` | 必须保留旧测试历史，不能借 reopen 改写旧断言 |

## 5. 交叉分析时最容易丢的东西

- **PRD 语义分类**：TradeOS 的 CASE 是派生结果；直接拿 CASE 当我们的
  `ACCEPTANCE` 会绕过 `MUST/SHOULD/OPEN/ASSUMPTION` 与源准入。
- **源 provenance**：一个 CASE 可能来自 PRD、技术设计、UI 规格多个源；不能只留
  一个“source_system”。
- **共享测试 ownership**：TradeOS 的 CASE 是单 owner；我们的 shared test 有
  canonical owner + consumers。映射时要保留 `TEST_OWNERSHIP`，不能强行拆成单 owner。
- **设计分区**：TradeOS 页面级 UI 测试不等于 `DESIGN_CONFORMANCE`；原型/页面索引
  要映射到分区，否则“页面测过”会掩盖“分区没实现”。
- **独立评审**：TradeOS 的 `SELF_REVIEW` 不能映射成我们的 `INDEPENDENT_AGENT`；
  要么保留 `SELF_REVIEW` 并另加 CI 回执，要么重做独立评审。

## 6. 边界

- 映射通过只证明“ID 和结构对上了”，不证明语义正确；真实测试、运行、评审仍必须做。
- 外部包的 `MANIFEST`/digest 只用于识别版本，不作为本 skill 的信任根。
- 历史包只读；导入应生成新的 `TRACE_CROSSWALK` 和新证据，不修改旧包。
