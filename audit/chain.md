# CBCC 3.15.88 审计：项目主链、范围与身份（chain）

- 审计日期：2026-12-14；对象：`baseline-src/runtime`（plugin.json 3.15.88，153 文件）。只读审计，未修改任何源。
- 运行副本：`~/.local/.sys/.v2/ws/cbcc/.work/chain/plugin`（由 `repo` 复制、去 `.git`）。审计结束时 `diff -rq .work/chain/plugin baseline-src/runtime` 无差异，`repo` 的 `git status` 为空。
- 依据：PRD F01、§1.3；03 规格 §1.1、§2.1、§2.1A、§2.2、§2.3、附录A；`PROJECT_CHAIN_SCHEMA.md`、`FULL_SCOPE_AND_CHANNELS.md`、`PROJECT_AUTHORING_START.md`；README 中关于 `file-production.mjs` 的声明。
- 路径记号：**R = `skills/cross-border-commerce-creative`**（相对插件根）。下文 `file:line` 均为插件根下相对路径。

## 0. 复现环境与夹具

```bash
export PATH=~/.local/.sys/.v2/ws/cbcc/.work/node/bin:$PATH TMPDIR=~/.local/.sys/.v2/ws/cbcc/.work/tmp PYTHONDONTWRITEBYTECODE=1
X=~/.local/.sys/.v2/ws/cbcc/.work/chain/repro
$X/repro_all.sh            # 全部用例（约 3 分钟）；或 $X/repro_all.sh CH01 CH03 …（单个用例）
# 输入：$X/in/*.json   夹具：$X/fx/<CASE>   日志/回执：$X/log/   正式包：$X/out/<CASE>.zip   全量输出：$X/output.txt
```

- 脚本只用插件自带入口：`build-workspace.mjs --init / --register / --author-next / --author-brief`、`--full --archive OUT.zip --close`（下称“正式关闭”）、`verify_delivery_chain.py`、`migrate_project.py`。
- **BASE 夹具**（全部经 `--init` + `--register`，主要用 `author_submission`）：`scopes.json` = `S-MY-MARKET`（market，sku S，ms-MY）+ `S-MY-T`（target `T-MY-A`，ms-MY、en-MY）；`B-MARKET`（市场研究，business，市场级任务）；`W-01`（AI 静图，`scope_ids=["S-MY-T"]`、`target_locales=["ms-MY"]`，画面文字为马来语 “Saiz sebenar”）；`B-OVERVIEW`（overview + project.review）；`B-STRATEGY`（S-MY-T，ms-MY+en-MY）；平台证据 `EV-01`（T-MY-A / pdp-gallery / `scope=S-MY-T;locale=ms-MY`）。
  基线输出：`[BASE] close exit=0 ok=True technicalClosure=accepted archiveStatus=published chain_status=accepted findings=[]`
- **Listing 夹具** = BASE + `LISTING/L-S-MY-ms.md`（头部 listing_id/scope/locale/target_id、GQ 表、Alt）+ `LISTING/LISTING_WORK_VISUAL_CONTRACTS.csv` + `LISTING_SELECTED/LISTING_SELECTION.csv`（§7 全部 41 列，`SEL-01`）+ `B-LISTING` 业务记录；同样正式关闭为 `published`。
- 每个反例都是在能正式关闭的夹具上只改一处，因此结论里的 accepted 或 failed 只由这一处改动造成。

## 1. 发现汇总

| ID | 严重度 | 状态 | 一句话 |
|---|---|---|---|
| CH-01 | P1 | CONFIRMED | 唯一交付 gate 不复核任务级边（locale、target、方向范围、placement_ref、平台证据）；5 种错边都能正式发布 |
| CH-02 | P1 | CONFIRMED | 市场级（无平台）独立创作、`platform_evidence_required=false` 的作品在任务层仍被强制要 platform_evidence_id；只有伪造无 target 的证据才能通过 |
| CH-03 | P1 | CONFIRMED | 范围分账内容不被核对：L 款范围记为由 S 款的任务/作品交付，照样发布，HTML 范围矩阵如实展示错误 |
| CH-04 | P2 | CONFIRMED | Listing/合同/精选的身份字段只查非空：缺 selection_id 列时生成器合成 `placement-<hash>`；question_ref 为空、头部或精选的 target/locale 与 scopes 不符，都能发布 |
| CH-05 | P2 | CONFIRMED | 精选唯一键不按 surface 等价组归一：`gallery`/`pdp-gallery` 重复占位能发布，统计“精选位置”=2 |
| CH-06 | P2 | CONFIRMED | 生成器仍从第一件作品的 presentation 回填方向身份，与 PROJECT_CHAIN_SCHEMA/README 相反；合法账本因此被 gate 判失败 |
| CH-07 | P2 | CONFIRMED | 同一提案下两件作品按文档用 `curation` 角色共用提案章节，正式关闭因 `duplicate_full_source_block` 失败 |
| CH-08 | P2 | CONFIRMED | `scopes_check` 接受含 `, 、 空格` 的 scope_id/target_id/locale；初始化成功，之后无法正确登记或校验 |
| CH-09 | P2 | CONFIRMED | `migrate_project.py` 把缺失的 `production_decision` 静默补成 `adopted`，报告的 defaults 不记载 |
| CH-10 | P2 | CONFIRMED | 迁移产出的 scopes.json 不符合现行登记器（`locale` 单数、多语种丢失、缺 scope_kind），也缺 3 份主链原件；`--register`、`--init` 都被拒，报告未提示 |
| CH-11 | P2 | CONFIRMED | 详情 surface 等价组未实现（`PDP-detail` 对 `PDP-detail-image-set` 判不匹配）；该等价组本身含 `PDP-description`，与 03 §1.1 冲突 |
| CH-12 | P3 | CONFIRMED | README 称缺 `text_carrier_id/media_not_required/placement_ref` 会标 `data-missing-relations`，实际从不标 |
| CH-13 | P3 | CONFIRMED | gate 对 scopes.json 不健壮：JSON 损坏直接 traceback、无回执；`locales` 为字符串时按字符拆分 |

