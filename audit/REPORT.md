# CBCC 3.15.88 对照 PRD 审计报告

2026-12-14｜CBCC master｜基线：`~/.local/.sys/.v2/ws/cbcc/repo`，tag `baseline-3.15.88`，运行时原样未改

## 1. 结论

**完整性**
- 3.15.88 和交接说明一致：
  - 运行时 zip 的 SHA256 是 `e4068361…`；
  - `RELEASE_INVENTORY.json` 里 152 个文件，152/152 哈希匹配；
  - 文档包里的 129 份 md 与运行时逐字节相同。

**基本可用**
- 在 Claude Code 里装上后能用：
  - 10/10 个 Skill 被发现，正文都能读到；
  - 一次最小 FULL 冒烟（模拟商品）产出了 HTML、两份 Excel 和 ZIP，回执是 `technicalClosure: accepted`；
  - 我在干净副本上复测，结果一致。

**但离 PRD 和“通用 skill”还有明显差距。** 共 54 条发现：P0 2 条、P1 7 条、P2 26 条、P3 19 条。52 条已复现；2 条只读了代码（HO-05、CR-08）。

| 问题类别 | 要点 | 代表条目 |
|---|---|---|
| ① 不通用 | Claude Code 按原样装不上；只装 skills 目录时构建器失效；自检容不下多出来的文件；正式生产必须有 Node | HO-01、HO-02（P0），HO-03、HO-04 |
| ② 验收漏放 | 错范围、错 SKU、错语种的交付能以 `accepted` 正式发布，违反 F01“不能用 S 的画面表示 L、用马来语当阿语版” | CH-01、CH-03（P1），CH-04、CH-05 |
| ③ 验收误杀 | 专业上合格的作品让正式构建失败。其中两条与 PRD“不得捏造”正好相反：如实写“页面未打开”会失败、删掉反而通过（CR-03）；市场级作品只有伪造一条平台证据才能通过（CH-02） | CR-01、CH-02（P1），CR-02~05、CH-06、CH-07、CH-11 |
| ④ R01 只修好一部分 | 按当年出问题的原样登记，`--author-impact` 仍然返回空；续作和修订还有 5 处缺陷 | AU-01（P1），AU-02~06 |
| ⑤ 回执、统计、隐私 | 回执 `ok:true` 与 `technicalClosure:pending` 并存；统计把未采用的作品计入件数；交付 ZIP 写入本机用户名路径 | DL-01、DL-02、DL-03、DL-14 |
| ⑥ 超出 PRD §1.3 范围 | CRM 生命周期方法包在 3 条路由里默认加载 | CR-07、CR-08 |
| ⑦ 文档与代码不一致、迁移缺陷 | 多处文档说法与实际行为不符；旧项目迁移会静默补值、产出不合规的 scopes | AU-07、AU-08、CR-06、CR-10、CH-12、DL-08、DL-11、DL-12、CH-09、CH-10 |

与 PRD 一致、不需要改的部分：
- 段落数、A/B 两稿高度相似、作品和方向的数量，都只作提示，不卡构建，符合 F03、F04。
- 没有工具从导演稿拼接模型稿。
- 默认不创建 CRM、B2B、采购相关的任务。
- 项目锁按设计工作。
- 直接编辑原稿只改快照哈希，不伪造修订记录。
- 归档失败时 `technicalClosure` 不会冒充成功。
- 755 条相对链接全部可达。
- 附录 A 的常量与代码一致。

## 2. 验证依据

- 环境：
  - macOS arm64；
  - Node 22.11.0，装在项目内 `.work/node`；
  - Python 3.9.6；
  - Claude Code 2.1.332。
- 隔离做法：
  - 每路审计都在自己的副本上跑；
  - 基线 `repo` 的 `git status` 保持干净；
  - 负责人真实的 `~/.claude` 未改动。
- 复现方式：
  - 四路分项审计都附一键复现脚本，我在本机逐一重跑，结果全部吻合；
  - 主链那一路的输出与原记录逐行一致（只差哈希和字节数）。
