# CBCC 3.15.88 审计｜作者读取、续作与修订（F09）及 R01

审计对象：`~/.local/.sys/.v2/ws/cbcc/repo/`（与 `baseline-src/runtime/` 关键文件逐字节相同，已 `cmp` 核对）。所有运行均在自建副本 `~/.local/.sys/.v2/ws/cbcc/.work/author/plugin` 上进行，源与文档未改动。环境：Node v22.11.0、系统 python3 3.9.6、`PYTHONDONTWRITEBYTECODE=1`。下文路径相对插件根目录。

## 0. 结论

**R01 只修复了一部分。**

- **已修复（GREEN）**：在与 T15 manifest 同形的夹具上（B06 = review/review；B07 = professional operations、role operations、domain race；B09 = operations/operations/creator），14 条路由的总览与聚焦 brief 都读到了 B06/B07/B09。以业务原稿为主体时，`--author-impact`、正式修订返回的 `revisionReview`、恢复入口的 `revision_reviews` 三者一致。合同 §2 第 4 条列出的反例全部符合：另一 scope/locale 只进比较；未采用的原稿不进输入；直接定位仍可读；泛 operations 不扩展；聚焦单件按当前域读取。把 `semanticRole` 关掉（模拟修前的字面比较）后，同一夹具出现大面积遗漏，说明夹具确实能区分修前和修后（见 §2）。
- **未修复**：`impactFor` 里另外两条反查理由仍按字面 `role/professional` 比较：`commercial_summary_or_race_review`（总览/RACE 理由）和 `same_professional_domain`（同专业域理由）。结果是，在 T15 同形登记下，对新作品或改作做 `--author-impact` 时，RACE 和达人原稿都不会作为候选返回（AU-01）。

| ID | 严重度 | 状态 | 摘要 |
|---|---|---|---|
| AU-01 | P1 | CONFIRMED | R01 反向修复不完整：作品主体反查时，RACE/达人候选在别名登记下为空 |
| AU-02 | P2 | CONFIRMED | `--author-next --scope` 只收窄 `creative_development`，`current_work` 和 `revision_reviews` 仍是全项目 |
| AU-03 | P2 | CONFIRMED | 同一业务原稿第二次正式修订会覆盖前一次仍为 open 的影响，恢复时前次候选丢失 |
| AU-04 | P2 | CONFIRMED | 任一记录 `original_paths` 损坏，`--author-brief` 就整体崩溃，包括 `--author-next` 自己给出的修复 argv，并波及其他 scope |
| AU-05 | P3 | CONFIRMED | 语义别名只覆盖 race/creator；operations + domain live 的原稿不被 operations 总览和 strategy 读取 |
| AU-06 | P3 | CONFIRMED | prepare-project 写死 `python3`；只设 `PYTHON` 的宿主上 `--author-next` 静默丢失正式诊断 |
| AU-07 | P3 | CONFIRMED | PROJECT_AUTHORING_START 写"无视图参数保留旧接口"，实际 CLI 默认 compact |
| AU-08 | P3 | CONFIRMED | compact 输出字段名与 03 §3.2 的"输出目标合同"不一致 |

## 1. 夹具与复现脚本

脚本都放在 `~/.local/.sys/.v2/ws/cbcc/.work/author/repro/`，只调用插件自己的 `--init`/`--register` 入口，正式修订走 `fileExport(P).applyDirectorRevision(draft)`（`revise.mjs` 按工作台导出的格式构造 draft）。

- `make_fixture.sh DIR MODE`：建立 4 个 scope：S-MY（target T-MY，ms-MY/en-MY）、S-SG（同 SKU，SG，en-SG）、L-MY（另一 SKU，同 target T-MY，ms-MY）、S-MY-MKT（market scope）。
- 业务记录：B01 truth、B02 market、B06 review/review、B07 operations/race、B09 operations/creator、B-CUR curation、B-STRAT strategy。
- 反例记录：B06-SG（另一 scope 同角色）、B06-EN（同 scope 另一语种）、B09-HOLD（hold，未采用）、B-OPSGEN（泛 operations，无域）、B-L-REVIEW（另一 SKU）。
- 作品：W-01、W-02、W-SG、W-L。
- MODE 说明：`alias` 为 T15 同形；`creator-work` 在 alias 基础上加一件同范围已采用的达人原生静图 W-C（任务域 creator）；`dedicated` 是同样语义、但 B07 用 role race、B09 用 professional/role creator 登记；`locale-split` 把 B06 拆成 ms-MY 和 en-MY 两个 ref。
- 一键复现全部发现：`zsh ~/.local/.sys/.v2/ws/cbcc/.work/author/repro/run_all.sh`。R01 矩阵：`zsh ~/.local/.sys/.v2/ws/cbcc/.work/author/repro/r01_matrix.sh`。
- 环境：`source ~/.local/.sys/.v2/ws/cbcc/.work/author/repro/env.sh`，其中定义 `$W`、`$R`、`$BW = node $R/scripts/build-workspace.mjs`。

