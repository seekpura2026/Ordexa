# CBCC 3.15.88 审计｜创意检查（无配额/无长度门禁）与十个 SKILL 入口

- 审计对象：`~/.local/.sys/.v2/ws/cbcc/baseline-src/runtime/`（下文 file:line 均相对此插件根）。只读；本人工作副本 `~/.local/.sys/.v2/ws/cbcc/.work/creative/plugin` 与基线逐字节一致（`diff -rq` 无差异），`repo/` 的 `git status` 为空。
- 依据：PRD `01_完整详细PRD.md`（F03/F04/F05、§1.3、§3、§5）；02 §7（内嵌用户正式提示词标准，与 `references/NATIVE_ONE_SHOT_IMAGE_PROMPT_STANDARD.md` 相同）、02 §11.5；03 工程规格；R02–R06 `REPORT.md` 与 `30项专业提示裁决.csv`。
- 环境：Node 22.11.0（`.work/node`），系统 python3 3.9.6；未联网、未安装任何软件。
- 方法：先读代码分出"硬（`--strict` 非零）/咨询"两类，再用**专业上成立但会触发启发式**的夹具实跑。关键项均做到端到端：用官方 `--init`/`--register` 建项目，跑正式构建 `build-workspace.mjs <project> --full --archive OUT.zip --close`，对照组拿到 `technicalClosure=accepted`、`formal_archive`，再只改一处触发点，观察正式构建是否翻成失败。

## 统一复现入口

```sh
export PATH=~/.local/.sys/.v2/ws/cbcc/.work/node/bin:$PATH TMPDIR=~/.local/.sys/.v2/ws/cbcc/.work/tmp PYTHONDONTWRITEBYTECODE=1
W=~/.local/.sys/.v2/ws/cbcc/.work/creative
S=$W/plugin/skills/cross-border-commerce-creative/scripts
zsh $W/tools/repro_all.sh > $W/fx/repro_all.log 2>&1   # 全部复现（约1–2分钟），只写 $W/fx/repro、$W/fx/out
```

- 夹具都在 `$W/fx/`。`pq-*`：只跑 prompt-quality 的最小项目。`full-base2`：zh-CN 社媒目标，作品 F01 的 CN/EN 稿逐字取自标准示例 F，另有策展与总览业务原稿，经 `--init $W/fx/inputs/scopes.json` + `--register $W/fx/inputs/batch-full2.json` 建立。`full-base3b`：en-US 广告目标，A01/A02 两个实验臂，经 `--register $W/fx/inputs/batch-ab2.json` 建立。
- 工具在 `$W/tools/`：`build_and_report.sh`（正式构建并摘要回执）、`extract_example_f.py`（从标准中逐字取示例 F）、`scan_cjk_sections.mjs` / `scan_hard_regex.mjs`（用脚本中原样摘出的正则扫描全部样例稿）、`check_links.py`、`diff_skill_prd.py`。
- 传导链：`build-workspace.mjs:212-226,236-245` 在 `--full` 时调用 `verify_delivery_chain.py`；后者在 `:1089` 运行 `prompt-quality.mjs --strict`，在 `:1094-1100` 把它的 `findings`/`content_findings` 原样转成 `specialist:*` 发现；`:1244` 规定 `ok = not findings`。因此任一硬项都会让正式构建失败：退出码 1、`chain_status=failed`、`technicalClosure=pending`、不生成正式包。

## 发现汇总