- 24 组正式验收：
  - 能单靠运行时跑的只有 3 组：`--runtime-check`、`test_delivery_semantics.py`、`test_open_collection.py`，本机全部退出 0；
  - 其余 21 组依赖工程母包里的 `notes/*` 测试文件和 fixture，这次没有提供，标 **NOT_RUN**；
  - 所以“24/24 通过”这个说法，本次只核实到 3/24。
- 其他 NOT_RUN 项：
  - Excel 在真实表格软件里的重算；
  - 写入系统剪贴板（页面内的复制已截获并核对过）；
  - 旧版深链；
  - `--embed` 媒体；
  - Codex 和 OpenCode 的实机会话。负责人决定只在 Claude Code 和我自己上实测。
- 浏览器项：
  - 用本机 Chrome 的 headless 模式，临时 profile，强制断网，只打开 `file://`。

分项报告（含每条的条款、file:line、完整复现命令和实际输出）：

| 范围 | 报告 | 一键复现 |
|---|---|---|
| 宿主安装与实跑 | [hosts.md](hosts.md) | 命令写在报告里 |
| 主链、范围与身份 | [chain.md](chain.md) | `zsh ~/.local/.sys/.v2/ws/cbcc/.work/chain/repro/repro_all.sh` |
| 作者读取、续作与修订（含 R01） | [author.md](author.md) | `zsh ~/.local/.sys/.v2/ws/cbcc/.work/author/repro/run_all.sh` |
| 创作检查与 10 个 SKILL | [creative.md](creative.md) | `zsh ~/.local/.sys/.v2/ws/cbcc/.work/creative/tools/repro_all.sh` |
| HTML、Excel、ZIP 与回执 | [delivery.md](delivery.md) | 命令写在报告各条里 |

表中路径都相对插件根：`S/` = `skills/cross-border-commerce-creative/`。状态 C = CONFIRMED（已复现），R = CODE_READ（只读代码）。

## 3. 发现清单（按严重度）

### P0（2 条）

| ID | 状态 | 条款 | 位置 | 发现 |
|---|---|---|---|---|
| HO-01 | C | 通用安装要求 | 发行根 | 包里没有 `.claude-plugin/plugin.json` 或 `marketplace.json`，Claude Code 认出 0 个组件。补一个 marketplace 清单后，Claude Code 和 Codex 都能装上，10/10 个 Skill 都被发现 |
| HO-02 | C | 通用安装要求 | `S/scripts/build-workspace.mjs:26-40` | 发行根写死为 `../../..`。只装 skills 目录时，`--runtime-check` 和 `--author-route` 都报 ENOENT |

### P1（7 条）

| ID | 状态 | 条款 | 位置 | 发现 |
|---|---|---|---|---|
| CH-01 | C | F01；03 §2.3；SCHEMA:98/129/174 | `S/scripts/verify_delivery_chain.py:392-442, 650-653` | 唯一的交付验收不复核任务级关系，5 种错误关系都能正式发布：用 ms-MY 的作品交付 en-MY 任务、placement 跨范围、证据来自别的 target、target 和 locale 为空、任务挂在不属于它的方向下。登记入口会拒绝同样的关系 |
| CH-02 | C | F01、F03 | `S/scripts/verify_delivery_chain.py:395-399`；`S/scripts/verify_open_collection.py:338-360` | 市场级（不带平台）的作品，以及标了 `platform_evidence_required=false` 的作品，仍被强制要求平台证据。唯一的过法是伪造一条不带 target 的证据，验收也照收 |
| CH-03 | C | F01 | `S/scripts/verify_delivery_chain.py:463-476` | 范围分账表的内容不被核对。把 L 款记成由 S 款的任务和作品交付，照样发布，HTML 的范围矩阵也照这个错的显示 |
| AU-01 | C | 施工合同 §2（R01）；F09 | `S/references/file-production.mjs:1080, 1087-1089` | R01 的反向修复不完整：`--author-impact` 仍按角色字面比较。按当年原样用 operations 角色登记时，返回为空 |
| CR-01 | C | F04；用户提示词标准 | `S/scripts/prompt-quality.mjs:58-63` | `language_leak` 把英文模型稿里的目标语中文原字判为缺陷。用户标准自己的示例 F 原样照抄就会让正式构建失败，影片的普通话台词也一样 |
| HO-03 | C | 通用安装要求 | `S/scripts/build-workspace.mjs:39-46` | 自检把清单外的任何文件都判失败：Claude Code 的清单、macOS 的 `.DS_Store` 都不行。它还把 `.codex-plugin/plugin.json` 当必需项 |
| HO-04 | C | 通用安装要求；F08 | 全部正式入口 | 正式生产必须有 Node 和 Python，负责人这台 Mac 原本没有 Node。没有 Node 时的降级路线不保证统一验收、双 Excel 和 ZIP |