## 2. R01 修复部分的实际证据（GREEN）

`r01_matrix.sh` 的实际输出（S-MY ms-MY 总览，Y 表示进入 `inputs`）：

```
market        B06=Y B07=- B09=- | B06-SG=- B06-EN=- B09-HOLD=- B-OPSGEN=- | comparative_business=['B06-SG', 'B06-EN', 'B-L-REVIEW']
review        B06=Y B07=- B09=- | B06-SG=- B06-EN=- B09-HOLD=- B-OPSGEN=- | comparative_business=['B06-SG', 'B06-EN', 'B-L-REVIEW']
strategy      B06=Y B07=Y B09=Y | B06-SG=- B06-EN=- B09-HOLD=- B-OPSGEN=- | comparative_business=['B06-SG', 'B06-EN', 'B-L-REVIEW']
journey-race  B06=Y B07=Y B09=Y | B06-SG=- B06-EN=- B09-HOLD=- B-OPSGEN=Y | ...
image         B06=Y B07=Y B09=- | ...            （video/listing/detail/ads 同）
operations    B06=Y B07=Y B09=Y | B06-SG=- B06-EN=- B09-HOLD=- B-OPSGEN=- | comparative_business=[]
--author-impact B06 -> [('B01','possible_professional_receiver'), ('B02',…), ('B07',…), ('B09',…), ('B-CUR',…), ('B-STRAT',…), ('B06-EN',…), ('B-OPSGEN',…), ('W-01',…), ('W-02',…)]
--author-impact B07 -> [('B09',…), ('B-CUR',…), ('B-STRAT',…), ('B-OPSGEN',…), ('W-01',…), ('W-02',…)]
--author-impact B09 -> [('B07',…), ('B-CUR',…), ('B-STRAT',…)]
```

对照：在独立副本 `plugin-nofix` 中把 `semanticRole` 改成原样返回字面 role（`CBCC_NOFIX=1`），用同一夹具重跑：

```
NOFIX market/product/pricing/opportunity/review/strategy/image/video/listing/detail/ads/operations   B06=- B07=- B09=-
NOFIX --author-impact B06 -> ['B07', 'B-CUR']   NOFIX --author-impact B07 -> ['B-CUR']   NOFIX --author-impact B09 -> ['B07', 'B-CUR']
```

正式修订与恢复一致：B06 修订后，`revisionReview` 与 `--author-next` 的 `revision_reviews`、修订后的 `--author-impact B06` 候选逐项相等（`API==recovery True`、`API==impact(after) True`）。理由都是 `possible_professional_receiver`。显式跨 scope 的 `depends_on`（W-SG → B06）返回 `registered_dependency`。

## 3. 发现

### AU-01｜P1｜R01 反向修复不完整：作品主体反查时 RACE/达人候选为空

- **条款**：
  - 合同 §2 R01 修改规格第 1、2 条："operations 对已明确的 race 或 creator"；"正向brief、反向impact和已有正式revision复用同一个谓词/语义，不复制规则"。
  - PRD F09："新作品、改作和广告实验实际采用后同步策略、Listing/RACE、经营原稿"；"正向阅读和反向候选共享既有范围、目标语与专业读取规则"。
  - 02 §4.5："采用新作品、改作、实验或新的实际承载后，按原有专业交接与 `--author-impact` 返回的候选定位受影响的真实原稿"。
  - `references/PROFESSIONAL_HANDOFF.md:52`："`--author-impact WORK_ID` 返回……总览/RACE及专业阅读候选；正向作者委托与反向候选共用同一个实际专业角色及范围判定"。