---

## 2. 逐条发现

### CH-01 唯一交付 gate 不复核任务级边，错边可正式发布
- **严重度**：P1（唯一交付 gate 误放行：主链“任务 → 作品/精选/证据”的逐边回读失效）
- **条款**：`R/references/PROJECT_CHAIN_SCHEMA.md:98`（“任务的 scope/target/locale 必须属于 work 的真实范围”）、`:129`（证据 `applies_to` 含该 scope/locale）、`:174`（verify_delivery_chain 是唯一交付 gate）；03 §2.3（检查同 scope/locale/target 边）、03 §8 T04（无跨范围泄漏）；PRD F01（逐 target/locale 求解，“不能…用马来语文字作为阿语版”）。
- **位置**
  - `R/scripts/verify_delivery_chain.py:392-442`：已采用任务只在 target_id、locale 非空时与 scope 比对（`:404-408`，`if locale and locales_by_scope.get(sid) and …`）。没有比对 work 的 `target_locales`，没有检查任务 scope 是否在方向 `scope_ids` 内；platform_evidence_id 只要求出现在 `work.presentation.evidence_ref`（`:437-442`），不检查该证据的 target 和 applies_to。
  - `R/scripts/verify_delivery_chain.py:650-653`：placement_ref 只查是否存在于精选表。
  - `R/scripts/verify_asset_tasks.py:431-453, 514-526`、`R/scripts/verify_open_collection.py:343-367`：同样只做非空或存在性检查。
  - 对照：这些边只在登记器的 `author_submission` 路径里检查（`R/scripts/project-author.py:410-412` scope/target/locale 与方向边，`:431` work scope/locale 边，`:462-468` placement 关系）。走 `tables` 直接批次或文档允许的手工写表时，gate 不再复核。
- **现象**：以下 5 种错边，正式关闭全部 `technicalClosure=accepted / archiveStatus=published`：
  (a) en-MY 任务由只适用 ms-MY 的 W-01 交付（马来语画面冒充英语版）；(b) 市场级业务任务的 placement_ref 指向 S-MY-T/W-01 的精选行；(c) S-MY-T 任务引用 T-AE-B / `scope=S-AE-T;locale=ar-AE` 的平台证据；(d) 已采用任务的 target_id 和 locale 都为空；(e) L 款任务挂在 scope_ids 只有 S-MY-T 的方向 D-01 下。
  另外 (a) 在 `--author-next` 里被列为当前工作 `work_scope_locale_mismatch`，作者导航与 gate 的结论自相矛盾。
- **复现**：`$X/repro_all.sh CH01 CH01e`
  - (a) BASE，然后 `--register in/ch01_a.json`（tables：TASK-02 en-MY→W-01），再 `--register in/ch01_b.json`（author_submission：D-01 的 task_ids 加入 TASK-02），最后正式关闭。对照：`--register in/b_task02.json`（同一条边走 author_submission）。
  - (b) Listing 夹具，把 TASK-MKT 的 placement_ref 设为 `SEL-01`，正式关闭。对照：`--register in/b_task_pl.json`。
  - (c) Listing 夹具，新增 `EV-AE`（T-AE-B），TASK-01 改为引用 EV-AE，W-01 的 evidence_ref 改为 `EV-01,EV-AE`，正式关闭。
  - (d) 同 (a)，但 TASK-02 的 target_id 和 locale 置空（`in/ch01_d.json`）。
  - (e) scopes3（加 L-MY-T）+ `in/ch01e_b.json`（tables：TASK-L / W-L / EV-L / 全集 / 分账）+ `in/ch01e_c.json`，正式关闭。对照：`in/ch01e_reg.json`。