### P2（26 条）

| ID | 状态 | 位置 | 发现 |
|---|---|---|---|
| CH-04 | C | `S/scripts/verify_delivery_chain.py:553-563, 576-578, 596-600, 619-621` | Listing、合同和精选的身份字段只查非空。缺 `selection_id` 列时，生成器自己合成一个 `placement-<hash>`；target/locale 与 scopes 不一致也能发布 |
| CH-05 | C | `S/scripts/verify_delivery_chain.py:602-606, 632-634`；`S/references/file-production.mjs:841` | 精选的唯一键不把 `gallery` 和 `pdp-gallery` 当作同一个位置，重复占位能发布，被计为 2 个精选位置 |
| CH-06 | C | `S/references/file-production.mjs:1880-1911` | 生成器仍从第一件作品回填方向的身份字段，与 SCHEMA 和 README 的说法相反；合法的账本因此被判失败 |
| CH-07 | C | `S/scripts/verify_delivery_semantics.py:303-310` | 同一提案下的两件作品按文档共用提案章节，正式关闭会因 `duplicate_full_source_block` 失败 |
| CH-08 | C | `S/scripts/project-author.py:173-177, 345-351` | ID 和 locale 含逗号、顿号或空格时初始化也能成功，之后的登记和验收都会出错 |
| CH-09 | C | `S/scripts/migrate_project.py:133-138` | 迁移时把缺失的 `production_decision` 静默补成 `adopted`，报告里不提 |
| CH-10 | C | `S/scripts/migrate_project.py:58-93, 238-247` | 迁移产出的 scopes.json 不符合现行规则（单数 `locale`，多语种被丢掉），还缺 3 份主链原件；`--register` 和 `--init` 都拒收，报告里不提 |
| CH-11 | C | `S/scripts/verify_delivery_chain.py:140-153` | 详情类 surface 的等价组没有实现，`PDP-detail` 与 `PDP-detail-image-set` 判为不匹配；这个等价组本身还包含 PDP-description，与 03 §1.1 冲突 |
| AU-02 | C | `S/scripts/prepare-project.mjs:261-267, 446-449` | `--author-next --scope` 只收窄了 `creative_development`，`current_work` 和 `revision_reviews` 仍是全项目 |
| AU-03 | C | `S/references/file-production.mjs:2343`；`S/scripts/prepare-project.mjs:139, 256-259` | 同一原稿第二次正式修订时，会覆盖第一次仍为 open 的影响记录，恢复时第一次的候选丢失 |
| AU-04 | C | `S/references/file-production.mjs:994` | 任何一条 `original_paths` 损坏，`--author-brief` 就整体崩溃，连 `--author-next` 自己给出的修复命令也崩 |
| CR-02 | C | `S/scripts/prompt-quality.mjs:104, 126` | `internal_token` 区分大小写地匹配 `SUPPORTING`，合法的全大写英文标题会让构建失败 |
| CR-03 | C | `S/scripts/prompt-quality.mjs:588-594` | 研究里如实写“页面未实际打开”就硬失败，删掉这句（内容同样未核实）反而通过。这在奖励隐瞒 |
| CR-04 | C | `S/scripts/verify_open_collection.py:31-34, 251-254` | store、event、social 被写死为媒介域，方法文档允许的纯文字店铺页会让构建失败 |
| CR-05 | C | `S/references/file-production.mjs:153, 191` | 详情屏引用的静图必须另附“13 项读回”（固定标题或独立角色），否则硬失败；图形 SKILL 和 method-03 都说这不是门禁 |
| CR-07 | C | `S/references/30-lifecycle-cohorts.md`；`skills/cbcc-review-analysis/SKILL.md:29` | CRM 作者包（自动化旅程、RFM、分层）在 review、journey-race、operations 三条路由里默认加载，违反 PRD §1.3 和 02 §11.5 |
| CR-09 | C 文本差异，宿主行为 NOT_RUN | `S/SKILL.md:10` | 主 SKILL 第 1 段与 PRD §3 的正式正文不同：删掉了“从个人 Library 物化运行包并核对身份”。**我的意见**：Library 是某个宿主专有的做法，负责人要的是通用 skill，所以不应把它加回来，而应把 PRD §3 改成与宿主无关的回退路线，并保留身份核对。需负责人确认 |
| DL-01 | C | `S/scripts/build-workspace.mjs:237-239` | HTML 生成失败时 CLI 抛栈退出 1，不给回执；加 `--partial` 时已经静默写出一个缺 HTML 的中间包 |
| DL-02 | C | `S/references/file-production.mjs:3414`；`S/scripts/build-workspace.mjs:213, 224, 242` | 回执顶层是 `ok:true`，同时 `technicalClosure:pending`（归档失败时也是这样），与 CLI 的 `ok:false` 相反；CLI 的 `chain_receipt` 指向另一份没有 technicalClosure 的同名文件 |
| DL-03 | C | `S/references/file-production.mjs:349, 1627-1628, 3345` | 统计把 rejected 的作品也算进图形件数和导演、中文、英文稿份数，“媒体未生成”里也列了它们；PRD 的假例本身算对了（19 件、45 份） |
| DL-04 | C | `S/references/file-production.mjs:336, 1690-1697` | 新业务域（例如联盟推广）一律落到“依据与交付 › 历史原稿与附录”，作者声明的分组被丢掉 |
| DL-05 | C | `S/scripts/compare_listing_workbook.py:89-97, 105, 192` | 变体售价只认 `sale_price_myr` 一列，非马币市场的回传价格无法确认 |
| DL-14 | C | `S/scripts/verify_delivery_chain.py:1248`；`S/references/file-production.mjs:3455` | 交付 ZIP 里的回执和交付说明写入了本机绝对路径 `/Users/<用户名>/…`。**我从 P3 升为 P2**：交付物会把本机用户名和目录结构带给客户 |
| HO-05 | R | `S/SKILL.md`；`S/references/18-host-execution.md` | Codex 默认是只读沙箱，写不了项目文件，正文里没有提示要开写权限 |
| HO-07 | C | 宿主权限 | 在 Claude Code 里，插件目录不在工作区内，读随包的方法文件每次都要授权；在 `-p` 模式下会直接被拒 |
| HO-10 | C | 各验收脚本的报错 | 报错只给错误代码，不给合法取值（例如 `production_method` 应写 `ai`）；会话只能去读源码，最后直接改了 `ASSET_MANIFEST.csv`，绕过了登记入口 |