| ID | 严重度 | 状态 | 一句话 |
|---|---|---|---|
| CR-01 | P1 | CONFIRMED | `language_leak` 硬检查把 EN 稿中的目标语中文原字判为缺陷，用户正式标准自己的示例 F 原文即导致正式构建失败 |
| CR-02 | P2 | CONFIRMED | `internal_token` 区分大小写匹配 `SUPPORTING` 且不豁免上屏原字，合法的全大写英文标题会让正式构建失败 |
| CR-03 | P2 | CONFIRMED | `research_sources_not_opened` 由如实披露的字句触发：写明"未实际打开"就失败，删掉这句（内容同样未核实）反而通过 |
| CR-04 | P2 | CONFIRMED | `verify_open_collection.py` 把 store/event/social 等写死为"媒介域"，方法文档允许的纯正文店铺页会让正式构建失败 |
| CR-05 | P2 | CONFIRMED | 详情屏引用的静图必须另有"13 项读回"原稿（固定标题或独立角色），否则硬失败；图形 SKILL 与 method-03 明说它不是门禁 |
| CR-06 | P3 | CONFIRMED | 47 号详情文档称按长度判定的 `detail_*_thin` 等在 `--strict` 下非零退出，实际为咨询、退出码 0 |
| CR-07 | P2 | CONFIRMED | CRM 作者包（30 号文件，含自动化旅程、RFM、分层）在 review/journey-race/operations 路由中默认加载，评论 SKILL 也默认引用，与 §1.3、02 §11.5 冲突 |
| CR-08 | P3 | CODE_READ | 评论 SKILL 把服务蓝图（后台交接、升级、闭环、客服快捷回复）作为默认产出，与 14 号文件"按实际服务专项启用"相矛盾 |
| CR-09 | P2 | CONFIRMED（文本差异）／NOT_RUN（宿主行为） | 主 SKILL 第 1 段偏离 PRD §3 正式正文：删去个人 Library 运行包的物化与身份核对；description 也没有 03 规格要求的 Library 定位 |
| CR-10 | P3 | CONFIRMED | 罗盘域数注释与历史测试断言过期：实际解析 9+12=21 个域，代码中写"10+14""24" |

---

## CR-01｜P1｜`language_leak` 把目标语原字当缺陷，官方标准示例 F 无法通过正式构建

- **条款**：PRD F04（L69）规定两份模型稿的"画面文字保留同一目标语"，并以用户标准全文为"唯一表达及质量标准"；PRD §5（L144）规定"原稿合同不等于新的自动评分门禁"。标准 `NATIVE_ONE_SHOT_IMAGE_PROMPT_STANDARD.md:116`（=02 §7 L515）写明"英文版允许包含真正需要原生显示的中文、阿拉伯语或其他语言文字"；`:15` 写明"不限定……句式或段落数量"。`references/LANGUAGE_POLICY.md:33,38` 写明 EN"除精确目标语原字外不出现中文"。F05 要求逐镜中英指令带对白和字幕原文。
- **位置**：
  - `skills/cross-border-commerce-creative/scripts/prompt-quality.mjs:58-63`：`cjk()` 只豁免引号内文字，且要求引号前 120 字符正好以 `exact … text`、`render … text`、`headline:` 等固定说法结尾。
  - `:125`：所有 `*.en` 角色都适用，包括 `prompt.en`、`film.prompt.en`、`shot.prompt.en`、`audio.prompt.en`。
  - `:215`：详情英文段同样适用（CODE_READ）。
  - `language_leak` 不在 `:648-656` 的咨询集合中，因此是硬项。
- **现象**：标准示例 F（02 §7 L780，标准 L381）写作 `render these exact two lines of Simplified Chinese text:` 后接两行分别加引号的“留一刻”“给自己”。第一行前面紧邻豁免短语，第二行前面紧邻的是第一行，于是"给自己"三个字被计为泄漏。常见写法 `the headline reads “…”`、`set the Chinese title “…”`，以及不加引号的原字，全部判为硬缺陷。只有 `Headline: “…”` 这类固定说法能过。zh-CN 影片 EN 稿里的普通话对白也一样失败。本插件把 `china-ecommerce` 列为关键词，凡是中文（或含汉字的日文）面客图形、影片项目都会撞上。全部样例中，68 个 EN 模型稿章节里真正触发的只有示例 F；扫描器另报出的 `LANGUAGE_POLICY.md` 是代码块里的模板，属扫描误报。
- **复现**：
  ```sh
  node $S/prompt-quality.mjs $W/fx/pq-langleak --strict; echo exit=$?        # 示例F原文
  node $S/prompt-quality.mjs $W/fx/pq-langleak-ctrl --strict; echo exit=$?   # 仅把两行合进一对引号
  node $S/prompt-quality.mjs $W/fx/pq-video --strict; echo exit=$?           # zh-CN 影片，EN稿含普通话对白
  mkdir -p $W/fx/repro
  rm -rf $W/fx/repro/e-trip && cp -R $W/fx/full-base2 $W/fx/repro/e-trip && zsh $W/tools/build_and_report.sh $W/fx/repro/e-trip e-trip
  rm -rf $W/fx/repro/e-ctrl && cp -R $W/fx/full-base2 $W/fx/repro/e-ctrl && cp $W/fx/pq-langleak-ctrl/WORKS/F01/prompt.en.md $W/fx/repro/e-ctrl/WORKS/F01/prompt.en.md && zsh $W/tools/build_and_report.sh $W/fx/repro/e-ctrl e-ctrl
  ```