- **位置**：`skills/cross-border-commerce-creative/references/file-production.mjs:1080`（`domainsFor(t).has(r.professional)`，按字面 professional 比较）；`:1087–1089`（`['overview','race'].includes(o.ref.role)`、`domainsFor(t).has(o.ref.role)`，按字面 role 比较）。语义别名 `semanticRole`（`:998–1003`）只在 `readsBusiness` 中使用，而 `readsBusiness` 对作品主体直接返回 false（`:1006`）。所以作品主体只能走上面两条字面理由。
- **现象**：
  - 别名登记（T15 同形）下，`--author-impact W-C`（同范围已采用、任务域 creator）和 `--author-impact W-01` 的候选都是 `[]`。
  - 同语义改用专用 role 登记后，两者都返回 B07（`commercial_summary_or_race_review`，`original_refs` 含 race）；W-C 还返回 B09（`same_professional_domain`）。
  - 正向在两种登记下完全相同：`operations work:B09` 的 `creative_neighbours` 含 W-C（`domain:creator`）；`image work:W-C` 的 `inputs` 含 B07 和 B09。正向读到了，反向却查不出。
  - 业务主体也受影响：B02 变更时，别名形态的 B07 只剩 `possible_professional_receiver`，`original_refs` 为空，排序从第 1 降到第 3。正式修订的 `revisionReview` 和恢复的 `revision_reviews` 结果相同（共用 `impactFor`）。
- **复现**：

  ```bash
  source ~/.local/.sys/.v2/ws/cbcc/.work/author/repro/env.sh
  $W/repro/make_fixture.sh $W/rp-creator-work creator-work; $W/repro/make_fixture.sh $W/rp-dedicated dedicated
  $=BW $W/rp-creator-work --author-impact W-C ; $=BW $W/rp-dedicated --author-impact W-C
  $=BW $W/rp-creator-work --author-impact W-01; $=BW $W/rp-dedicated --author-impact W-01
  $=BW $W/rp-creator-work --author-brief operations S-MY ms-MY work:B09   # creative_neighbours
  $=BW $W/rp-creator-work --author-impact B02 ; $=BW $W/rp-dedicated --author-impact B02
  ```

- **状态**：CONFIRMED。实际输出：

  ```
  [creator-work] --author-impact W-C -> []
  [creator-work] --author-impact W-01 -> []
  [dedicated] --author-impact W-C -> [('B07', ['commercial_summary_or_race_review'], ['race']), ('B09', ['same_professional_domain'], ['creator'])]
  [dedicated] --author-impact W-01 -> [('B07', ['commercial_summary_or_race_review'], ['race'])]
  [creator-work] --author-brief operations S-MY ms-MY work:B09 creative_neighbours -> [('W-C', ['domain:creator'])]
  [creator-work] --author-brief image S-MY ms-MY work:W-C inputs -> ['B-CUR', 'W-C', 'B01', 'B02', 'B06', 'B07', 'B09', 'B-STRAT']
  [creator-work] --author-impact B02 B07 -> [(['possible_professional_receiver'], [])] first= B01
  [dedicated] --author-impact B02 B07 -> [(['possible_professional_receiver', 'commercial_summary_or_race_review'], ['race'])] first= B07
  [creator-work] revisionReview(B02) B07 = [(['possible_professional_receiver'], [])]   （正式修订 API，恢复 revision_reviews 相同）
  ```

### AU-02｜P2｜`--author-next --scope SCOPE LOCALE` 没有按范围读取

- **条款**：PRD F09 和 §3.1 技术帮助："`--author-next --scope SCOPE LOCALE` 按范围读取"；02 §4.5："`--author-next --scope` 只按范围读取"；03 §3.2："错误的scope/locale/…不自动跨范围"。
- **位置**：`skills/cross-border-commerce-creative/scripts/prepare-project.mjs:261–267`（解析出 `selectedScope`）。`:447` 只在 `creative_development` 里用到它；`:446` 的 `current_work=[...jobs.values()]` 和 `:449` 返回的 `other_work`、`revision_impacts`、`revision_reviews`、`current_diagnostic_issue` 都没有过滤。
- **现象**：指定 S-SG/en-SG 后，返回结果里仍有 S-MY、L-MY 的当前工作，以及只作用于 S-MY 的 B06 修订候选。
- **复现**：

  ```bash
  source ~/.local/.sys/.v2/ws/cbcc/.work/author/repro/env.sh; $W/repro/make_fixture.sh $W/rp-scope alias
  node $W/repro/revise.mjs $R $W/rp-scope B06 0 $W/repro/b06-rev.md
  $=BW $W/rp-scope --author-next --scope S-SG en-SG
  ```