### P3（19 条）

| ID | 状态 | 位置 | 发现 |
|---|---|---|---|
| CH-12 | C | `S/references/file-production.mjs:1899-1900` | README 说缺 `text_carrier_id`、`media_not_required`、`placement_ref` 时会标在 `data-missing-relations` 里，实际从不标 |
| CH-13 | C | `S/scripts/verify_delivery_chain.py:187, 268, 274-276` | scopes.json 损坏时验收直接抛栈、不给回执；`locales` 写成字符串时被按字符拆开 |
| AU-05 | C | `S/references/file-production.mjs:1001`；`S/scripts/prepare-project.mjs:520-528` | 语义别名只覆盖 race 和 creator，operations 角色下 domain 为 live 的原稿，operations 和 strategy 的总览都读不到 |
| AU-06 | C | `S/scripts/prepare-project.mjs:393, 428` | 这里写死了 `python3`。宿主只设 `PYTHON` 时，诊断被静默丢掉：`current_work` 从 9 条降到 3 条，仍然退出 0 |
| AU-07 | C | `S/references/PROJECT_AUTHORING_START.md:71` | 文档说“不带视图参数时保留旧接口”，实际默认是 compact |
| AU-08 | C | `S/scripts/prepare-project.mjs:282, 449, 674, 677` | compact 输出的字段名与 03 §3.2 的输出合同不一致 |
| CR-06 | C | `S/references/47-continuous-detail-production.md:102` | 文档说长度类检查在 `--strict` 下会非零退出，实际只作提示，退出 0 |
| CR-08 | R | `skills/cbcc-review-analysis/SKILL.md:23-24` | 服务蓝图被当作默认产出，与 14 号文件“只在实际服务专项时启用”矛盾 |
| CR-10 | C | `S/scripts/verify_open_collection.py:95`；`S/scripts/test_open_collection.py:114` | 注释写域数为“10+14 / 24”，实际解析出 21 个 |
| DL-06 | C | `S/references/file-production.mjs:334, 1650, 1654` | 社媒、广告等用途的影片被放进“图形与其他作品”，没有“影片”入口 |
| DL-07 | C | `S/references/file-production.mjs:437, 596` | 搜索不匹配作品的用途、SKU 和语种，PRD 4.2 要求匹配 |
| DL-08 | C | `S/references/file-production.mjs:1624, 3430, 3547-3549` | 已完成项目的 `--partial` 导出被标成“仍有待完成内容”；文档里的状态取值与代码不一致 |
| DL-09 | C | `S/references/file-production.mjs:99-112, 361` | 按文档推荐的方式把模型稿登记在合并文件的章节里，复制时会带上章节标题和 `{#id}` 锚点 |
| DL-10 | C | `S/references/file-production.mjs:1623-1624` | 工作台“依据与交付”页没有技术回执，也不显示两个关闭状态 |
| DL-11 | C | `S/references/FULL_DELIVERY_CONTRACT.md:45` | 文档写的五组名称和成员，与 PRD 4.1 和代码都不一致 |
| DL-12 | C | `S/references/file-production.mjs:844` | LISTING_SELECTED 副本目录名多了 `--<16位哈希>`，文档的路径规则没有提 |
| DL-13 | C | `S/references/file-production.mjs:3026` | Listing 工作簿说明页的范围行缺语种，代码读的是不存在的 `scope.locale` |
| HO-08 | C | `skills/cbcc-product-strategy/SKILL.md:6` | 正文开头没有一级标题，与其余 9 个不一致，不影响加载 |
| HO-09 | C | `S/references/file-production.mjs:1104` | `--archive ./x.zip` 被判为不安全路径，退出 1；归档失败时的状态是如实的 |