- **状态：CONFIRMED**（实际输出摘录）：
  ```text
  a1 EN == Example F (NATIVE_ONE_SHOT_IMAGE_PROMPT_STANDARD.md §示例F) verbatim
  diff: < “留一刻”   < “给自己”   ---   > “留一刻   > 给自己”
  [a1 verbatim]  prompt-quality --strict exit=1 ok=False  hard=[('language_leak', 'F01', 'prompt.en 含 3 个非原字中文字符')]
  [a2 control]   prompt-quality --strict exit=0 ok=True   hard=[]
  [phrasing headline_reads]       exit=1  hard=[('language_leak', 'F01', 'prompt.en 含 6 个非原字中文字符')]
  [phrasing headline_colon]       exit=0  hard=[]
  [phrasing chinese_title_inline] exit=1  hard=[('language_leak', 'F01', 'prompt.en 含 6 个非原字中文字符')]
  [phrasing unquoted_exact]       exit=1  hard=[('language_leak', 'F01', 'prompt.en 含 6 个非原字中文字符')]
  [zh-CN film] exit=1 hard=[('language_leak', 'V01', 'film.prompt.en 含 6 个非原字中文字符'), ('language_leak', 'V01/1', 'shot.prompt.en 含 6 个非原字中文字符')]
  [e-ctrl] build-workspace exit=0 ... technicalClosure=accepted chain_status=accepted archiveStatus=published fileExportState=formal_archive
  [e-trip] build-workspace exit=1 ... technicalClosure=pending chain_status=failed archiveStatus=incomplete fileExportState=no_archive
      chain finding: specialist:language_leak | prompt.en 含 3 个非原字中文字符
      specialist: prompt-quality.mjs role= required returncode= 1 ok= False findings= 1
  ```

## CR-02｜P2｜`internal_token` 命中合法的大写英文上屏标题

- **条款**：PRD F04（画面文字保留同一目标语）；标准 `:87` 规定"指定上屏文案不得擅自改写或翻译"；`skills/cbcc-product-image/SKILL.md:45` 规定"不以字数、关键词……判断成稿"；PRD §5。
- **位置**：`skills/cross-border-commerce-creative/scripts/prompt-quality.mjs:104`。正则 `/\b(?:HERO_REQUIRED|DETAIL_ONLY|SUPPORTING|full_product|…)\b/` 区分大小写，且对引号内原字不做豁免（`cjk()` 做了，这里没有）。`:126` 对 CN、EN 都执行，结果是硬项。
- **现象**：广告标题 “SUPPORTING YOUR SLOW MORNINGS” 是常见的全大写英文文案（同类还有腰靠、运动内衣的标题），出现在两份稿里都被判为"内部字段/状态 token"，正式构建因此失败。所有规范样例都没有触发这条正则（136 个样例稿章节零命中），可见这是只命中真实文案的误报，不是样例里的问题。
- **复现**：
  ```sh
  node $S/prompt-quality.mjs $W/fx/pq-token --strict; echo exit=$?
  rm -rf $W/fx/repro/e-token && cp -R $W/fx/full-base3b $W/fx/repro/e-token && python3 -c "import pathlib;b=pathlib.Path('$W/fx/repro/e-token');[ (b/f).write_text((b/f).read_text(encoding='utf-8').replace('Twenty calm cups in one box','SUPPORTING YOUR SLOW MORNINGS'),encoding='utf-8') for f in ['WORKS/A01/director.md','WORKS/A01/prompt.cn.md','WORKS/A01/prompt.en.md','BUSINESS/03_curation.md']]" && zsh $W/tools/build_and_report.sh $W/fx/repro/e-token e-token
  ```
