# PRD → 一体施工包 Runbook

> 目标：从 PRD + 技术设计 + API/ADR 等真实文档，走到 `onepack verify` PASS/WARN、
> 可 `start START_00` 的一体施工包。本文只给顺序、输入和停止条件；语义判断仍由
> Agent 负责，独立 Review 不能由 Builder 自批。

## 0. 输入与边界

- 必需：PRD（业务权威，含 MUST/SHOULD/COULD/NON_GOAL/OPEN）。
- 可选但常见：TECH_DESIGN、API、ADR、UX/设计说明、旧系统说明。
- 不接受：只有标题/摘要的 PRD；未确认的假设写成事实；用 fixture 代替真实业务输入。
- 产出：`EXECUTION/SOURCE_INDEX/*.json`、`SOURCE_REGISTRY`、`INTAKE_ROUNDS`、
  五份 DRAFT、`MODEL/*`、`construction/PLAN_MAPPING.json`、`ONEPACK_PLAN.json`、
  `construction/effective-plan.json`、`EXECUTION/*` 账本、`TEAM_AUDIT_GATE.json`、
  `START_HERE.md` 与 START/Task 上下文。

## 1. 初始化

```bash
cp -r <skill>/templates/package <package-root>
cd <package-root>
mkdir -p docs/prd docs/tech docs/api
cp /path/PRD.md docs/prd/PRD.md
cp /path/TECH_DESIGN.md docs/tech/TECH_DESIGN.md
cp /path/API.md docs/api/API.md
```

不要先手写 `ONEPACK_PLAN.json`：非 legacy 计划必须由 `build_plan.py` 编译并带
`compiler` 源摘要，否则 `build_onepack` 报 `PLAN_COMPILER_MISSING`。

## 2. 源准入（每个源一次）

### 2.1 生成 canonical digest 与 review 模板

```bash
python3 -I checks/build_source_index.py --root . --source-id prd \
  --path docs/prd/PRD.md --kind PRD --print-digest
python3 -I checks/build_source_index.py --root . --source-id prd \
  --path docs/prd/PRD.md --kind PRD --print-review-template > /tmp/prd-review.json
```

`--print-review-template` 输出四字段：

```json
{"reviewer":"<independent reviewer>","review_mode":"INDEPENDENT_AGENT",
 "verdict":"PASS","content_digest":"sha256:..."}
```

把 `reviewer` 换成真实独立 Reviewer/上下文；`content_digest` 必须等于源内容的
canonical digest。`--review` 参数是**该 JSON 文件路径**，不是 reviewer 名字；
`--review-ref` 是审计引用（可写 review id/路径）。源 review 文件放在
`EXECUTION/SOURCE_REVIEWS/` 或任意包内路径；不要与
`EXECUTION/INTAKE_REVIEWS/R1-<source>.json` 共用，后者是 intake 回执。

### 2.2 冻结源索引

```bash
python3 -I checks/build_source_index.py --root . --source-id prd \
  --path docs/prd/PRD.md --kind PRD \
  --review-ref REVIEW-PRD-1 --review /tmp/prd-review.json --write
```

对 TECH_DESIGN/API/ADR 重复，`--source-id tech_design --kind TECH_DESIGN`、
`--source-id api --kind API` 等。

**表格/代码块/注释/分隔线**由 parser 标为 `EXCLUDED`，不带 `class`/
`obligation_count`；不要手工补成 `UNCLASSIFIED` 或 `1`，否则 `build_plan`
会报 `PRD_BLOCK_EXCLUDED_LIVE`/`PRD_BLOCK_SOURCE_MISMATCH`。

### 2.3 处理描述性技术文档

`TECH_DESIGN`/`API` 常用描述句，parser 可能全部标 `UNCLASSIFIED`。这是正常的
“需要 planner 判断”，不是自动错误。生成模板：

```bash
python3 -I checks/build_source_index.py --root . --source-id tech_design \
  --path docs/tech/TECH_DESIGN.md --kind TECH_DESIGN --print-assignments > /tmp/assign-td.json
```

逐条填 `class`（`MUST`/`SHOULD`/`COULD`/`REFERENCE`/...）以及需要时的
`task_id`/`case_ids`；`REFERENCE` 用于背景/技术选型说明，不进入义务台账。
重新 `--write --assignments /tmp/assign-td.json` 冻结，再新建 intake round
重新准入。`--check` 必须带同一个 `--assignments`，否则会误报 `STALE`。

### 2.4 Registry 与 intake round

```bash
python3 -I checks/source_registry_v6.py --root . --write
python3 -I checks/intake_rounds.py review --root . --round R1 --source prd \
  --reviewer <independent> --review-mode INDEPENDENT_AGENT --verdict PASS --write
# 对每个 PRESENT 源各写一条 review，然后：
python3 -I checks/intake_rounds.py create --root . --round R1 --write
```

- `mode` 由 PRESENT 源集合推导：`{PRD}`=PRD_ONLY、`{PRD,TECH_DESIGN}`=DUAL、
  含 PRD 的其他组合=MULTI_SOURCE。
- **加源/删源 = 新 source set**：`source_registry_v6 --write` 会按新集合重算
  dimensions；必须新建 intake round，不要复用旧 round。
- PRD+TECH_DESIGN 同时 PRESENT 时必须有 `construction/SOURCE_BINDINGS.json`，
  与 DUAL/MULTI_SOURCE 无关。用
  `python3 -I checks/build_source_bindings.py --root . --print-template > /tmp/bindings.json`
  生成逐 MUST 骨架，填 TD 条款/理由/reviewer 后放入
  `construction/SOURCE_BINDINGS.json`，再运行 `build_source_bindings.py --root . --mode <mode> --write`。