- **状态**：CONFIRMED，实际输出：
```
16:| TASK-02 | S-MY-T | T-MY-A | en-MY | pdp-gallery | D-01 | scale | … | W-01 | native | …
  manifest W-01 scope_ids= ["S-MY-T"] target_locales= ["ms-MY"]
  author-next current_work: [('task:TASK-02', ['work_scope_locale_mismatch'])]
[CH01a] close exit=0 ok=True technicalClosure=accepted archiveStatus=published chain_status=accepted findings=[]
invalid task work scope/locale edge: TASK-02          ← 同一条边走 author_submission：register exit=2
14:| TASK-MKT | S-MY-MARKET |  | ms-MY | market | … | B-MARKET | business |  | SEL-01 | …
[CH01b] close exit=0 ok=True technicalClosure=accepted archiveStatus=published chain_status=accepted findings=[]
task_placement_relation_mismatch: TASK-MKT2           ← 登记器拒绝：register exit=2
15:| TASK-01 | S-MY-T | T-MY-A | ms-MY | … | GQ-01 |  | EV-AE |  |  | adopted |  |
[CH01c] close exit=0 ok=True technicalClosure=accepted archiveStatus=published chain_status=accepted findings=[]
16:| TASK-02 | S-MY-T |  |  | pdp-gallery | D-01 | …
[CH01d] close exit=0 ok=True technicalClosure=accepted archiveStatus=published chain_status=accepted findings=[]
8:| D-01 | S-MY-T | T-MY-A | creative | pdp-gallery | …
16:| TASK-L | L-MY-T | T-MY-A | ms-MY | pdp-gallery | D-01 | …
[CH01e] close exit=0 ok=True technicalClosure=accepted archiveStatus=published chain_status=accepted findings=[]
invalid task direction edge: TASK-L                   ← 登记器拒绝：register exit=2
```

### CH-02 市场级独立创作与平台无关作品被任务层强制要求平台证据
- **严重度**：P1（误阻断文档明示的用法，并逼作者伪造平台证据）
- **条款**：PRD F01（`01_完整详细PRD.md:49` “真实市场研究范围可不带平台”）；README 第 21 行（“未指定平台可以先开展市场级研究和创作”）；`R/references/FULL_SCOPE_AND_CHANNELS.md:26`（“市场范围也可用于独立创作”）、`:32`（“市场单项研究不需要人为补造平台身份”）；`R/references/PROJECT_CHAIN_SCHEMA.md:129`（“品牌艺术等平台无关作品在 presentation 写 platform_evidence_required=false”）；`R/references/PROJECT_AUTHORING_START.md:68`（“市场级范围不借用其他目标的平台证据”）；PRD §1.1（不得捏造平台规则）。
- **位置**：`R/scripts/verify_delivery_chain.py:395-399`（只豁免 “market scope + business 交付”，不读 `platform_evidence_required`）；`R/scripts/verify_open_collection.py:338-360`（同一逻辑）。对照：作品层 `R/scripts/verify_delivery_chain.py:521` 已遵守 `platform_evidence_required is False`。
- **现象**：完整夹具加一件市场级品牌艺术 W-ART（scope S-MY-MARKET，presentation 写 `platform_evidence_required:false`）后，正式关闭失败。`--author-brief` 对市场范围正确返回 `available_platform_evidence=[]`（不借用），`--author-next` 却要求补证据。同样的作品放在 target 范围也失败。唯一能通过的办法是写一行没有 target_id 的“平台证据” EV-FAKE，gate 随即接受，并发布正式包。
- **复现**：`$X/repro_all.sh CH02`（BASE + `--register in/b4_market_creative.json`；CH02b 用 `in/b4b_target_art.json`；CH02c 在 CH02a 基础上加 EV-FAKE 并把 W-ART 的 evidence_ref 改为 EV-FAKE）。
- **状态**：CONFIRMED：
```
17:| TASK-ART | S-MY-MARKET |  | ms-MY | brand-art | D-ART | … | W-ART | native |  |  | AQ-ART |  |  |  |  | adopted |  |
  author-brief available_platform_evidence = []
[CH02a] close exit=1 ok=False technicalClosure=pending archiveStatus=incomplete chain_status=failed findings=['task_evidence_missing', 'specialist:strict_task_identity_missing']
--author-next: [('task:TASK-ART', ['adopted_task_identity_or_evidence_missing', 'task_evidence_missing', 'specialist:strict_task_identity_missing'])]
[CH02b] gate exit=1 chain_status=failed findings=[('task_evidence_missing', 'TASK-ART: platform_evidence_id is required'), ('specialist:strict_task_identity_missing', …)]
[CH02c] close exit=0 ok=True technicalClosure=accepted archiveStatus=published chain_status=accepted findings=[]
  (EV-FAKE 行：| EV-FAKE |  | brand-art | RESEARCH/market.md | AGENT_REFERENCE | … | scope=S-MY-MARKET;locale=ms-MY | …)
```