- **状态：CONFIRMED**：
  ```text
  set the headline “SUPPORTING YOUR SLOW MORNINGS”
  prompt-quality --strict exit=1 ok=False hard=[('internal_token','A01','prompt.cn 含内部字段/状态 token'), ('internal_token','A01','prompt.en 含内部字段/状态 token')]
  [e-ab]    build-workspace exit=0 ... technicalClosure=accepted ... formal_archive        # 同项目原标题
  [e-token] build-workspace exit=1 ... chain_status=failed ... fileExportState=no_archive
      chain finding: specialist:internal_token | prompt.cn 含内部字段/状态 token
      chain finding: specialist:internal_token | prompt.en 含内部字段/状态 token
  ```

## CR-03｜P2｜`research_sources_not_opened` 让诚实披露失败，沉默反而通过

- **条款**：PRD §1.1 L21 规定"输入不完整仍完成可做的原稿……仅缺少外部真实数据不影响其他商业内容"，并要求区分事实与未知；F02 L57 规定"未知输入不影响其他工作"；PRD §5。`skills/cbcc-market-research/SKILL.md:16` 规定"不能获得材料时清楚交付可证实部分及未核问题"；`skills/cbcc-review-analysis/SKILL.md:9` 规定"无可访问数据写假设及取证方法"。
- **位置**：`skills/cross-border-commerce-creative/scripts/prompt-quality.mjs:588-594`。只要市场/文化正文中出现 `未实际打开|未在本次运行|执行环境网络不可达|network unavailable|pages not opened`，又没有带日期的访问日志，就判硬缺陷。
- **现象**：两份市场正文内容相同，都只给待核假设和取证计划。写了"本次运行执行环境网络不可达，以下竞品页面未实际打开"的一份，正式构建失败；删掉这一句的一份通过并生成正式包。触发条件是披露字句本身，而不是研究有无完成。结果是惩罚按 SKILL 要求如实标注证据边界的作者，奖励隐去边界的写法。
- **复现**：
  ```sh
  node $S/prompt-quality.mjs $W/fx/pq-research --strict; echo exit=$?
  node $S/prompt-quality.mjs $W/fx/pq-research-silent --strict; echo exit=$?
  # 端到端：repro_all.sh 中 e-research-disclosed / e-research-silent（full-base2 + register $W/fx/inputs/batch-market.json）
  ```
- **状态：CONFIRMED**：
  ```text
  diff: < 本次运行执行环境网络不可达，以下竞品页面未实际打开；下列判断全部为待核假设，不作为已核实结论。
        > 下列判断全部为待核假设，不作为已核实结论。
  [r1 disclosed] exit=1 hard=[('research_sources_not_opened','research','市场/文化正文记录了来源未实际打开，且没有可读的公开来源访问日志；不能把未核实页面写成已完成研究')]
  [r2 silent]    exit=0 hard=[]
  [e-research-disclosed] build-workspace exit=1 ... chain_status=failed ... no_archive
      chain finding: specialist:research_sources_not_opened | 市场/文化正文记录了来源未实际打开……
  [e-research-silent]    build-workspace exit=0 ... technicalClosure=accepted ... formal_archive
  ```

## CR-04｜P2｜纯正文店铺页被 `media_domain_without_work` 拦截

- **条款**：PRD F03 L63 规定"程序不替作者决定"；PRD §1.3 L38、F07 规定按实际采用的内容形式完成店铺/活动内容，"不固定全部渠道"。
  - `references/FULL_DOMAIN_COMPASS.md:32`（Store）："每个采用槽位有 work/reuse 或 **text_only 理由**"。
  - `references/ASSET_TASK_COVERAGE.md:75`：store 的 home/collection/about/faq 等任务"是否有**页面正文**、work 或真实复用"；`:74` 允许社媒"适用文字"。
  - `references/PROJECT_AUTHORING_START.md:106-108`：正文类方向应登记为 `ledger_kind=professional`、`surface_class=text_only`、`delivery_kind=business`。
  - `scripts/verify_asset_tasks.py:57` 也允许 `"store_page": {"static","business"}`。