## 4. 已解答的待测项

“安装后正文直接读取 0/10”这一条：在 Claude Code 上不成立，10/10 个正文都读到了。原因多半在交接时那个宿主（`/mnt/data`、个人 Library 一类的环境），按负责人的决定不再去复现。

## 5. 建议的下一步

修复和通用升级另开一项，计划见那一项。要点：
- 通用打包：
  - 以 skills 文件夹为唯一正本，库存放进 skill 自己的目录；
  - 自检只校验清单里的文件，不因多出来的文件失败；
  - Claude Code 和 Codex 的清单只当薄包装，从同一份来源生成；
  - 写一份各宿主通用的安装说明，含权限注意事项。
- 修验收的漏放和误杀：
  - 漏放：CH-01、CH-03~05；
  - 误杀：CR-01~05、CH-02、CH-06、CH-07、CH-11。
  - 两条“奖励隐瞒或伪造”（CR-03、CH-02）优先。
- 补完 R01，修好续作和修订：AU-01~06。
- 回执、统计和隐私：DL-01~03、DL-14。
- 统一文档与代码，修迁移：其余条目。
- 每一项修复都由工人在干净副本上先写失败用例（RED），再修到通过（GREEN）。我再在干净副本上复测，并用 Claude Code 实跑一次 FULL 冒烟，“我自己”也实跑一次。