### CH-03 范围分账不被核对：跨 SKU 泄漏可正式发布
- **严重度**：P1
- **条款**：`R/references/PROJECT_CHAIN_SCHEMA.md:104-109`（范围分账回答“这个 SKU × target × locale 到底交付了什么”）；README 第 11 行（gate 顺序检查“范围分账”）；03 §8 T04（正确范围分账、无跨范围泄漏）；PRD F01（“不能用 S 的画面表示 L”）。
- **位置**：`R/scripts/verify_delivery_chain.py:463-476`：只检查每个 target×locale 是否有一行、scope 是否已知、work 是否存在于 manifest、status 是否非空。不核对该行的 task_ids、native/reuse_work_ids、creative_directions、platform_evidence_ids 是否真属于该 scope/target/locale。其他 specialist 也没有补这项检查。
- **现象**：scopes 含 S-MY-T 与 L-MY-T（同一 T-MY-A）。`范围分账` 写成 L-MY-T 由 TASK-01/W-01/D-01/EV-01 交付，而这四者都只属于 S-MY-T。正式关闭结果为 published，HTML 范围矩阵也把 L 款显示为已交付 W-01。
- **复现**：`$X/repro_all.sh CH03`（`--init in/scopes3.json`，接着 `--register in/b2_base.json`，再 `--register in/ch03_b.json`，其 tables 里有这行 L-MY-T 分账，最后正式关闭）。
- **状态**：CONFIRMED：
```
23:| S-MY-T | T-MY-A | ms-MY | pdp-gallery | D-01 | TASK-01 | W-01 |  |  |  |  | EV-01 | adopted |  |
24:| L-MY-T | T-MY-A | ms-MY | pdp-gallery | D-01 | TASK-01 | W-01 |  |  |  |  | EV-01 | adopted |  |
  manifest W-01 ["S-MY-T"]
[CH03] close exit=0 ok=True technicalClosure=accepted archiveStatus=published chain_status=accepted findings=[]
  HTML scope-matrix: ['L-MY-T', 'T-MY-A', 'ms-MY', 'pdp-gallery', 'D-01', 'TASK-01', 'W-01']
```

### CH-04 Listing/合同/精选身份字段只查非空，不与 scopes 核对；缺 selection_id 时生成器合成身份
- **严重度**：P2
- **条款**：`R/references/PROJECT_CHAIN_SCHEMA.md:139`（精选必填列含 `selection_id`）、`:141`（selection 的 question_ref 必须在同 scope 的 GQ 表中存在）、`:142`（Listing 头部写 listing_id/scope/locale/target_id）；F06（适配单位是 target、站点、语言）；README 第 10 行（“生成器不再伪造身份”）。
- **位置**：`R/scripts/verify_delivery_chain.py:553-563`（头部只查非空）、`:576-578`（精选必查列只有 13 个，不含 selection_id）、`:596-600`（GQ 索引只按头部 scope）、`:619-621`（`if qref and …`，空 question_ref 直接放过）；`R/scripts/verify_listing_work_consistency.py:349-354`（头部只查非空）、`:413-418`（合同字段只查非空）；`R/references/file-production.mjs:843`（`placementId` 回退为 `'placement-'+sha256(...)`）、`:3117`（交接 `selection_id: row.selection_id||placementId(row)`）。
- **现象**（每项都在 Listing 夹具上只改一处，结果全部 published）：L0 删除 selection_id 列，`AI_UPLOAD_HANDOFF.json` 里出现合成的 `placement-10ba621240de85f86e1d7366`，且未写回 CSV；L1 精选行 question_ref 为空；L5a Listing 头部 `target_id: T-AE-B`（S-MY-T 的 target 是 T-MY-A）；L5b 头部 `locale: ar-AE`（S-MY-T 未登记该语种）；L6 精选与合同的 target_id 都写成 T-AE-B。
- **复现**：`$X/repro_all.sh CH04`
- **状态**：CONFIRMED：
```
[CH04_L0] close exit=0 ok=True technicalClosure=accepted archiveStatus=published chain_status=accepted findings=[]
  AI_UPLOAD_HANDOFF selection_id/placement_id = ['placement-10ba621240de85f86e1d7366']
[CH04_L1] close exit=0 ok=True technicalClosure=accepted archiveStatus=published chain_status=accepted findings=[]
[CH04_L5a] close exit=0 ok=True technicalClosure=accepted archiveStatus=published chain_status=accepted findings=[]
[CH04_L5b] close exit=0 ok=True technicalClosure=accepted archiveStatus=published chain_status=accepted findings=[]
[CH04_L6] close exit=0 ok=True technicalClosure=accepted archiveStatus=published chain_status=accepted findings=[]
```
（对照：头部 scope 写成不存在的 `S-NOPE` 时，会因 GQ 索引缺失间接报 `selection_question_missing` 并失败，说明只有 scope 被间接约束。）

### CH-05 精选唯一键未按 surface 等价组归一，重复占位可发布并重复计数
- **严重度**：P2
- **条款**：`R/references/PROJECT_CHAIN_SCHEMA.md:113-116`（`pdp-gallery = PDP-gallery = gallery`，“验证器按以下等价组归一化后比较”）、`:140`（精选唯一键）；03 §6.2（“精选按正式唯一键…去重”）。
- **位置**：`R/scripts/verify_delivery_chain.py:602-606, 632-634` 用原样 surface 组键，而同文件 `:497` 做证据匹配时会归一。`R/references/file-production.mjs:841` 的 `placementKey`（同图位容量/席位规则）同样用原样 surface，`:725` 的 `normalizeSurface` 只处理 `'PDP gallery'`。
- **现象**：新增 SEL-02，除 `surface=gallery` 外与 SEL-01 完全相同（同 scope/locale/slot `main`/seat/order 1/W-01）。gate 不报 `selection_duplicate_placement`，生成器的“同一图位多个 selected 需容量/席位依据”规则也被绕过。正式包统计“精选位置”=2，派生出 `gallery/` 与 `pdp-gallery/` 两套精选目录。
- **复现**：`$X/repro_all.sh CH05`
- **状态**：CONFIRMED：
```
[CH05] close exit=0 ok=True technicalClosure=accepted archiveStatus=published chain_status=accepted findings=[]
  statistics.selected = 2 counts.selections = 2
…/fx/CH05/LISTING_SELECTED/S-MY-T/ms-MY/gallery
…/fx/CH05/LISTING_SELECTED/S-MY-T/ms-MY/pdp-gallery
```