- **位置**：`skills/cross-border-commerce-creative/scripts/verify_open_collection.py:31-34` 把 `"pdp-gallery","pdp-detail","pdp-video","ads","creator","live","social","store","event"` 写死为媒介域；`:251-254` 规定已采用的媒介域没有 creative 作品或复用就判硬缺陷。正式路径通过 `verify_delivery_chain.py:1081` 以 `--strict-chain`、必需项身份运行这个脚本。
- **现象**：在可通过的项目上新增一个已采用的 `store` 域，方向按文档登记为专业、纯正文（关于页 `STORE/ABOUT.md`，`media_not_required=true` 并写明理由），正式构建失败。作者只有两条路：虚构一个视觉作品，或改写成 creative 方向（而 `verify_delivery_chain.py` 不允许 creative 方向是 text_only）。三个必需校验器之间也互相矛盾：`verify_asset_tasks` 接受，`verify_open_collection` 拒绝。
- **复现**：
  ```sh
  rm -rf $W/fx/repro/e-store && cp -R $W/fx/full-base2 $W/fx/repro/e-store && cp $W/fx/pq-langleak-ctrl/WORKS/F01/prompt.en.md $W/fx/repro/e-store/WORKS/F01/ && mkdir -p $W/fx/repro/e-store/STORE && cp $W/fx/full2-store/STORE/ABOUT.md $W/fx/repro/e-store/STORE/ && node $S/build-workspace.mjs $W/fx/repro/e-store --register $W/fx/inputs/batch-store2.json && zsh $W/tools/build_and_report.sh $W/fx/repro/e-store e-store
  ```
- **状态：CONFIRMED**：
  ```text
  register(e-store) exit=0
  [e-store] build-workspace exit=1 ... chain_status=failed archiveStatus=incomplete fileExportState=no_archive
      chain finding: specialist:media_domain_without_work | store: adopted media domain has no creative work/reuse
      specialist: verify_open_collection.py role= required returncode= 1 ok= False findings= 1
      specialist: verify_asset_tasks.py role= required returncode= 0 ok= True findings= 0
  ```
  同一判断对 `event`、`social` 的纯正文任务同样生效（CODE_READ，L251-254 不区分域）。

## CR-05｜P2｜详情屏引用的静图必须另附固定标题的"13 项读回"，与图形入口说法相反

- **条款**：PRD §5（不新增自动门禁）。`skills/cbcc-product-image/SKILL.md:45`："method-03 的 13 项是语义核对视角，**不是运行门禁**"；`references/NATIVE_ONE_SHOT_IMAGE_PROMPT.method-03.md:24`："13 项不是审批表或**固定 H1 模板**"。反方：`references/47-continuous-detail-production.md:62-63,68` 要求详情引用的 work 带"同件 13 项读回"，缺了即非零退出。
- **位置**：`skills/cross-border-commerce-creative/references/file-production.mjs:153`。读回只认两种形式：名为 `*readback*` 的独立角色，或标题正好是 `13-Point Readback|13 项(读回|成稿读回)|十三项(读回|成稿读回)` 的章节。缺失时 `:191` 报 `detail_prompt_new_incomplete`（屏为 new）或 `detail_prompt_work_missing`（屏为 reuse），两者都不在 `prompt-quality.mjs:648-656` 的咨询集合中，因此是硬项。
- **现象**：同一件导演和 CN/EN 都完整的 AI 静图，单独存在时不需要读回（CR-01 对照组 F01 没有读回也正式关闭）。一旦被详情屏引用，没有另立的读回原稿就无法正式关闭。各文档之间互相矛盾，按图形入口写作的作者会在详情阶段被拦。
- **复现**：
  ```sh
  node $S/prompt-quality.mjs $W/fx/pq-detail --strict; echo exit=$?       # 读回以独立角色登记，标题"成稿复读"
  node $S/prompt-quality.mjs $W/fx/pq-detail-norb --strict; echo exit=$?  # 仅去掉 readback 角色
  ```
- **状态：CONFIRMED**：
  ```text
  [d1 readback present]        exit=0 ok=True hard=[]
  [d2 readback role removed]   exit=1 ok=False hard=[('detail_prompt_new_incomplete','D01/1','S01 / S-US/en-US 缺同件 13 项读回'), …]
  ```

## CR-06｜P3｜47 号文档把长度类详情检查写成"非零退出"，与代码相反