## 3. 语义 DRAFT 与独立 Review

```bash
python3 -I checks/build_drafts.py init --root .
```

生成五份 DRAFT（`construction/DRAFTS/`）：

| draft | 必须填的核心内容 |
|---|---|
| `prd-derivation` | 每条义务的 actor/object/oracle、source statement、acceptance ids |
| `model` | `MODEL/objects|transactions|roles|journeys|pages|providers|ledger` 与 `APPLICABILITY` |
| `plan-mapping` | `starts`、`tasks`、`acceptance`、`coverage`、`discovery`、`delta` |
| `semantic-owners` | 每个 statement 的 owner Task、理由、PRD locator |
| `plan-decisions` | 切 Task/START、ledger owner、Provider、发布链、UX 决策与替代方案 |

每个 draft 的 `.missing.json` 列出缺口。填完后由独立 Reviewer 审：

```bash
python3 -I checks/build_drafts.py review --root . --draft plan-mapping \
  --reviewer <independent> --reviewer-context <fresh-context> \
  --review-mode INDEPENDENT_AGENT --verdict PASS --write
python3 -I checks/build_drafts.py promote --root . --draft plan-mapping
```

`promote` 要求 review digest 与 draft 内容一致、无占位符/TBD/AUTO-DRAFT、无
missing；自审会被拒绝。五份都 promote 后才能编译计划。

`semantic-owners.plan_digest` 是可选的后置绑定：计划尚未生成时留空；
`onepack` 只在非空时校验它与 effective plan 一致。不要把空值当成失败，也不要
在计划变更后保留旧 digest。

## 4. 编译计划与领域包

```bash
python3 -I checks/model_index.py --root . --write
python3 -I checks/model_check.py --root . --write
python3 -I checks/build_plan.py --root . --write
python3 -I checks/build_domains.py --root . --write
python3 -I checks/build_onepack.py --root . --write
python3 -I checks/build_onepack.py --root . --check
```

常见失败与处理：

- `MODEL_INDEX_NOT_ALIGNED` / `MODEL_GATE_FAILED`：先跑 `model_index --write`，
  再修 MODEL/APPLICABILITY 的 review digest 与引用。
- `PLAN_MAPPING_MISSING` / `PLAN_DRAFT_REJECTED`：五份 draft 未全部 promote。
- `PLAN_TASKS_EMPTY` / `CASE_FIELD_MISSING`：`plan-mapping` 缺 tasks/acceptance
  必填字段（layer/command/oracle/required_artifacts）。
- `TASK_SLICE_OUTCOME_TITLE_ONLY`：Task 的 `observable_outcome` 不能只复制标题；
  写可观察后置与 readback。
- `PRD_BLOCK_*`：回到 §2，按 parser 重新冻结源索引；不要裁剪台账。

## 5. 包门禁与团队审计

```bash
python3 -I checks/onepack.py verify --root .
python3 -I checks/onepack.py status --root .
python3 -I checks/finalize_package.py --phase build --root .
# 按 EXECUTION/AUDIT_PLAN.json 为每个角色启动 fresh 子 Agent，写 AUDIT_RECEIPTS
python3 -I checks/team_audit.py verify --root . --write
python3 -I checks/onepack.py verify --root .
python3 -I checks/onepack.py start START_00 --root .
```

`onepack verify` 必须 PASS 或 WARN 且无 P0/P1；`team_audit` 必须 PASS/
PASS_WITH_LIMITATIONS。角色、receipt schema、fresh subagent 启动方式和
disposition 规则见 `references/team-audit.md`。`start` 只生成当前 START 上下文；
完成后 STOP，不自动进入下一个 START。

### 5.1 执行期变更控制（施工开始后）

施工中出现以下情况时，不要临时改控制面或直接覆盖证据；先写
`EXECUTION/CHANGE_CONTROL.json` 并跑 `python3 -I checks/change_control.py validate --root .`：

- 规格/设计变化要求修改既有 canonical 测试 → `test_revisions`；
- 新增/升级 Playwright、axe、miniprogram-automator 等 → `tooling_register`；
- 页面分区/组合页/设计 Token 变化 → `design_revisions`；
- 实际页面与设计稿不一致 → `design_conformance`（区分真缺口与映射）；
- 需要新增命令/检查/账本/apply path → `control_plane_extensions`。

账本通过只是结构检查，不等于测试、运行或业务验收通过。历史证据只读；变更后旧证据
标 `STALE`，按 START/Task 流程重跑。详见 `references/change-control.md`。

## 6. 验收清单

- [ ] 每个源有 review + canonical digest；每个 PRESENT 源在 ADMITTED round 中。
- [ ] `SOURCE_REGISTRY.mode` 与源集合一致；无未关闭冲突。
- [ ] 五份 draft 全部 promote；无 missing/占位符。
- [ ] 每个 MUST 有 owner Task + case；每个 Task 有可观察结果、write/test scope。
- [ ] `build_plan`/`build_domains`/`build_onepack --check` 无 P0/P1。
- [ ] `onepack verify` PASS/WARN；`team_audit` PASS/PASS_WITH_LIMITATIONS。
- [ ] 复制包到新目录后 `scripts/onepack.py verify/start` 仍可用。
- [ ] 未运行的测试/浏览器/部署/Provider 保持 `NOT_RUN`/`BLOCKED`，不写成完成。

## 7. 不做什么

- 不自动理解任意 PRD；语义由 Agent 提取，独立 Review 挑战。
- 不自动补业务事实、金额、权限、Provider 凭据或发布授权。
- 不用静态检查冒充产品验收；不把 fixture 当真实业务输入。