### CH-06 生成器仍从第一件作品的 presentation 回填方向身份（与合同和 README 相反），合法账本因此被判失败
- **严重度**：P2
- **条款**：`R/references/PROJECT_CHAIN_SCHEMA.md:72`（“HTML 读取方向行，不再从第一条 work 的 presentation 猜 opportunity_id、territory_id、proposal_id、text_carrier_id、media_not_required 或 placement_id”）、`:162`（方向行没有的字段保持空）、`:164`（HTML `data-*` 与 CURATION.md 原字一致）；README 第 10 行。
- **位置**：`R/references/file-production.mjs:1880-1911`。`first=related[0]`，`p` 取其 presentation，然后 `const locale=String(d.locale||p.locale||'')`（`:1887`）、`opportunityId=d.opportunity_id||p.opportunity_id`（`:1888`），territory_id、text_carrier_id（`:1895`）、media_not_required（`:1896`）、`placement_id:String(p.placement_id||'')`（`:1911`）同理。gate 侧比对在 `R/scripts/verify_delivery_semantics.py:480-525`。
- **现象**
  - (a) 视觉作品 W-01 的 presentation 写 `media_not_required:"false"`（`R/references/file-production.mjs:733` 读取的 presentation 字段之一），方向 D-01 在账本中合法地留空。生成器把 `false` 投到 D-01 条目上，gate 报 `media_not_required_flag_mismatch`，正式关闭失败。纯属误报，作者的账本没有错。
  - (b) 账本 D-01 的 opportunity_id、territory_id 为空，W-01 的 presentation 带了其他值。HTML 显示 `O-FROM-WORK`、`TER-FROM-WORK`、`X-TC`、`PLC-FROM-WORK`，这些值 CURATION.md 里都没有，`data-missing-relations` 却为空。gate 这时另有 `direction_identity_missing`，所以不构成误放行，但 README 的“保留空值并标记”不成立。
- **复现**：`$X/repro_all.sh CH06`（CH06a：`--register in/ch06_base.json`（W-01 presentation 含 `media_not_required:"false"`）+ `in/b9.json`，然后正式关闭；CH06b：清空 D-01 的两个 ID，给 W-01 加上 presentation 字段，再构建 HTML）。
- **状态**：CONFIRMED：
```
[CH06a] close exit=1 ok=False technicalClosure=pending archiveStatus=incomplete chain_status=failed findings=['specialist:media_not_required_flag_mismatch']
  (finding message: 'D-01: HTML media flag=false, ledger=(empty)')
  HTML D-01 {'data-opportunity-id': 'O-FROM-WORK', 'data-territory-id': 'TER-FROM-WORK', 'data-text-carrier-id': 'X-TC', 'data-media-not-required': 'true', 'data-placement-id': 'PLC-FROM-WORK', 'data-missing-relations': ''}
8:| D-01 | S-MY-T | T-MY-A | creative | pdp-gallery | … | adopted |  |  | P-01 |  | TA…
```
（同理，presentation 写 `locale` 会触发 `direction_locale_mismatch`：探针输出在 `~/.local/.sys/.v2/ws/cbcc/.work/chain/t/F2_pres_locale.out`，结论为 `[('specialist:direction_locale_mismatch', 'D-01: HTML locale=ms-MY, ledger=(empty)')]`。）

### CH-07 同一提案下的多件作品共用提案章节时，正式关闭被 duplicate_full_source_block 阻断
- **严重度**：P2
- **条款**：03 §2.1A（“独立作品通过同方向多个 task/work 实现……一个提案如有多件作品，用各自真实制作任务与稳定 work，并共享既有 proposal/family”）；PRD F03（“完整采用提案可用既有章节引用与策展总案共用原文，不复制正文”）；`R/references/PROJECT_AUTHORING_START.md:25`（work 可用 `curation` 角色定位到总案的实际提案章节，不复制正文）。PRD §3 另写“每件AI图形先完成独立策展提案”，两处文档对“提案章节能否由多件作品共用”说法不一。
- **位置**：`R/scripts/verify_delivery_semantics.py:303-310`（同一原稿块只允许出现一次）；`R/references/file-production.mjs:1253` 的 `sourceAppendixOnce` 只对支撑资料角色去重，作品的 `curation` 原稿每件各渲染一次。登记器接受这种共用（`register exit=0`）。
- **现象**：第 1 步按文档做法，总案 business 记录 B-CURATION 登记整份 `BUSINESS/curation.md`，W-01 登记其中的 `proposal-P-01` 章节，正式关闭为 published。第 2 步只加 W-02（同一方向 D-01、同一提案 P-01，`curation` 同样指向 `#proposal-P-01`），登记成功，正式关闭失败。
- **复现**：`$X/repro_all.sh CH07`
- **状态**：CONFIRMED：
```
[CH07] close exit=0 ok=True technicalClosure=accepted archiveStatus=published chain_status=accepted findings=[]   ← 第1步
  register exit=0                                                                                             ← 第2步
[CH07] close exit=1 ok=False technicalClosure=pending archiveStatus=incomplete chain_status=failed findings=['specialist:duplicate_full_source_block']
   full source block appears more than once: ('BUSINESS/curation.md', '', 'curation', 'proposal-P-01')
```