- **条款**：PRD F04 规定"不由长度判质量""没有固定段数或字数标准"。
- **位置**：`skills/cross-border-commerce-creative/references/47-continuous-detail-production.md:102` 写道：`prompt-quality.mjs --strict` 对 `detail_prompt_cn_thin`、`detail_prompt_en_thin`、`detail_prompt_readback_thin`、`detail_reuse_fit_missing`、`detail_alt_thin`、`detail_prompt_work_id_mismatch` 等"返回非零"。实际代码 `scripts/prompt-quality.mjs:648-656` 把除 `detail_prompt_work_id_mismatch` 以外的各项（判据为 <250 字、<300 字、<120 字、<20 字等）全部列为咨询。
- **现象**：文档描述的是长度门禁，这与 PRD 冲突，也与代码不符。读文档的作者会为凑字数而改稿。
- **复现**：`node $S/prompt-quality.mjs $W/fx/pq-detail --strict; echo exit=$?`（详情新屏引用的静图 CN 74 字、EN 223 字）
- **状态：CONFIRMED**：
  ```text
  [d1 short CN/EN, readback present] prompt-quality --strict exit=0 ok=True hard=[]
  advisory_kinds=['detail_prompt_cn_thin', 'detail_prompt_en_thin', …]
  ```

## CR-07｜P2｜CRM 作者包被默认加载

- **条款**：
  - PRD §1.3 L40："客服管理系统、CRM软件/工单/自动化实施｜默认不属于｜不创建任务、状态、签收、栏目、测算表"；L43："FAQ不是CRM"。
  - 02 §11.5 L930-932：不设计"工单、客户档案、客户评分、SLA、自动化实施……不单独建CRM专业域"。
  - `references/FULL_DOMAIN_COMPASS.md:50`："CRM管理不属于默认委托"；`:78-82` 把 CRM（触发、等待、分支、频控、抑制……）列为"明确特殊委托的参考问题（非默认）"。
- **位置**：
  - `skills/cross-border-commerce-creative/references/30-lifecycle-cohorts.md`：L1 标题为"CRM、服务关系、Cohort / RFM / CLV 与 Engage"；L31-45 是"CRM 作者包"，含分层和"3. 自动化旅程：触发→等待→消息→分支→退出"；L25 是 RFM/CLV（属客户评分）；L72-91 是"CRM 每条消息闭合表"，各字段标"必填"；L93-105 是"CRM 序列"，含负责人。全文没有"明确委托"一类的限定。
  - `scripts/author-methods.mjs:29,31,38` 在 review、journey-race、operations 路由中纳入 30 号文件；`:75` 的 `optional` 过滤只含 24/29/32/14，于是 30 落入默认的 `methods`。
  - `skills/cbcc-review-analysis/SKILL.md:29`："按 [客户生命周期](30-lifecycle-cohorts.md) 完成真实适用的欢迎、使用、关怀……原稿及条件"，没有委托条件。同一句里，库存和 B2B 却写明"仅在明确委托时"。
  - 另：`scripts/verify_asset_tasks.py:48` 把 `crm` 列为 event 的基础任务族；它只产生 `task_family_suggestion` 观察（CODE_READ）。
- **复现**：`for r in review journey-race operations; do node $S/build-workspace.mjs --author-route $r; done`（repro_all.sh 中已提取对应字段）
- **状态：CONFIRMED**：
  ```text
  review | methods(default): 30-lifecycle-cohorts.md | conditional: 14-service-blueprint.md
  journey-race | methods(default): 30-lifecycle-cohorts.md | conditional: 14-service-blueprint.md
  operations | methods(default): 30-lifecycle-cohorts.md | conditional: 14-service-blueprint.md,32-search-feed-b2b.md,24-supply-local-advantage.md,29-inventory-operations.md
  ```
  路由说明原文是"conditional 按实际委托选读，非默认采用"，即 `methods` 一栏就是默认采用。

## CR-08｜P3｜评论 SKILL 默认产出服务蓝图，与 14 号方法自身限定矛盾

- **条款**：PRD §1.3 L40、L43；02 §11.5（不设计工单、SLA）；02 L96（不"创建客服/供应系统"）。
- **位置**：
  - `skills/cbcc-review-analysis/SKILL.md:23-24`，章节"服务蓝图与真实可使用正文"，无条件要求重建"后台订单/仓配/质检和交接责任"，写"等待/升级条件……闭环消息""客服快捷回复"。
  - 对照 `skills/cross-border-commerce-creative/references/14-service-blueprint.md:53`："本方法按实际服务专项启用；普通商品FAQ、使用帮助及复购原文属于消费者内容，无需建立客服系统"。`author-methods.mjs:75` 也把 14 号列为 conditional。
  - `references/FULL_DOMAIN_COMPASS.md:35` 却把 `service`（服务蓝图、失败分支、升级、补救、关闭、复验）放进默认的 12 个经营面，而不是放在 L78 的"非默认"表里。