- **状态**：CONFIRMED。实际输出：

  ```
  creative_development.scopes= [('S-SG', 'en-SG')]
  current_work= [('S-MY','ms-MY','work:B06'), ('S-MY','en-MY','work:B06'), ('S-MY','ms-MY','task:TASK-01'), ('S-MY','ms-MY','task:TASK-02'), ('S-SG','en-SG','task:TASK-SG'), ('L-MY','ms-MY','task:TASK-L'), ('S-MY','en-MY','direction:D-01'), ('S-MY','en-MY','direction:D-02')]
  revision_reviews= [('B06', [{'scope_id': 'S-MY', 'locale': 'ms-MY'}, {'scope_id': 'S-MY', 'locale': 'en-MY'}])]
  ```

### AU-03｜P2｜第二次正式修订覆盖前一次仍为 open 的影响，恢复时候选丢失

- **条款**：PRD F09："原恢复入口从已有`revision_impact`读回`revision_reviews`"；03 §4："`revision_impact`用于记录真实受影响下游"；"`--author-next`从原`revision_impact`读回`revision_reviews`"。
- **位置**：`skills/cross-border-commerce-creative/references/file-production.mjs:2343`（`state.revision_impact={…,[row.work_id]:impactRecord}`，按 work 覆盖）；`scripts/prepare-project.mjs:139`、`:256–259`（恢复只读 `revision_impact`，不读 `revision_impact_history`）。
- **现象**：B06 分两个语种 ref。第一次修订改 ms-MY ref，候选含 B09、B-OPSGEN、W-01、W-02。还没处理这些候选，又修订了 en-MY ref。之后 `--author-next` 的 `revision_reviews` 只剩 en-MY 的 6 个候选；history 里两条都还是 `open`。没有任何提示说明前次影响已被替换。
  - 说明：PROFESSIONAL_HANDOFF 写的是"工作台保存最近一次修订影响"，但恢复一侧没有说明会丢弃尚未处理的前次影响。`--author-impact B06`（整项、不按改动范围）可以人工兜底。
- **复现**：

  ```bash
  source ~/.local/.sys/.v2/ws/cbcc/.work/author/repro/env.sh; $W/repro/make_fixture.sh $W/rp-locale-split locale-split
  node $W/repro/revise.mjs $R $W/rp-locale-split B06 0 $W/repro/b06-ms-r1.md
  node $W/repro/revise.mjs $R $W/rp-locale-split B06 1 $W/repro/b06-en-r2.md
  $=BW $W/rp-locale-split --author-next     # 查看 revision_reviews
  ```

- **状态**：CONFIRMED。实际输出：

  ```
  revision index 0: targets= [{'scope_id': 'S-MY', 'locale': 'ms-MY'}] candidates= ['B01', 'B02', 'B07', 'B09', 'B-CUR', 'B-STRAT', 'B-OPSGEN', 'W-01', 'W-02']
  revision index 1: targets= [{'scope_id': 'S-MY', 'locale': 'en-MY'}] candidates= ['B01', 'B02', 'B07', 'B-CUR', 'B-STRAT', 'B06-EN']
  recovery revision_reviews= [([{'scope_id': 'S-MY', 'locale': 'en-MY'}], ['B01', 'B02', 'B07', 'B-CUR', 'B-STRAT', 'B06-EN'])]
  history= [('1-r82f5e74b', 'open', ['ms-MY']), ('1-r82f5e74b-rf326eb78', 'open', ['en-MY'])]
  ```

### AU-04｜P2｜一条 `original_paths` 损坏即让 `--author-brief` 崩溃，且波及其他 scope