### CH-08 `scopes_check` 接受含列表分隔符的身份，初始化成功但之后的链路无法表示
- **严重度**：P2
- **条款**：03 §2.2（scope 的 id 唯一，scopes.json 是 scope/target/locale 的唯一身份来源）；PROJECT_CHAIN_SCHEMA §2（跨 ID 用逗号分隔）。
- **位置**：`R/scripts/project-author.py:173-177`：`valid` 只要求非空且首尾无空白，id 只额外排除 `all` 和 `|`。全链路又按 `[,，、;；\s]` 拆分 ID：`R/scripts/project-author.py:345-351` 的 `ids()`、`R/scripts/verify_delivery_chain.py:77-78`。
- **现象**：`--init` 接受 scope id `S,MY`、`L MY`（探针 `python3 ~/.local/.sys/.v2/ws/cbcc/.work/chain/t/scopes_cases.py` 还确认 target_id `T,MY`、locale `ms MY`、拼接串 `ms-MY,en-MY`、字面 `shared` 都被接受）。之后 `author_submission` 一律报 `invalid identity list`；`tables` 路径能写入，但 gate 把 `S,MY` 拆成 `S`、`MY` 两个未知 scope，`L MY` 的范围分账永远对不上。
- **复现**：`$X/repro_all.sh CH08`
- **状态**：CONFIRMED：
```
  init exit=0
invalid identity list
  register(author_submission) exit=2
  register(tables) exit=0
[CH08] gate exit=1 chain_status=failed findings=[('direction_unknown_scope', 'D-M: scope S is not in scopes.json'), ('direction_unknown_scope', 'D-M: scope MY is not in scopes.json'), ('scope_matrix_row_missing', "范围分账 missing ('S,MY', 'T-MY-A', 'ms-MY')"), ('scope_matrix_row_missing', "范围分账 missing ('L MY', 'T-MY-A', 'ms-MY')")]
```

### CH-09 迁移工具把缺失的 production_decision 静默补成 adopted
- **严重度**：P2
- **条款**：03 §2.1（工具“不能凭空推断机会、签收、证据或采用”）；03 附录A 说明（“旧记录缺值保持原状，未采用不生成”）；`R/references/19-project-continuity.md:13`（工具只恢复已有登记，由创作负责人核对是否采用）。
- **位置**：`R/scripts/migrate_project.py:133-138`（`normalize_row` 的默认值循环含 `("production_decision", "adopted")`，不写入 `defaults`；而同函数中 `record_kind`（`:129`）、`prompt_state`（`:144`）的默认会写入）。
- **现象**：3.0.64 CSV 中 `W-OLD-HELD` 没有 production_decision，迁移后变成 `adopted`。报告 defaults 只列 prompt_state；needs_author 随即要求为这件从未采用的作品补写 director/prompt.cn/prompt.en。
- **复现**：`$X/repro_all.sh CH09_10`（夹具在 `$X/fx/LEG1`）。
- **状态**：CONFIRMED：
```
  report status= needs_author | defaults= ['W-OLD-HELD: prompt_state defaulted draft']
  needs_author= [{"work_id": "W-OLD-HELD", "missing_roles": ["director", "prompt.cn", "prompt.en"]}, …]
  migrated W-OLD-HELD production_decision= adopted
```