- **现象**：同一服务蓝图方法，在入口 SKILL 里是默认做，在方法文件和路由里是按专项启用，在罗盘里是默认经营面，三处互相矛盾。
- **状态：CODE_READ**（文本比对，未涉及运行）。

## CR-09｜P2｜主 SKILL 第 1 段与 PRD §3 正式正文有实质偏离

- **条款**：
  - PRD §3（L91 标题为"唯一主 Skill 的正式业务正文（直接用于施工，不是说明摘要）"），L93：FULL 开工"正文读取失败或未挂载时，从个人 Library 文件列表物化 `CBCC_<V>_runtime.zip` 原件，解压至项目外，按宿主说明核对发行身份及运行库存"。
  - 03 规格 L75："主Skill可检索简介在正文读取异常时给出当前发行 `CBCC_…_runtime.zip` 的精确个人Library定位"。
  - 05 施工方案 L89：用 01 §3 的完整主正文统一主 SKILL。
- **位置**：
  - `skills/cross-border-commerce-creative/SKILL.md:10` 改为"按包内相对路径读取……若宿主未挂载可执行模块但能读取完整随包文本，按同包分片清单及完整工作台母版恢复……**直接装载完整工作台不需要额外取得安装ZIP**"。分片和母版这条回退路线不再包含运行库存与发行身份核对（`--runtime-check`）。
  - `SKILL.md:3` 的 description 没有任何 Library 或运行包定位。
  - 交接说明 `docs/00_当前正式发行交接说明.md:7` 记载"安装后当前会话：10/10 Skill 可发现，**正文直接读取 0/10**"。也就是说，在实际宿主里可见的只有 description，而它没有给出任何回退路线。
  - 第 3 段的差异（新增 `--author-brief curation SCOPE LOCALE -` 步骤、"原有暂缓与拒绝保持作者原决定"，删去"原稿读回"）不构成冲突：`references/CREATIVE_DEVELOPMENT_PRACTICE.md:25` 仍保留"剩余机会读回"。第 2、4–7 段及 §3.1 技术帮助逐字一致。
- **复现**：`python3 $W/tools/diff_skill_prd.py ~/.local/.sys/.v2/ws/cbcc/baseline-src/docs/01_完整产品与工程设计/01_完整详细PRD.md $W/plugin/skills/cross-border-commerce-creative/SKILL.md`
- **状态**：文本偏离 **CONFIRMED**；宿主正文读取行为 **NOT_RUN**（无法在本机复现宿主，只引用交接说明）。
  ```text
  === para 1: similarity=0.611 identical=False
    replace: PRD«件列表物化 `CBCC_<V>_runtime.zip` 原件，解压至项目外»  →  SKILL«本»
    replace: PRD«核对» → SKILL«与[文件呈现合同](references/FULL_DELIVERY_CONTRACT.md)。直接装载完整工作台不需要额外取得安装ZIP，也不以正式CLI不可用为HTML失败的充分理由。取得完整模块时仍使用同»
    replace: PRD«身份及运行库存» → SKILL«原生验收、双Excel与正式归档»
  === para 2: identical=True   === para 3: similarity=0.730   === para 4–7: identical=True
  ```

## CR-10｜P3｜罗盘域数注释与历史测试断言过期

- **位置**：`skills/cross-border-commerce-creative/scripts/verify_open_collection.py:95` 写作"Read the 10 P01 and 14 business/carrier"；`scripts/test_open_collection.py:114` 历史模式断言 `== 24`；`scripts/curation-audit.mjs:153` 写作"24-domain base compass"。罗盘 `FULL_DOMAIN_COMPASS.md` 的标题是"P01 专业域（9）""经营/载体面（12）"。
- **复现**：`cd $S && python3 -c "from verify_open_collection import compass_domains as c;p,o=c();print(len(p),len(o))"`
- **状态：CONFIRMED**（计数）：`parsed P01=9 OPS=12 total=21`。由此推断 `test_open_collection.py --historical` 在 L114 会断言失败（CODE_READ；未提供历史样本，属 NOT_RUN）。