- **条款**：03 §3.2："错误的scope/locale/selector/INPUT_ID使用原具体错误"；"验证每条当前工作真实导航、所有原文均可达"；PRD F09："返回当前工作与完整原稿定位"。
- **位置**：`skills/cross-border-commerce-creative/references/file-production.mjs:994`（`sourceRefs` 直接 `JSON.parse`，没有保护）。调用点：`scripts/prepare-project.mjs:493`（curation 判定）、`:513`、`:540`（`readsBusiness` 遍历 available）、`:601`（`comparativeBusiness` 在 peer 过滤**之前**对全部行调用 `semanticRoles`）。
- **现象**：L-MY 的 B-L-REVIEW 被手工编辑截断了 `original_paths`。
  - `--author-next` 能正确给出 `original_readback` 工作，并附 argv。
  - 但执行这条 argv 会 exit 2，只有一条裸 JSON 错误，没有 work_id，也没有 readback 问题。
  - 与它无关的 S-MY market 总览、S-SG strategy 总览（与 L-MY 既不同 SKU 也不同市场）同样 exit 2。
  - 相比之下，`--read-work B-L-REVIEW` 能正常返回 `unresolved`（exit 1）。
- **复现**：

  ```bash
  source ~/.local/.sys/.v2/ws/cbcc/.work/author/repro/env.sh; $W/repro/make_fixture.sh $W/rp-badjson alias
  python3 $W/repro/break_original_paths.py $W/rp-badjson/ASSET_MANIFEST.csv B-L-REVIEW
  $=BW $W/rp-badjson --author-next
  $=BW $W/rp-badjson --author-brief review L-MY ms-MY work:B-L-REVIEW --compact
  $=BW $W/rp-badjson --author-brief market S-MY ms-MY - --compact
  $=BW $W/rp-badjson --author-brief strategy S-SG en-SG - --compact
  ```

- **状态**：CONFIRMED。实际输出：

  ```
  [['--author-brief', 'review', 'L-MY', 'ms-MY', 'work:B-L-REVIEW', '--compact']]
  --author-brief review L-MY ms-MY work:B-L-REVIEW --compact -> exit=2 :: Expected ',' or '}' after property value in JSON at position 73 (line 1 column 74)
  --author-brief market S-MY ms-MY - --compact -> exit=2 :: Expected ',' or '}' after property value in JSON at position 73 (line 1 column 74)
  --author-brief strategy S-SG en-SG - --compact -> exit=2 :: Expected ',' or '}' after property value in JSON at position 73 (line 1 column 74)
  --read-work B-L-REVIEW -> exit=1   unresolved: [{'work_id': 'B-L-REVIEW', 'error': "Expected ',' or '}' ..."}]
  ```

### AU-05｜P3｜语义别名只覆盖 race/creator，operations + domain live 仍被漏读

- **条款**：合同 §2 R01 修改规格第 2 条："operations总览读取同范围实际已采用业务域，即使未绑定视觉任务"；第 1 条："明确专用原稿角色优先，含混或无域不擅自归类"。
  - 说明：第 1 条字面只列了本次证实的 race/creator，所以这是合同自身边界下留下的同类遗漏，不是对第 1 条的违反。
- **位置**：`skills/cross-border-commerce-creative/references/file-production.mjs:1001`（白名单 `['race','creator']`）；`scripts/prepare-project.mjs:520–528`（总览要求 `role===businessDomain(r)`）。
- **现象**：B-LIVE（professional operations、role operations、`presentation.domain=live`，已采用，S-MY ms-MY）不在 operations 总览和 strategy 总览的 inputs 里（strategy 的上游列表包含 live）。同内容用 role live 登记的 B-LIVE2 能被读到。`--author-impact B-LIVE` 也比 B-LIVE2 少了 B-STRAT。
- **复现**：`zsh $W/repro/run_all.sh` 的 AU-05 段，或：

  ```bash
  source ~/.local/.sys/.v2/ws/cbcc/.work/author/repro/env.sh; $W/repro/make_fixture.sh $W/rp-live alias
  # 写入 BUSINESS/B-LIVE.md、B-LIVE2.md（见 run_all.sh）后：
  $=BW $W/rp-live --register $W/repro/batch-live.json
  $=BW $W/rp-live --author-brief operations S-MY ms-MY - ; $=BW $W/rp-live --author-brief strategy S-MY ms-MY -
  $=BW $W/rp-live --author-impact B-LIVE ; $=BW $W/rp-live --author-impact B-LIVE2
  ```