### CH-10 迁移结果不符合现行范围合同，迁移后的项目无法继续登记；报告不提示
- **严重度**：P2
- **条款**：`R/references/19-project-continuity.md:11`（旧别名无损映射，scope_kind、target_id、market、platform、label、locales 保留真实值）、`:13`（退出 1 时具体待确认项见报告）；03 §2.2（scopes_check 要求 `scope_kind`、`locales`）；PRD F01（逐 target/locale）。
- **位置**：`R/scripts/migrate_project.py:58-93`（normalize_scopes 只映射 id 和 sku，保留旧的单数 `locale`，不补也不报 scope_kind 与 locales）；`:238-247`（2.0.42 路径：恰好 1 个 locale 时写单数 `locale`，2 个及以上时**整个丢弃**；`scope_kind` 仅在同时有 market 和 platform 时才写）；`:342-348` 只写 manifest 和 scopes，不生成 CURATION.md、PLATFORM_EVIDENCE.md、COVERAGE_REVIEW.md。登记器侧：`R/scripts/project-author.py:177`（locales 必须是数组）、`:568-569`（5 份原件必须齐全）、`:198-200`（目录内有同名原件时拒绝 init，迁移产生的 `migration-source/` 副本也算）。
- **现象**：迁移后 `--register` 报 `canonical original missing: CURATION.md`；按 `--init` 的原样表头补齐三份文件后又报 `scope must contain explicit unique locales`；`--init` 也被拒。2.0.42 目标的 `locales:["ms-MY","en-MY"]` 在新 scopes.json 中完全消失，只剩 `migration-source/targets/1.json` 里的原样快照；报告里没有任何关于 scope 或 locale 的待办。
- **复现**：`$X/repro_all.sh CH09_10`（LEG1 为 3.0.64 CSV，LEG3 为 2.0.42 JSON）。
- **状态**：CONFIRMED：
```
  migrated scopes.json = [ { "label": "小号·马来西亚", "market": "MY", "platform": "PlatformA", "target_id": "T-MY-A", "locale": "ms-MY", "id": "MY-S", "sku": "S" } ]
canonical original missing: CURATION.md            (register exit=2)
   after adding the three canonical headers exactly as --init writes them:
scope must contain explicit unique locales           (register exit=2)
existing canonical originals; recover/continue instead of initializing: scopes.json, ASSET_MANIFEST.csv, PLATFORM_EVIDENCE.md, CURATION.md, COVERAGE_REVIEW.md, migration-source/scopes.json, migration-source/ASSET_MANIFEST.csv   (init exit=2)
== 2.0.42，目标 locales [ms-MY,en-MY]
  needs_author mentioning scope/locale: []
  migrated scopes.json = [ { "id": "legacy-2f57eaf3eba84d9b311fb9d4", "label": "S × T-MY-A", "sku": "S", "target_id": "T-MY-A", "market": "MY", "platform": "PlatformA", "scope_kind": "target" } ]
```

### CH-11 详情 surface 等价组未实现，且文档之间冲突
- **严重度**：P2
- **条款**：`R/references/PROJECT_CHAIN_SCHEMA.md:113`、`:118`（`detail = PDP-detail = PDP-detail-image-set = … = PDP-detail-aplus = PDP-description`，“验证器按以下等价组归一化后比较”），与 03 §1.1（“不能把PDP-description与详情图在适用判定中等同”）互相矛盾。
- **位置**：`R/scripts/verify_delivery_chain.py:140-153` 的 `normalize_surface`：`detail` 映射为 `pdp-detail`，其余细分保持原样，所以 `PDP-detail` 与 `PDP-detail-image-set`/`-aplus` 不相等（`:497` 证据匹配据此判定）。PLATFORM_EVIDENCE_TEMPLATE 又要求证据使用细分名，作品按合同写 `PDP-detail` 时就会误判失败。
- **现象**：同一夹具只改作品与证据的 surface，判定结果见下。
- **复现**：`$X/repro_all.sh CH11`
- **状态**：CONFIRMED（代码部分）；文档冲突为 CODE_READ：
```
  work surface=pdp-gallery            evidence surface=gallery                  -> accepted []
  work surface=detail                 evidence surface=PDP-detail               -> accepted []
  work surface=PDP-detail             evidence surface=PDP-detail-image-set     -> failed ['work_evidence_surface_scope_mismatch']
  work surface=detail                 evidence surface=PDP-detail-aplus         -> failed ['work_evidence_surface_scope_mismatch']
  work surface=PDP-detail-image-set   evidence surface=PDP-detail-image-set     -> accepted []
```

### CH-12 README 关于 data-missing-relations 的声明不成立
- **严重度**：P3（文档与代码不符；gate 另有账本检查，不构成误放行）
- **条款**：README 第 10 行（“缺少 opportunity_id/…/text_carrier_id/media_not_required/placement_ref 时保留空值并在 HTML 标记 data-missing-relations”）。
- **位置**：`R/references/file-production.mjs:1899-1900`：`missing` 只收 scope_ids、ledger_kind、opportunity_id、territory_id、proposal_id、task_ids、surface、surface_class、carrier，从不包括 text_carrier_id、media_not_required、placement_ref。
- **现象**：已采用的 text_only 方向 D-MKT 缺 text_carrier_id 与 media_not_required，HTML 的 `data-missing-relations` 为空。
- **复现**：`$X/repro_all.sh CH12`
- **状态**：CONFIRMED：
```
  HTML D-MKT {'data-surface-class': 'text_only', 'data-text-carrier-id': '', 'data-media-not-required': '', 'data-placement-ref': '', 'data-missing-relations': ''}
[CH12] gate exit=1 chain_status=failed findings=[('text_only_media_flag_missing', …), ('text_only_carrier_missing', …), …]
```