---

## 已核对且与 PRD 一致的事项

1. **四个脚本中硬/咨询的实际分布**（`prompt-quality.mjs:648-666`、`verify_delivery_chain.py:1104-1211`）：
   - **咨询**：段数（`prompt_one_paragraph`）、二元组相似度（`template_homogeneity`，阈值 ≥0.72）、导演/模型稿要素关键词计数、排版关键词数、四种文字状态、`presence_*` 固定字段与 5 值枚举、复现记录字段、全部 `detail_*_thin` 等长度阈值、`director_body_copied_to_model`。它们只进入 `professional_review`，在回执中只生成 `optional_professional_review_disposition` 观察，不阻断。
   - **硬**：除 CR-01/02/03/05 外，其余硬项与规范一致，包括 `process_phrase`（对应标准 L112、L401"不混入制作过程"，样例零命中）、逐镜角色齐全（F05）、明确画幅/像素冲突、`missing_reference`（虚拟商品豁免见 `PROJECT_AUTHORING_START.md:252`）、详情 `prompt_source` 三态与固定段（`47-…:58-90` 已明文约定）。
2. **用 A/B 两臂实测**（R02–R06 CSV `static:8/9` 的同类情形）：两件单段 EN 稿只差标题，相似度 0.92。prompt-quality `--strict` 退出码 0；正式构建 `e-ab` 得到 `technicalClosure=accepted`、`formal_archive`，`template_homogeneity`、`prompt_one_paragraph` 只出现在回执的咨询区。R02–R06 CSV 中 30 项全部属于咨询类，"适用实验有意相同""不是单独缺陷"等裁决与代码实际分类一致，未见错误裁决。
3. **无张数、轮数、签收、分类门禁**：1 件作品、1 个方向、1 个域的项目可以正式关闭（e-ctrl）；`COVERAGE_REVIEW.md` 为空仍为 accepted（只有 `optional_coverage_review_absent` 观察）；删去 `presentation.category/purpose/scene` 后正式关闭照常（`$W/fx/full2-nocat`）。三个脚本里没有任何作品、方向或类别计数阈值。
4. **`verify_open_collection.py` 的探索记录**：`first_round`/`counterfactual`/`residual_check` 为空或相同文字，都只进 `professional_review`（L231-240），不阻断；固定状态枚举、strict-chain 列与 `PROJECT_CHAIN_SCHEMA.md` §2"新项目全部写齐"一致。
5. **`curation-audit.mjs`**：恒为咨询。退出码 0，回执中 `role=advisory`，其 findings（如 `empty_opportunity_check`、`unclaimed_deliverable`）存在时正式构建照样 accepted。
6. **`author-methods.mjs`**：只做导航，有库存哈希校验，不参与判定；各路由的文件全部可读。
7. **F04"系统不自动由导演字段拼接Prompt"**：`full-stills.mjs`、`file-production.mjs`、`prepare-project.mjs`、`project-author.py`、`migrate_project.py` 中没有任何生成模型稿的代码，写盘只涉及索引、定位、报告；图形 SKILL L28 明令禁止用脚本生成稿件。
8. **SKILL 与 F04/F05**：`cbcc-product-image` 规定八章导演、CN/EN 互为 sibling、"不设固定段数、标题数或字数门槛"（L17、L21、L57）；`cbcc-product-video` 规定片级与逐镜导演、片级与逐镜 CN/EN、按实际镜头与工具能力制作，均与 PRD 一致。
9. **§1.3 B2B/采购/供应/库存**：pricing（L13-15）、opportunity（L9-21）、strategy（L16、L43、L66）、listing（L17，"按实际渠道"）、review（L29 的库存与 B2B）都限定为明确委托。
10. **链接**：129 个 Markdown 文件中共 768 个链接，其中相对链接 755 个，文件全部可达，锚点（`{#id}`/标题）全部可达。检查器经反例验证：故意写错的文件和锚点都能报出。
11. **规范样例自检**：136 个样例模型稿章节没有命中 `internal_token`、`process_phrase`、占位符正则；68 个 EN 章节中只有示例 F 触发 `cjk()`（见 CR-01）。`docs/02_Runtime专业原文` 与 runtime 中同名文件逐字节相同。