- **状态**：CONFIRMED。实际输出：

  ```
  operations S-MY ms-MY - -> B-LIVE False B-LIVE2 True B09 True
  strategy S-MY ms-MY - -> B-LIVE False B-LIVE2 True B09 True
  --author-impact B-LIVE -> ['B07', 'B-CUR']
  --author-impact B-LIVE2 -> ['B07', 'B-CUR', 'B-STRAT']
  ```

### AU-06｜P3｜`--author-next` 写死 `python3`，与其余入口的 `PYTHON` 解析不一致

- **条款**：03 §3.2："当前原稿确实欠缺的已采用责任照常返回"；README："完整同发行运行需要 Node 与 Python"。
- **位置**：`skills/cross-border-commerce-creative/scripts/prepare-project.mjs:393`、`:428`（`spawnSync('python3',…)`）。其余入口都使用 `process.env.PYTHON||'python3'`：`scripts/build-workspace.mjs:49/63/214`、`scripts/workspace-guard.mjs:17`、`references/file-production.mjs:2153`。
- **现象**：宿主只通过 `PYTHON` 指定解释器、PATH 里没有 `python3` 时：
  - `--runtime-check` 报 `ready=true`，目录锁、登记都正常。
  - 但 `--author-next` 仍 exit 0，正式诊断却全部丢失：current_work 从 9 条降到 3 条，`current_diagnostic_issue` 显示 ENOENT。
- **复现**：`zsh $W/repro/run_all.sh` 的 AU-06 段（`env -i … PATH=<node bin>:<只含 py 链接的目录> PYTHON=<py>`）。
- **状态**：CONFIRMED。实际输出：

  ```
  normal: current_work= 9
  PYTHON-only runtime-check ready= True
  PYTHON-only: current_work= 3 current_diagnostic_issue= {'source': 'verify_delivery_chain.py', 'scope': 'current adopted originals', 'error': 'Error: spawnSync python3 ENOENT'}
  ```

### AU-07｜P3｜文档称"无视图参数保留旧接口"，与 CLI 默认 compact 矛盾

- **条款**：PRD §3.1 / 03 §3.2："现行无flag默认compact"；`references/19-project-continuity.md:36`："默认 compact 的 `--author-next`"。
- **位置**：`skills/cross-border-commerce-creative/references/PROJECT_AUTHORING_START.md:71`（"无视图参数保留旧接口"）与 `scripts/build-workspace.mjs:89–90`（无 flag 时补 `--compact`）。
  - 只有直接调用 JS 函数 `authorContext()` 时默认是 verbose（`prepare-project.mjs:104`）。
- **复现**：`$=BW $W/rp-alias --author-next`，查看 `view`；`sed -n 71p $R/references/PROJECT_AUTHORING_START.md`。
- **状态**：CONFIRMED。实际输出：`no-flag view= compact`；文档第 71 行原文以"……`--read-work WORK_ID` 读真实原文。无视图参数保留旧接口。"结尾。

### AU-08｜P3｜compact 输出字段与 03 §3.2"输出目标合同"不一致

- **条款**：03 §3.2 的 `--author-next --compact` / `--author-brief … --compact` 输出目标合同（示例）。
- **位置**：`skills/cross-border-commerce-creative/scripts/prepare-project.mjs:282`（job 字段是 `reasons` 数组）、`:449`（`last_full_receipt`）、`:674`（compact `inputs` 是记录元数据，没有 `role`）、`:677`（`subject.proposal_id` 只取 `task?.proposal_id ?? work?.proposal_id`）。
- **现象**：
  - 合同写 `current_work[].reason`，实际为 `reasons`。
  - 合同写 `last_receipt`，实际为 `last_full_receipt`。
  - 合同写 `inputs[{role,work_id,read_argv}]`，实际没有 `role`。
  - 以普通 batch 登记（README 仍支持）时，`work:W-01` 的 `subject.proposal_id` 为空串，而合同示例为 `P-01`；关联任务 TASK-01 和方向 D-01 都是 P-01。用 `author_submission` 登记时记录会继承 proposal_id，不会出现这个问题。
  - 按合同字段名编写的消费方会读不到这些字段。