### CH-13 gate 对 scopes.json 不健壮
- **严重度**：P3（崩溃时仍为非零退出，不会误放行）
- **条款**：`R/scripts/verify_delivery_chain.py` 文件头说明（“The JSON receipt is written to stdout”），以及 README“任何必需项失败即非零”并给出统一回执。
- **位置**：`R/scripts/verify_delivery_chain.py:268`（`json.loads` 未捕获异常）；`:274-276`、`:187`（`locales` 为字符串时，`[str(x) for x in "ms-MY"]` 按字符迭代）。生成器用 `[].concat(...)`，把同一份数据当作 1 个语种，两边解释不一致。
- **现象**：(a) scopes.json 截断时直接 traceback，没有 JSON 回执；(b) `locales:"ms-MY"` 时报出 5 个按字符拆出的伪范围行，外加一条错误的 `task_locale_mismatch`。
- **复现**：`$X/repro_all.sh CH13`
- **状态**：CONFIRMED：
```
[CH13a] gate exit=1 (no JSON receipt)
json.decoder.JSONDecodeError: Expecting property name enclosed in double quotes: line 1 column 17 (char 16)
[CH13b] gate exit=1 chain_status=failed findings=[('task_locale_mismatch', 'TASK-01: locale ms-MY is not registered on S-MY-T'), ('scope_matrix_row_missing', "范围分账 missing ('S-MY-T', 'T-MY-A', 'm')"), … 's' … '-' … 'M' … 'Y']
```

---

## 3. 已核对且一致的项目

1. **附录A 常量**：规格中的 `HEADERS / MANIFEST / KEYS / EDITOR_KEYS / CANON` 与 `R/scripts/project-author.py` 逐项相等；`verify_delivery_chain.py` 的 DIRECTION/TASK/SCOPE/COVERAGE_REQUIRED 与 HEADERS 相等；PROJECT_CHAIN_SCHEMA §2、§3 的列与 HEADERS 相等。
2. **§2.2 初始化与 scopes_check**：规格示例形状可以初始化。market 范围带 platform 或 target_id 被拒；同 sku/market、同 sku/target 重复被拒；同一 target 的 platform 或 market 冲突被拒。init 只写 5 份原件表头，不写领域行、签收或 CRM/B2B 内容。已有完整原件、子目录内同名原件、表头被改过的残缺初始化都被拒；未改动的残缺初始化可以补齐缺失文件。
3. **§2.3 author_submission**：同批重放字节不变；与已有方向字段冲突被拒；直接 batch 与短提交给同键不同值被拒（`conflicting 方向账本 ['D-01'] field axis`）；task 从方向继承 opportunity/territory/proposal；direction_ids 能投影到同领域、范围相交的探索行；placements 只返回 pending_placements，不写精选文件；task 的 locale、方向、placement 错边都被拒（CH-01 的对照）。
4. **PRD §1.3**：init、`--author-next`、HTML（只有标签字典里出现 crm/b2b）、回执都不默认创建 CRM、B2B、采购相关的任务、页面或测算。历史回执里的 crm/b2b/详情欠项只出现在 `last_receipt: historical_only`，不进入 current_work（符合 03 §3.2、T01）。`verify_asset_tasks` 只在已采用 event 方向时给出 `crm` 的 `task_family_suggestion`，属非阻断观察。
5. **市场级范围读取**：市场范围的 `--author-brief` 不借用其他目标的证据（`available_platform_evidence=[]`）；en-MY 不读 ms-MY 专属证据；市场级 business 任务在 verify_delivery_chain、verify_open_collection、verify_asset_tasks 中都不被要求平台证据或 question_ref；`target_scope_matrix` 不要求市场范围出现在分账中；研究类路由把同 SKU、同市场的市场研究作为 `comparative_business` 只读对照，而不是作为依赖。
6. **读取边界**：`--author-brief` 与 `--read-work` 遇到未知 scope/locale/work 时报具体错误；作品的 scope/locale 不匹配时拒读，不跨范围读取。
7. **README 声明（部分成立）**：运行包内没有任何生成器再合成 `OPP-D-* / TER-D-* / PROP-D-* / PLC-D-*`；`placementIdentity`（`file-production.mjs:842`）确实含 `seat`，但也含不属于正式唯一键的 `choice`。生成器因此放行“同键 selected + alternate”，但 gate 用正式键拦截（探针 `$X/repro_all.sh SELALT`：`[SELALT] close exit=1 … findings=['selection_duplicate_placement']`），未见可观测后果，故不单列为缺陷。另外，咨询性的 `curation-audit.mjs:327, 715` 对没有 ID 的机会行使用位置标签 `OPP-<n>`，它不是生成器，未单列。
8. **gate 与正式包**：gate 非零时构建退出 1、`archive=incomplete`、不生成正式 ZIP（CH-02a、CH-07 等）；没有 Listing 的独立作品不触发精选义务（BASE 可以 published，符合 G03）；`creative_development` 返回作者声明的 category/purpose/scene 与方向 axis/source，未声明的不补（符合 2.1A、G01）。

## 4. 未覆盖与限制
- 未跑需要 `notes/*` 夹具的 21 组正式验收；未做浏览器端筛选或交互验证（HTML 只做静态属性读取）。
- CH-01 的错边都通过文档允许的 `tables` 直接批次或手工写表引入；这正是 gate 作为“唯一交付 gate”应当复核的输入面。
