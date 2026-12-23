# PRD 转印 / 派生合同（PRD Derivation）

> `PRD_INDEX` 是抽取：章节、块、句子、原文定位。  
> `PRD_DERIVATION` 是转印：把人和业务写的 PRD 解释成**可施工、可验收的行为义务**，并保留来源与判断。

## 1. 为什么不能只做逐句索引

一份正常 PRD 不会按施工粒度书写：

- 一句话可能同时包含状态迁移、通知、幂等和重试；
- 一句话可能是规则，但没有“必须”两个字；
- 权限、角色、数据生命周期、非功能指标混在叙述里；
- 一个段落定义术语，另一个段落给例子，规则本身是隐含的；
- 两个条款可能冲突，或者需要业务决策才能落地。

逐句索引会产生“结构完整但语义错误”的计划：每条句子都有 Task，但真正的行为没有 owner、没有负例、没有读回、没有状态断言。因此需要一层**转印合同**，不是又一份说明文档。

## 2. 转印合同是什么

`construction/PRD_DERIVATION.json`（默认路径，可用 `derivation_path` 改名），生成的人类视图是 `CURRENT_SPEC/PRD_DERIVATION.md`。它包含：

- `obligations[]`：一条 `DER-*` 是一个可施工、可验收的行为义务；
- `source_statement_ids` / `source_locators`：引用的 PRD 句子与 `path#Lx-Ly`；
- `class`：MUST/SHOULD/COULD/DECISION（由转印判断，不要求原文出现“必须”）；
- `type`：BEHAVIOR/RULE/STATE/PERMISSION/DATA/NFR/UX/INTEGRATION；
- `actor/object/trigger/outcome` 与 `given/when/then`；
- `negative_cases` 或 `negative_na_reason`；
- `readback` / `oracle`：执行后从哪里、读什么、判定什么；
- `model_refs`：`object:order`、`transaction:store_order` 等 MODEL 引用；
- `task_ids` / `acceptance_ids`：实现与验收绑定；一条义务可以绑定多个 Task，被绑定的 Task 会获得该句子的 `source_requirements`，覆盖台账记录 `derivation_task_ids`；
- `rationale` / `confidence`：为什么这样解释、把握多大；
- `exclusions[]`、`questions[]`、`conflicts[]`、`glossary[]`：不装作都懂了。

**多对多**是正常的：一条 PRD 句子可以派生出多条义务；一条义务可以引用多条句子。派生不是复制原文；它要写出原文没有直说的 actor、状态、负例和读回，但必须能指回原文。

## 3. 工作流

1. 抽取：`build_prd_index.py --write` 生成 `EXECUTION/PRD_INDEX.json`，并完成 review。
2. 起草：`python3 -I scripts/derivation.py --root . --draft --write` 生成 `DRAFT`，并把未分类句子、缺失读回等列为问题。
3. 转印：planner 按业务语义补全/拆分/合并义务，写 `rationale`，处理问题与冲突。
4. 独立复核：reviewer 检查“这条义务是否真的来自 PRD、是否可验收、Task/gate 是否合理”，填写 `review.verdict/reviewer`，把 `status` 改为 `REVIEWED`。
5. 编译：`build_plan.py` 校验转印合同；未覆盖的 MUST/SHOULD、未处理的问题、缺少读回/负例、错误 Task/gate 绑定都会阻止编译。
6. 组包：`build_onepack.py` 把合同复制到 `EXECUTION/PRD_DERIVATION.json`，生成 `CURRENT_SPEC/PRD_DERIVATION.md`，并加入 `DOCUMENT_GRAPH.json` 的 `statement → derivation → task/gate` 边。
7. 验证：`onepack verify` 检查合同、PRD、计划、验收之间的一致性；`DOC_*` 检查文档图。

`derivation_required: true`（commerce 默认）时缺少 reviewed 合同是 P1。generic 包可以显式声明 `derivation_required: false`，但不应把“没有转印”说成语义完整。

## 4. 机器能检查什么

- 每个 MUST/SHOULD/COULD/DECISION 句子有义务或显式排除；UNCLASSIFIED 句子必须被转印或排除；
- `prd_index_sha256` 必须存在并与当前 `EXECUTION/PRD_INDEX.json` 一致，空值也会被拒绝；
- 编译计划记录 `compiler.derivation_sha256` 与 `plan.prd_derivation.sha256`；`onepack verify` 在生成包里重算并拒绝 `PRD_DERIVATION_BOUND_DRIFT`/`PRD_DERIVATION_UNBOUND`。build 之后替换 derivation 再重写 `gspec.py` 不能通过验收。
- 义务引用的句子、locator、行号、Task、acceptance 都存在；
- 每条义务有 actor/object/trigger/outcome、读回、oracle、负例或负例理由、rationale、confidence；
- `model_refs` 能在 MODEL 中解析；
- 阻塞问题已解决、冲突已解决、review 已通过；
- 计划覆盖使用转印后的 class，并带 `derivation_ids`；
- 文档图能从句子走到义务、Task、gate 和证据。

## 5. 机器不能替代什么

- 不能判断“这条解释是否真的符合业务意图”——这是 planner 与独立 reviewer 的判断；
- 不能把自然语言里的隐含规则自动变成事实；
- 不能把“没有写”当成“没有要求”：缺失必须进入问题/排除，而不是静默通过；
- 不能用一个 DER 覆盖多个互相矛盾的业务目标；冲突要显式记录并解决。

## 6. 一个最小例子

PRD：

> 支付成功后订单变为已支付并通知顾客；支付失败可以重试，重试不能重复扣款。

逐句索引会得到一段文本。转印至少应拆成：

- `DER-001` STATE：支付成功 → 订单 `PAID`，readback `order.status`，负例：未支付不能读成 PAID；
- `DER-002` INTEGRATION：支付成功 → 通知事件一次，负例：重复通知/缺失通知；
- `DER-003` BEHAVIOR：支付失败可重试，负例：不可重试的错误被重试；
- `DER-004` RULE：重试幂等，readback `payment.capture_count == 1`，负例：重复扣款。

每一条都引用同一句/相邻句的 locator，绑定到不同 Task/gate；这就是“转印”，不是“影印”。

## v6
- Derivation is drafted into `construction/DRAFTS/prd-derivation.json` and reviewed at `EXECUTION/SEMANTIC_REVIEWS/prd-derivation.json`.
- `build_drafts.py promote` writes `construction/PRD_DERIVATION.json` only after an independent PASS and matching digest.
- The derivation digest is bound to the canonical PRD source index; source changes produce `PRD_DERIVATION_STALE`.
- G-SPEC requires a reviewed derivation when the plan requires derivation.