- **复现**：`zsh $W/repro/run_all.sh` 的 AU-07/AU-08 段。
- **状态**：CONFIRMED。实际输出：

  ```
  no-flag view= compact ; has last_receipt= False ; current_work[0] has reason= False reasons= ['specialist:task_work_missing_from_collection']
  brief inputs[0] has role= False ; subject= {'direction_id': 'D-01', 'proposal_id': '', 'task_id': 'TASK-01', 'work_id': 'W-01'}
  ```

## 4. 已检查、结果一致的项目

- **`--author-route`**：返回 16 条路由。每条有 `entry/methods/examples/technical/conditional/sources`。静图扩展窗口只在 curation/image/detail 的 `authoring_focus` 中返回一次（30 个），video 和 journey-race 不带静图扩展目录。
- **`--author-read`**：全文读取和行段读取都正常。非库存路径、`..` 路径、越界行段、`0:n` 都按预期 exit 2。
- **视图 flag 解析**：flag 只允许放在末尾、只出现一次，`--compact`/`--verbose` 互斥，不会被当成 INPUT_ID。不加 flag 时 next/brief 默认 compact；显式 `--compact` 结果相同。
- **错误信息具体，不自动跨范围**：未知 scope/locale；task/work/direction 与范围不匹配；跨 scope 的 INPUT_ID 报 `input scope/locale mismatch`；非法 selector、未知路由、未知 impact 主体都给出具体错误。
- **R01 正向与业务主体反向**：见 §2。合同 §2 第 4 条的反例都符合：B06-SG/B06-EN/B-L-REVIEW 只出现在 `comparative_business`；B09-HOLD、B06-SG-HOLD、W-SG-HOLD 既不进输入也不进比较；`--read-work B09-HOLD` 和 `work:B09-HOLD` 仍可读；B-OPSGEN 不被扩展到其他域；`operations work:W-02`（ads 域）不引入 B09。
- **比较视图**：只取同 SKU 或同市场的 peer，标注 `comparison_only_not_current_scope_or_adoption`。
- **影响候选不是待办，也不改稿**：修订后 manifest 只有主体行变化，其他原稿逐字节不变，候选不进 `current_work`。
- **直接编辑原稿**：只有 `--author-next` 快照里对应文件的哈希变了。PROJECT_STATE 和 manifest 的哈希不变，没有生成修订记录。compact next 不写任何文件。
- **compact 与 verbose**（含 61 条历史回执）：compact 只带 `counts/group_counts/unmapped_count/read_argv`，`current_work.receipt_items` 只是 (group,index) 列表；verbose 保留完整 continuation、18 组 commissions 和 2 条 unmapped。空项目 `current_work=[]`，`note` 写明"空列表不代表FULL完成"。
- **正式修订**：返回 `revisionReview` 及文档列出的全部字段。基准过期时拒绝且不写入。用故障注入副本在提交中途退出后，`--author-next` 拒绝运行并提示 `--resume-author`；恢复完成后能读到 `revision_reviews`（10 个候选）。
- **项目锁**：
  - 并发竞争：author-next/register/resume/preflight/build/init 都 exit 2（`active project operation; retry serially`），修订 API 抛出同样的错误，期间不写入。
  - 活 PID 的 `.build.lock`：所有入口 exit 2，锁文件内容和 inode 不变。
  - 死 PID 的锁：只读入口照常运行、不删锁；写入口接管锁并在结束后清除。
  - 内容损坏的锁：拒绝运行（`unknown writer status/lock; recover explicitly`）。
  - 存在 pending 意图或 legacy 修订锁时：所有读写入口都拒绝。

## 5. 观察（未列为缺陷）与未运行项

- **观察（未判定为缺陷）**：`CURATION.md` 缺少 `观看任务全集`/`方向账本` 的项目上，`--author-next`、`--author-brief`、`--author-impact` 都 exit 2（`missing/ambiguous canonical table`）；正式修订则能保存，并在 `revisionReview.issues` 里如实报告。现有材料无法确定哪些旧项目形态在支持范围内，所以只记录，不判定。
- **未运行（NOT_RUN）**：其余 21 组正式验收（包括 R01-original/extended）所依赖的 `notes/*` 和 `T15_PRD0165_fixture.zip` 没有提供，它们声称的 PASS 无法在这里核实。本报告的 R01 结论只基于自建派生夹具。Windows 和非 POSIX 行为无法运行。
