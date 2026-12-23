# 旧版每个部件的去向（第 0 步 B）

对象：engineering-delivery v6.3.4 原样（提交 `2c9433d`），`references/`、`templates/`、`scripts/` 三组共 298 个文件。每个文件在 `disposition.json` 里有且只有一条。

## 0. 一页结论

| | 留 | 接上 | 改 | 并 | 撤 | 合计 |
|---|---:|---:|---:|---:|---:|---:|
| 工具 | 11 | 0 | 22 | 17 | 19 | 69 |
| 指南 | 7 | 14 | 15 | 16 | 12 | 64 |
| 模板 | 34 | 11 | 30 | 33 | 57 | 165 |
| **合计** | **52** | **25** | **67** | **66** | **88** | **298** |

- **留**：真在跑、真在量、真在读事实，主干需要。
- **接上**：内容好，入口从来不带人去，或只在“可选”里出现。
- **改**：主干需要，但现在的样子是错的或有害的。
- **并**：和别的重复，并到指定的那份。
- **撤**：主干不需要，写明会失去什么。

“实跑”是我在容器的副本里真运行过它；自测通过也算，理由里会写明。“只读”是只读了代码或文字，没有验证它能不能用。

**总判断**：旧版的专业内容比它的工具强，执行后半段的工具比前半段的记账工具强。升级时该留下的是测试、证据、axe、部署这几件工具，加上 25 份没接上的指南和模板。该去掉的主要是记账的文件，以及只为核对这些账而写的检查。

### 旧版最好的十样

1. 纵切方法：先写旅程终态、用哪个查询看到它，再分任务。`references/semantic-planning.md:78-85`，配 `templates/package/checks/build_plan.py:189-427` 的检查。
2. 双轴探索的做法其实已经写了：正向从用户和风险推，反向从真实系统查孤岛，再合并。`references/spec.md:60-64`。
3. 九个审计角色的提问，具体到“是不是只看了 HTTP 200”。`templates/package/checks/team_audit.py:534-592`，藏在代码里。
4. 真跑 RED 和 GREEN，并要求同一份测试字节、RED 早于实现。`templates/package/checks/onepack.py:9817`、`templates/package/checks/execution_gate.py:570-577`。
5. 官方 axe 真扫描，状态必须被观察到，写个状态名不算。`templates/package/checks/a11y_scan.py:219-234`。
6. 已验收的测试被删、被改弱会报错。`templates/package/checks/test_history_check.py:95-118`。
7. 每种证据必须拒绝什么。`references/evidence-and-execution-engine.md:44-62`，配 `references/spec.md:683-685` 的造假清单。
8. 从干净检出开始的全新安装，重启后再查同一个对象。`references/deployment-and-full-system-verification.md:76-100`、`references/spec.md:736-740`。
9. 两份评审的检查点和拒绝条件。`templates/review-a.md:20-53`、`templates/review-b.md:20-30`、`references/spec.md:466-470`。
10. 按产品形态和改动决定要哪些产物、加哪族测试。`references/project-shapes.md:25-55`、`references/project-shapes.md:100-115`。

### 五个最大的障碍

1. **主干被写成可选。** `SKILL.md:31`、`SKILL.md:93`、`SKILL.md:120`；包模型也明说不要求真实测试和浏览器证据（`references/package-model.md:54`）。
2. **评审通过可以编，模板还替你编好了。** 我编了两份评审，`review_check.py --strict` 给 PASS。`templates/package/EXECUTION/RECEIPTS.json:15` 和领域评审样例 `templates/package/CURRENT_SPEC/domains/_template/REVIEW_A.json:16` 出厂就写着 APPROVED。
3. **多套账互相核对。** 同一件事分写在任务、验收、覆盖、阶段、状态、视图里，很多工具只在核对它们是否一致。连唯一状态文件在哪都有两种说法（`templates/package/START_HERE.md:11` 对 `templates/package/SOURCE_OF_TRUTH.md:11`）。
4. **第一步就把 PRD 切碎。** `templates/package/checks/build_prd_index.py:171` 遇逗号就断。实跑一份小 PRD，“库存不足时，”成了一条必做项，“部分退款金额不能超过实付金额”却没被认出是要求。
5. **保留的证据工具会冤枉好人，也会放过坏人。** 见下表，全部实跑过。

| 工具 | 实跑看到的 |
|---|---|
| `templates/package/checks/artifact_check.py:1063` | 正确的 403 拒绝被判失败；带 error 的 200 通过 |
| `templates/package/checks/host_evidence.py:58` | 命令里有 `user_preferences`，就被当成参考证据（含 reference 字样），而发布检查只收 PRODUCT |
| `templates/package/checks/host_evidence.py:400` | `echo hi` 记为 PASS |
| `templates/package/checks/a11y_scan.py:235` | 严格 CSP 的页面扫不了；加 `bypass_csp` 后引擎能载入 |
| `templates/package/checks/native_inventory.py:48` | 不认 Playwright 自己的 `--list` JSON |
| `templates/package/checks/execution_journal.py:130` | 20 个进程同时写，应有 23 行只剩 9 行，链也断了 |
| `templates/package/checks/build_receipt.py:58` | 有未提交修改也记 PASS，不标出来 |
| `templates/package/checks/mode_route.py:45` | 什么事实都不给，选出最松的模式 |

### 和升级规划不同的地方

- **规划说双轴探索“没有”（第 04 条）。我读到的是：方法有，没人走到。** `references/spec.md:58-64` 写了两条路径和合并方法，`references/spec.md:343-345` 还写了新项目怎么办。缺的是步骤和产出物，不用从零写。
- **规划说缺全系统终审（第 24 条）。** 单独一步确实没有，但材料齐：`references/spec.md:758-764`、`references/deployment-and-full-system-verification.md:125-145`。
- **规划把问题集中在入口和记账工具。** 我认为证据工具也要先修，否则主干一变成必需，上表这些误判会马上卡住真项目。规划第 2 节没有提到它们。
- **规划说要补“由工具产出”的设计步骤。** 我同意缺产出，但 `templates/ux-decisions.md:5-46` 和 `references/spec.md:188-196` 已有选方向和继承方向的规则，应作为起点。
- **逗号切碎我也实跑到了**，但我的小样本是 16 条里 9 条未分类，低于规划的 85%–98.6%。样本小，不能推翻那个数。
- 规划说的 766 个错误码、两个编译器判断相反，我没有重算或复现。

## 1. 工具

| 文件 | 去向 | 服务于 | 理由 | 依据 |
|---|---|---|---|---|
| `scripts/build_release.py` | 留 | 仓库自检 | 实跑产出 305 个文件的 zip，不含 docs 和 dist。确定性打包，发布 skill 要用。 | 实跑 |
| `templates/package/checks/a11y_scan.py` | 留 | 骨干:axe、要求17 TDD和测试、终验2 | 真的用锁定哈希的官方 axe 4.10.3 在真 Chromium 里扫。实跑：普通页扫出 image-alt、label；打开弹窗后多扫出 color-contrast；只写状态名不给观察条件会被拒绝。要小修三处：严格 CSP 页面实跑报 SCAN_ERROR（:235，用 bypass_csp 实测能解决）；默认浏览器路径只有 Linux（:35）；没有登录态参数，只有 --setup-js（:143）。 | 实跑 |
| `templates/package/checks/build_manifest.py` | 留 | 要求23 交付物、成包步8 成包 | 给包内文件算哈希，实跑 --check 147 项全对。小、确定、导出要用。 | 实跑 |
| `templates/package/checks/build_receipt.py` | 留 | 终验1、终验2、骨干:部署级验证 | 真跑构建，把产物哈希绑到提交和 tree。要补一处：实跑时工作区有未提交修改，仍按 HEAD 记 PASS，也不标脏（:58-62）。 | 实跑 |
| `templates/package/checks/export_package.py` | 留 | 要求23 交付物、成包步8 成包 | 确定性 zip、导出前扫密钥（:167），交付真需要。实跑只试了控制清单检查：缺清单会报错；完整导出没跑。base64 猜测（:197 附近）可能误报。 | 实跑 |
| `templates/package/checks/fixtures/test_v620.py` | 留 | 仓库自检 | 实跑通过（0.17 秒）。测日志、测试历史、运行时表面、构建回执，正好是要留的几件工具。 | 实跑 |
| `templates/package/checks/path_safety.py` | 留 | 要求25 执行纪律 | 写文件前拒绝符号链接和越界路径，实跑挡住指向 /etc/hosts 的链接。所有写工具都用它。 | 实跑 |
| `templates/package/checks/quality_rules.py` | 留 | 要求06 功能深度、要求17 TDD和测试、要求19 四级验收 | “改动影响什么 → 必须用哪种测试技术 → 要什么产物”的对照表（:141-195、:261）。内容具体，AI 自己做常漏掉键盘、几何、恢复。应同时让指南直接引用。 | 只读 |
| `templates/package/checks/runtime_surface_check.py` | 留 | 骨干:部署级验证、终验2、要求11 工程合同 | 拿活进程的真实路由去比 OpenAPI 或声明，能发现“合同写了、服务没有”。这是读事实，不是查表格。没有实跑（需要一个活服务）。 | 只读 |
| `templates/package/checks/skill_lint.py` | 留 | 仓库自检 | 查入口的头部、行数和死链接，实跑通过。便宜有用。要改两点：按字数而不是 500 行（:72，现在 54,634 字节照样过），去掉“步骤数≥176”（:135）。 | 实跑 |
| `templates/package/checks/test_history_check.py` | 留 | 骨干:行为级TDD、施工Behavior | 记住已验收的测试，之后被删或被改弱都会失败；实跑改、删各一次都抓到，Playwright 的 .ts 也能登记。它挡的是 AI 最常见的偷改测试。 | 实跑 |
| `scripts/README.md` | 改 | 仓库自检 | 发布说明有用（:6）；同步一节教人推送到外部仓库（:15-22），要删。 | 只读 |
| `templates/package/checks/artifact_check.py` | 改 | 骨干:axe、骨干:Playwright E2E、要求21 证据进度 | axe 原件判定（:1400 起）很强：核对引擎、候选、状态。但实跑：正确的 403 负例被判“不是 2xx”而拒收（:1063），带 error 的 200 却通过；任何 zip 头都算 Playwright trace（:1883）；键盘轨迹是自己写的 JSON（:1704）。 | 实跑 |
| `templates/package/checks/build_onepack.py` | 改 | 成包步8 成包、要求23 交付物 | 写任务单（:438）和起步文件的部分要留；发现安全控制被删（:819）很好。其余两千多行在同步一批记录文件，又复制所有没人加载的 schema（:2710）。合入唯一编译器后只产一份计划、一份状态。随 fixtures 间接跑过。 | 实跑 |
| `templates/package/checks/build_plan.py` | 改 | 成包步7 唯一计划、要求12 双向追踪、要求10 旅程闭环 | 最值钱的是纵切检查（:189-427）：旅程没有业务结果对象、阶段许诺的页面还没做、后端先行却没有接手人，都会报出。但它和 build_onepack 各编译一遍同一份计划，又绑死多种账本。收成唯一编译器。自测通过。 | 实跑 |
| `templates/package/checks/build_prd_index.py` | 改 | 成包步1 对齐真源、要求03 真源对齐、要求12 双向追踪 | 实跑一份小的中文 PRD：“库存不足时，”“结算页提示‘库存不足’，”被逗号切成独立必做项（:171）；“部分退款金额不能超过实付金额”反而未分类；16 条里 9 条未分类。表格按行读得对（:307）。应按标题、段落、表格行给行号，分类交给读的人。 | 实跑 |
| `templates/package/checks/change_control.py` | 改 | 要求15 精准整改、要求09 设计系统和Demo | 改测试要说明理由（:151）、竣工要与设计相符（:415）、修复先定范围（:505）都有真内容，自测 9/9。但还有严格度档位（:107）和工具登记，表太多。留这三类。 | 实跑 |
| `templates/package/checks/derivation.py` | 改 | 成包步3 双轴探索、要求06 功能深度、要求07 完整PRD | 义务字段好：前提、触发、结果、负例、回读（:184）。但 draft 把同一句 PRD 抄进标题、触发、结果、断言（:348-375），正好制造它想防的机械施工。留字段，去掉自动抄写。 | 只读 |
| `templates/package/checks/execution_gate.py` | 改 | 骨干:行为级TDD、施工Behavior、施工Task | RED/GREEN 必须同一份测试字节（:570）、RED 必须早于实现（:577），这是行为级 TDD 的真规则。但它同时有上百个表格字段检查，又和 evidence_check 重复。只留 TDD 核心。 | 只读 |
| `templates/package/checks/execution_journal.py` | 改 | 要求22 断点续跑、施工Task、方案:一份日志 | 哈希成链的追加日志，实跑断尾可恢复。适合做“唯一日志”的底座。但实跑 20 个进程同时追加，应有 23 行只剩 9 行，链也断（:130-170 没有锁），并行施工前必须加锁。 | 实跑 |
| `templates/package/checks/fixtures/run_fixtures.py` | 改 | 仓库自检 | 实跑 8/8。测的是回读、数据库断言、axe 地址匹配等会留下的判断，跟着保留的工具走；视图和旧源索引的两项随旧件撤。 | 实跑 |
| `templates/package/checks/fixtures/test_remediation_v6.py` | 改 | 仓库自检 | 实跑通过。混着测：先测后写的差异守卫（:105）、必须有角色和浏览器（:136）要留；轮次和资料准入（:40、:240）随旧件撤。 | 实跑 |
| `templates/package/checks/fixtures/test_source_blocks_v630.py` | 改 | 仓库自检 | 实跑通过。测 PRD 表格保留主语列、数字表不当参考资料（:75-107），新索引要保留这些行为；去掉轮次相关的（:150）。 | 实跑 |
| `templates/package/checks/host_evidence.py` | 改 | 骨干:行为级TDD、要求21 证据进度、施工Behavior | 真执行命令，自己算退出码、输出和产物哈希，并能区分“断言失败”和“缺依赖”（:270）。但实跑：命令里有 user_preferences 就被当成 REFERENCE（:58 子串匹配），这类证据会挡住发布；`echo hi` 也得 PASS（:400），只看退出码。 | 实跑 |
| `templates/package/checks/mode_route.py` | 改 | 成包步0 模式、要求01 总目标 | 实跑：给空的 {} 也选出最松的 SINGLE_MAINLINE（缺数按 0，:45、:105），与文档“不确定就最严”相反。方案的模式由业主需求定，工具只需记录选择。 | 实跑 |
| `templates/package/checks/model_check.py` | 改 | 成包步4 建模、要求09 设计系统和Demo | 对比度是真算的（:65、:694），能认出套模板的模型（:451）。但每页强制触控、axe、键盘全为真（:627），桌面后台也要填触控，逼人写假话。自测通过。 | 实跑 |
| `templates/package/checks/native_inventory.py` | 改 | 骨干:Playwright E2E、骨干:最终全验 | 比对“收集到的测试”和“实际跑的测试”，重试后才过的算失败（:84），这条很值钱，实跑成立。但实跑 Playwright 自带的 --list JSON（suites 形状）报 unsupported（:48），主力框架用不上。 | 实跑 |
| `templates/package/checks/onepack.py` | 改 | 施工Behavior、施工Task、施工START、要求16 施工机制、要求22 断点续跑 | 一个类 1.4 万行。真东西在后半：候选内容身份（:9395）、真跑 RED/GREEN（:9817）、START 收口（:14796）。前半几十个检查大多核对表格是否互相一致。拆出后半做小工具。自带总测试 532/533，唯一失败在两任务并行合并。 | 实跑 |
| `templates/package/checks/release_check.py` | 改 | 骨干:部署级验证、终验3、终验6 | 从 Playwright 原生报告读 RC 首跑矩阵（:157、:316），真有用。但要求批准人、评审人、准备人三个名字不同（:603-613），一个人的业主只能编名字；阶段证据可以是自写 JSON（:715）。 | 只读 |
| `templates/package/checks/review_check.py` | 改 | 要求20 独立评审、施工Task | 实跑：我编两个 context_id 和两份 PASS，--strict 照样 PASS。它只比字符串是否不同（:121-131），工具自己也写明不证明独立。内容应由独立评审判断，工具只核对评审报告里的文件、行号和候选是否存在。:190 在循环外用了循环变量，只查到最后一份。 | 实跑 |
| `templates/package/checks/team_audit.py` | 改 | 要求13 独立审计、要求14 审计报告、成包步8 成包、终验5 | 九个角色的提问（:534-592）是全仓最好的审计清单，例如“oracle 是否可回查，不是 HTTP 200/弹窗”。但提问藏在 .py 里，指南里只有缩写；独立性只比 context 字符串（:828）。提问搬到指南，机器部分缩到发任务和收报告。 | 只读 |
| `templates/package/checks/verify_skill.py` | 改 | 仓库自检 | 旧工具自己的总测试，1.5 万行。实跑：有浏览器时 532/533；没有浏览器时整个崩溃（:7166 找不到文件），不是报“缺环境”。换工具期间要它守住保留部分；随工具拆分逐步缩小。 | 实跑 |
| `templates/package/checks/verify_work.py` | 改 | 要求19 四级验收、终验5 | 列出“声称的”和“证据有的”之间的缺口（:54），适合做终审前的清单。输入依赖旧的 86 种记录文件，要改成读一份状态。 | 只读 |
| `templates/package/checks/a11y_scan.mjs` | 并 → `templates/package/checks/a11y_scan.py` | 骨干:axe | 和 .py 是同一件事的第二份实现。实跑结果相同，也有相同的 CSP 故障。留一份就够；若项目只装 Node，可反过来留这份。 | 实跑 |
| `templates/package/checks/audit_domains.py` | 并 → `templates/package/checks/model_check.py` | 成包步6 工程合同、要求11 工程合同 | 好的几条：写操作没有幂等说明（:544）、实体和任务一一对应（:551）、半数实体字段相同（:561）。自测 22/22。其余查评审文件是否齐全，评审长度要≥200 字节（:447）毫无意义。 | 实跑 |
| `templates/package/checks/build_code_index.py` | 并 → `references/discovery-delta-evidence.md` | 成包步2 双轴探索、要求04 双轴探索 | 列出代码的符号、导入、测试和入口，实跑可用。它是“系统轴”探索的现成起点，但现在只服务于认知问答。并入双轴探索，作为扫描步骤。 | 实跑 |
| `templates/package/checks/build_source_bindings.py` | 并 → `references/current-spec-contract.md` | 要求12 双向追踪、要求11 工程合同 | 只在同时有 PRD 和技术设计时，把两边条款互相对上。自测通过。想法并进工程合同步骤：每条技术条款说明它服务哪条需求。 | 实跑 |
| `templates/package/checks/build_source_index.py` | 并 → `templates/package/checks/build_prd_index.py` | 要求03 真源对齐 | 把 PRD 索引换个形状再存一遍。实跑第一步就要求先交评审（SOURCE_REVIEW_REQUIRED）才肯建索引。真源行号和哈希留一份即可。 | 实跑 |
| `templates/package/checks/build_views.py` | 并 → `templates/package/checks/onepack.py` | 要求21 证据进度 | 从状态生成给人看的起步页，写法对（视图不手改）。唯一状态里保留一个“当前到哪、下一步”的输出即可。 | 只读 |
| `templates/package/checks/changes_check.py` | 并 → `templates/package/checks/change_control.py` | 要求15 精准整改、要求05 范围控制 | OpenSpec 式的变更目录，与 change_control 是两套变更账。留“需求→实现→测试→证据”逐行核对（:310）的想法，并成一套。 | 只读 |
| `templates/package/checks/evidence_check.py` | 并 → `templates/package/checks/execution_gate.py` | 要求21 证据进度 | 自述是唯一的证据校验实现（:9），实际 execution_gate 另有一套。两份合成一份。 | 只读 |
| `templates/package/checks/fact_check.py` | 并 → `templates/package/checks/host_evidence.py` | 要求21 证据进度 | 要求每条事实有预期、实际、角色、对象、独立回读，自测 6/6。字段好，但和证据记录是同一件事的第二种文件。 | 实跑 |
| `templates/package/checks/fixtures/test_source_v6.py` | 并 → `templates/package/checks/fixtures/test_v620.py` | 仓库自检、骨干:行为级TDD | 实跑通过（3.5 秒）。大半测资料登记、草稿、轮次这条要撤的链（:313、:600）。有一项必须留：写测试前动了实现就拒绝（:664）。 | 实跑 |
| `templates/package/checks/impact_contract.py` | 并 → `templates/package/checks/change_control.py` | 要求15 精准整改、终验5 | “排在后面”不等于“受影响”，要当前提交上的回归才算核过。规则好，自测 5/5。但它单独一份合同文件，应成为修复范围的一栏。 | 实跑 |
| `templates/package/checks/lint_domains.py` | 并 → `templates/package/checks/model_check.py` | 成包步6 工程合同、要求11 工程合同 | 同一事实只能有一个写入方（:180）、页面角色大于接口角色就是越权（:271 起），这两条能抓真 bug。自测 21/21。并进模型检查。 | 实跑 |
| `templates/package/checks/ownership_check.py` | 并 → `templates/package/checks/build_plan.py` | 要求12 双向追踪、成包步7 唯一计划 | 每个接口、页面、对象有且只有一个负责任务，规则有用，91 行。应由唯一计划直接核对，不另填 OWNERSHIP_MATRIX。 | 只读 |
| `templates/package/checks/package_hardening.py` | 并 → `templates/package/checks/build_plan.py` | 成包步7 唯一计划、骨干:行为级TDD | 自动补门禁：默认命令写死 pnpm test（:32），权限测试路径凭任务号编出（:42），项目里未必有。留“一条派生义务一个行为”（:964），去掉按句子批量造门禁再合并（:1104、:1172）。自测通过。 | 实跑 |
| `templates/package/checks/source_conflicts.py` | 并 → `references/prd-intake.md` | 要求03 真源对齐 | 记录两份资料冲突时听谁的、为什么（:82）。规则一句话能说清，不用 182 行工具；写进资料表的“冲突”栏。 | 只读 |
| `templates/package/checks/source_conversion.py` | 并 → `references/prd-intake.md` | 要求03 真源对齐 | PDF、Word 转文本后，行号怎样对回原文页码（:48），没有映射就明确警告（:92）。这个坑真实存在，作为真源对齐里的一条要求保留。 | 只读 |
| `templates/package/checks/source_registry_v6.py` | 并 → `references/prd-intake.md` | 要求03 真源对齐 | 资料清单加冲突裁决（:308 要求 winner、理由、负责人）有用；585 行里多半是版本、轮次、摘要互绑。留成一张资料表。 | 只读 |
| `scripts/autosync.sh` | 撤 | — | git add -A 后直接推到远端 main（:5、:12），会把别人的半成品一起推走。现在没有远端。失去：一条命令同步。 | 只读 |
| `scripts/install-git-hooks.sh` | 撤 | — | 装一个每次提交都自动推 main 的钩子，失败还吞掉（:10）。对业主的仓库有风险。失去：自动同步。 | 只读 |
| `templates/package/checks/bootstrap_domain_reviews.py` | 撤 | — | 给旧包补评审文件的迁移工具，文件头自己写“新包不得使用”。失去：旧包迁移。 | 只读 |
| `templates/package/checks/build_domains.py` | 撤 | — | 由 MODEL 生成 OpenAPI、权限、验收的草稿包。生成的是骨架，仍要逐条补，容易变成模板施工。自测通过。失去：从模型到接口骨架的快速起步。 | 实跑 |
| `templates/package/checks/build_drafts.py` | 撤 | — | 先生成带占位的草稿，再评审，再“晋升”。多三种状态文件，内容仍要 AI 自己写。失去：未评审草稿不能进计划的硬拦。 | 只读 |
| `templates/package/checks/cognition.py` | 撤 | — | 抽 10 题，用字词重合度 0.6 判断 AI“读懂了”（:37、:152）。照抄原文必过，用自己的话解释反而可能不过。真正有用的只有“压缩后重读”，一句话写进起步页。失去：开工前强制重读的回执。随总测试跑过。 | 实跑 |
| `templates/package/checks/execution_contract.py` | 撤 | — | 把 TASKS 和 ACCEPTANCE 再抄成第三份“只读合同”（:42）再核对没抄错。自测通过，但只有一份计划时没有东西要核。失去：防止两份账不一致的检查，而那两份账本身要去掉。 | 实跑 |
| `templates/package/checks/finalize_package.py` | 撤 | — | 按声明的步骤依次跑别的脚本，并记自己的完成状态。去掉多账本后成包只剩两三条命令。失去：成包中途断了能续跑。 | 只读 |
| `templates/package/checks/gspec.py` | 撤 | — | 把轮次、登记、评审、派生、计划的摘要合成一个总门。只证明这些文件互相对得上，不证明 PRD 读懂了。失去：任何一层过期就不能开工；由唯一计划记资料哈希代替。 | 只读 |
| `templates/package/checks/intake_rounds.py` | 撤 | — | 准入“轮次”再包一层：核对评审是否绑定摘要、严重发现是否有修复引用。方案只有一份状态。失去：资料变了让旧评审失效；一个文件哈希可代替。 | 只读 |
| `templates/package/checks/integrate_domains.py` | 撤 | — | 把领域包条目抄进合同登记和追溯表。领域包撤后没有输入。失去：无。 | 只读 |
| `templates/package/checks/migrate_cross_owner.py` | 撤 | — | 旧字段的一次性迁移。自测通过，但新包用不到，v6 又声明不迁移旧包。失去：旧包迁移。 | 实跑 |
| `templates/package/checks/model_index.py` | 撤 | — | 把 MODEL 改写成 F/R/A/S 四栏索引，自述不增加业务含义。自测通过。失去：供认知问答用的投影。 | 实跑 |
| `templates/package/checks/package_docs.py` | 撤 | — | 从账本生成多份索引 Markdown 和文档图，再检查链接都通。文档少了就不需要。失去：断链检查。 | 只读 |
| `templates/package/checks/package_round.py` | 撤 | — | “轮次控制器”再编排一次已有工具，另写两份状态。失去：跨轮统计未关问题；唯一日志可查。 | 只读 |
| `templates/package/checks/refresh_identity.py` | 撤 | — | 任务单改过后重算哈希。只为多处互存哈希服务。失去：发现任务单被悄悄改动；git 差异就能看到。 | 只读 |
| `templates/package/checks/trace_crosswalk.py` | 撤 | — | 把另一套系统的编号对应到本 skill 编号。自测 6/6。只在从别的包系统搬家时有用。失去：跨系统编号对照。 | 实跑 |
| `templates/package/checks/update_status.py` | 撤 | — | 重算计数和摘要，回填到几份状态文件。多份状态没有了就没有活干。失去：无。 | 只读 |
| `templates/package/checks/verify_spec_coverage.py` | 撤 | — | 统计规范各节有没有被 skill 引用，实跑 --strict 通过。但它通过的同时，规范里的好内容仍没人读到，说明量错了东西。失去：规范路由计数。 | 实跑 |

## 2. 指南

| 文件 | 去向 | 服务于 | 理由 | 依据 |
|---|---|---|---|---|
| `references/a11y-automation.md` | 留 | 骨干:axe、要求17 TDD和测试 | 讲清 axe 原件怎样绑定候选、状态和运行时间，以及零违规不等于可访问（:66）。这是 AI 常说错的地方。入口已引到；补 CSP 与登录页的写法。 | 只读 |
| `references/model-first-construction.md` | 留 | 成包步4 建模、要求10 旅程闭环 | 先写业务对象、事务、失败情形和回读，再写任务（:77-110 的事务样例可直接照填）。防止按任务编号造实体。FRAS 一节（:120）随认知门去掉。 | 只读 |
| `references/quality-and-visual.md` | 留 | 要求17 TDD和测试、要求19 四级验收 | 五种 E2E 身份、12 个质量维度、16 个视觉面，以及“有网页就必须做这五样”（:72）。这是骨干的正面规定。 | 只读 |
| `references/runtime-data-and-external-dependencies.md` | 留 | 要求11 工程合同、骨干:部署级验证 | 没有密钥时要报配置错误，不许用假数据演示成功；客户端实现和真连验证分两步（:78）。直接对付 AI 最常见的假完成。 | 只读 |
| `references/runtime-surface.md` | 留 | 骨干:部署级验证、终验2 | 用活进程的路由核对合同，不导入项目代码（:27-36）。短，配着能跑的工具。 | 只读 |
| `references/tdd-behavior.md` | 留 | 骨干:行为级TDD、施工Behavior | 一个行为一个测试、一轮红绿重构；写实现前只许动测试路径（:78-80）。比 AI 习惯的“先写完再补测试”更严，具体可执行。 | 只读 |
| `references/test-identity-history.md` | 留 | 骨干:行为级TDD、施工Behavior | 已验收的测试只能加不能改弱；合法修改走登记（:35）。50 行，配着实跑可用的工具。 | 只读 |
| `references/ai-security-nonfunctional.md` | 接上 | 成包步6 工程合同、要求11 工程合同 | AI 功能的合同、每个敏感动作的权限和审计字段（:46）、性能预算（:59）。对有 AI 或权限的项目很具体。入口从未提到。 | 只读 |
| `references/current-spec-contract.md` | 接上 | 成包步6 工程合同、要求11 工程合同 | “七份合同”在旧版里的正主：每类合同写什么、何时必需（:7-36）、反模式（:118）。入口不提，而包模型还说不要求（package-model.md:226）。 | 只读 |
| `references/deployment-and-full-system-verification.md` | 接上 | 骨干:部署级验证、终验1、终验2、终验6 | 从干净检出加锁文件开始的全新安装（:76-100）、全系统验证矩阵（:125-145）、部署脚本合同（:159）。骨干的正文，却只在入口的“可选”节出现（SKILL.md:120 之后）。 | 只读 |
| `references/domain-build-review.md` | 接上 | 要求13 独立审计、成包步8 成包 | 按领域分工编写、交叉评审；覆盖数必须机器重算（:44-53）；哪些事不用问业主（:78-91）。删掉 :99 的死命令。入口从未提到。 | 只读 |
| `references/domain-mechanisms.md` | 接上 | 成包步6 工程合同、要求06 功能深度、要求11 工程合同 | 支付、审批、异步任务等机制各有合同字段、状态、负例（:17-57）。AI 自己写常漏“结果未知”状态。入口从未提到。 | 只读 |
| `references/dynamic-plan-and-ownership.md` | 接上 | 要求16 施工机制、施工Task | 测试归谁、谁能写哪里（:57-64），什么风险要加什么专项评审（:86-97），并行条件（:32）。只在“可选”节出现。 | 只读 |
| `references/evidence-and-execution-engine.md` | 接上 | 要求21 证据进度、施工Behavior | RED 必须是断言失败，缺依赖不算（:28-42）；每种证据必须拒绝什么（:44-62）。这是防假绿的核心表。入口从未提到。 | 只读 |
| `references/prd-intake.md` | 接上 | 成包步1 对齐真源、要求03 真源对齐、要求05 范围控制 | 大 PRD 怎样先建索引再分块读、用台账证明没漏（:84-128）；维度清单（:37-47）。入口从未提到。:90 的旧索引路径要改。 | 只读 |
| `references/profiles/commerce.md` | 接上 | 成包步3 双轴探索、要求06 功能深度 | 多方电商的对象清单、生产义务和“一个外部服务一个任务”（:39-44）。入口提到了，但只作词汇表；应在双轴探索时按行业加载。 | 只读 |
| `references/project-shapes.md` | 接上 | 成包步0 模式、要求17 TDD和测试、要求19 四级验收 | 按产品形态列出要什么产物（:25-55）、改了什么就加哪族测试（:100-115）、不适用只许用哪些理由（:121）。入口从未提到。 | 只读 |
| `references/scale-and-anti-patterns.md` | 接上 | 成包步7 唯一计划、要求16 施工机制 | 规模反模式的“症状→修法”表（:17-49）来自真实包。规模数字（:7-8）只能当参考，与 project-shapes.md:81 不一致。入口从未提到。 | 只读 |
| `references/spec-index.md` | 接上 | 要求01 总目标 | 规范的章节地图和关键锚点（:29）。入口叫人按章节读规范，却没给这张图。补上每一步对应的行号。 | 只读 |
| `references/spec.md` | 接上 | 要求08 全端UI/UX、要求19 四级验收、要求20 独立评审、终验1、终验3、终验6 | 948 行规范，专业内容最多的一份：UX 决策对象、四层信息披露、评审拒绝条件、负例族、全新环境、发布清单。入口提到五次，但只说“按章节读”，没说哪一步读哪几行。正文不改，由各步直接指到行。 | 只读 |
| `references/verification-shift-left.md` | 接上 | 骨干:Playwright E2E、施工START、要求19 四级验收 | 第一条纵切就要端到端，谁改谁证，不等到预发才第一次跑（:20-27）；:31-45 是真实项目踩过的症状。入口从未提到。 | 只读 |
| `references/anti-mechanical-construction.md` | 改 | 要求06 功能深度、成包步4 建模 | 用真实翻车的包讲清机械施工长什么样（:6-15），验收必须能失败（:53-68）。但多用百分比和条数判定（:65、:80、:91），会逼人凑数。留例子和验收四要素，阈值改为评审提问。 | 只读 |
| `references/autonomous-package-completion.md` | 改 | 要求25 执行纪律、要求26 执行纪律 | 什么时候才可以停下问业主（:35-53），没答案时的默认做法（:57-66），正是“不停下来”的规则，入口却从不提。白名单要收成方案的三条；阶梯表用的模式已删除（:24-33）。 | 只读 |
| `references/change-control.md` | 改 | 要求15 精准整改、要求05 范围控制 | 修复先写范围再动手（:219-248）、改测试的合法路径（:31-65）、观察复用条件（:273）都很具体。但五类账、三档严格度（:286）太重。留整改和测试修订两类。 | 只读 |
| `references/cognition-gate.md` | 改 | 要求22 断点续跑 | 压缩后必须重读当前任务，这一条要留。其余是抽题、打分、回执（:22、:42），用字词重合判断理解，:51 自己也承认可伪造。缩成起步页里一条规则。 | 只读 |
| `references/discovery-delta-evidence.md` | 改 | 成包步2 双轴探索、要求04 双轴探索 | 名义上的“双轴探索”，实际只查两份记录是否字面不同（:19-22），没说怎样探索产品轴和系统轴，也没给绿地项目出口。需要重写探索方法。 | 只读 |
| `references/e2e-and-deployment-model.md` | 改 | 骨干:Playwright E2E、骨干:部署级验证、要求10 旅程闭环 | 旅程登记和共享浏览器环境（:82-90）有用。但七种归属允许后端任务把 E2E 推给以后的页面任务（:12），成了少跑的出口。改成：谁交付旅程结果，谁在本 START 跑 E2E。 | 只读 |
| `references/execution-contract.md` | 改 | 要求16 施工机制、要求21 证据进度 | 近 400 行在描述十几个账本的字段；:39 默认一个 START 一次提交，与每任务提交相反；:300 仍要求已删除的模式。留 TDD 阶段证据（:24）和并行执行规则（:340），改成一份状态、一份日志的说明。 | 只读 |
| `references/mode-router.md` | 改 | 成包步0 模式、要求01 总目标 | :63、:66 说不确定就最严，:59 又把单人默认成 DEMO；工具照后者走（空输入即最松）。方案的模式不同，留“模式只定一次、不许中途降级”（:103）。 | 只读 |
| `references/package-model.md` | 改 | 成包步8 成包、要求23 交付物 | 明写包不要求真实测试、浏览器证据、发布（:54），合同可省（:226），施工协议“可选”（:319），做完就停（:315）。这些正是骨干被降级的出处。留包内容清单，改写口径。 | 只读 |
| `references/prd-derivation.md` | 改 | 成包步3 双轴探索、要求06 功能深度、要求07 完整PRD | 说清为什么一句 PRD 背后有多条义务（:6-16），例子短而准（:67-80）。但流程（:36）建立在按句索引和自动草稿上，而草稿只抄原句。改成读功能后推导。 | 只读 |
| `references/prd-to-package-runbook.md` | 改 | 成包步0 模式、成包步8 成包 | 唯一从头到尾的操作顺序。实际顺序漏掉模式选择（:17 直接初始化），整条走在轮次、草稿、晋升上（:91、:105）。按方案步 0–8 重写。 | 只读 |
| `references/professional-capability-plan.md` | 改 | 成包步5 UI/UX与Demo、要求18 专业Skills | 按缺口找专业 Skill，用完要留下采用了什么（:41、:64）。但要填 157 行 JSON（:103），而且代码从不读那份 JSON。缩成一页：哪一步用哪类 Skill、交回什么。 | 只读 |
| `references/semantic-planning.md` | 改 | 成包步7 唯一计划、要求10 旅程闭环、要求16 施工机制 | :78-85 的切法是全仓最好的：先写旅程终态、用哪个查询看到它，再定任务。但 :222 按 120 条硬切，与 :186 自相矛盾；没有 Unit 这一级。 | 只读 |
| `references/team-audit.md` | 改 | 要求13 独立审计、要求14 审计报告、终验5 | 角色分工（:5-19）和自动修复循环（:97）对。但真正的提问在 team_audit.py:534-592，这里只剩半句；回执要填一堆摘要（:44-86）。把提问搬来，回执缩成“发现+位置+怎样复现”。 | 只读 |
| `references/ux-and-prototype.md` | 改 | 成包步5 UI/UX与Demo、要求08 全端UI/UX、要求09 设计系统和Demo | 会核对设计来源、原型观察（:55-114）和竣工是否走样（:156-176），都好。但它只检查一份设计，不教怎样产出设计系统，也没有 Demo 与业主确认；G0–G12（:116）是空格子。补产出步骤。 | 只读 |
| `references/change-lifecycle.md` | 并 → `references/change-control.md` | 要求15 精准整改 | 另一套变更流程（提案、差异规格、归档）。留“变更要绑定任务和旅程”（:69），并成一套。 | 只读 |
| `references/code-cognition-and-fras.md` | 并 → `references/cognition-gate.md` | 要求22 断点续跑 | 同一套 AOCI 想法的第二份说明；:23 讲改代码前先读哪些文件，可留一句。 | 只读 |
| `references/domain-gate-fixtures.md` | 并 → `references/domain-build-review.md` | 仓库自检 | 22 个门禁自测的名单，只对改工具的人有用，只留被保留规则的几行。 | 只读 |
| `references/domain-gate-model.md` | 并 → `references/domain-build-review.md` | 要求14 审计报告 | 八类缺陷的定义和典型错误（:14-25）是写审计发现的好分类。门禁机制部分随领域包去掉。 | 只读 |
| `references/domain-pipeline-discipline.md` | 并 → `references/domain-build-review.md` | 要求13 独立审计 | 值钱的是实测反模式（:71-79），如先动工又重排编号导致全域编号漂移。其余与 domain-build-review 重复。 | 只读 |
| `references/execution-facts-and-inventory.md` | 并 → `references/evidence-and-execution-engine.md` | 要求21 证据进度、骨干:最终全验 | 收集数要等于执行数（:42-60），后续任务不等于受影响方（:83）。规则好，单独成篇没必要。 | 只读 |
| `references/execution-journal.md` | 并 → `references/evidence-and-execution-engine.md` | 要求22 断点续跑、方案:一份日志 | 日志的八条硬规则（:23-32）短而准，作为“唯一日志”的一节。 | 只读 |
| `references/multi-path-execution.md` | 并 → `references/dynamic-plan-and-ownership.md` | 要求16 施工机制 | 四种并行方式各自的前置条件（:15-24）清楚，与动态计划的并行阶梯重复。 | 只读 |
| `references/package-applicability-matrix.md` | 并 → `references/project-shapes.md` | 成包步0 模式 | 机制逐项判“要/视条件/不要”的默认表（:25-60）有用，与项目形态表说同一件事。 | 只读 |
| `references/package-audit.md` | 并 → `references/evidence-and-execution-engine.md` | 要求13 独立审计 | 主体是已删除脚本的 15 种模式（:3、:27-46）。唯一有用的是“必须能拒绝的负例”清单（:75-91）。 | 只读 |
| `references/package-contract.md` | 并 → `references/package-model.md` | 成包步8 成包、要求23 交付物 | 第二份“包里要有什么”，:40-153 列得更细，:241 有反模式。与 package-model 说法不一（:33 合同必需，对方说不必）。合成一份。 | 只读 |
| `references/profiles/generic.md` | 并 → `references/semantic-planning.md` | 成包步7 唯一计划 | 29 行通用词汇，几乎每句都已在 semantic-planning。 | 只读 |
| `references/semantic-drafts.md` | 并 → `references/prd-derivation.md` | 成包步3 双轴探索 | 草稿、评审、晋升三段流程。只有一句值得留：没读懂的地方明写缺什么，不许编。 | 只读 |
| `references/source-bundle.md` | 并 → `references/prd-intake.md` | 成包步1 对齐真源 | v6 的资料目录布局。留“磁盘上只有一份资料索引”（:3-5），其余随轮次撤。 | 只读 |
| `references/start-handoff.md` | 并 → `references/execution-contract.md` | 要求22 断点续跑、施工START | 23 行，说明 START 起步包和交接文件。作为状态说明的一段。 | 只读 |
| `references/tooling-portfolio.md` | 并 → `references/professional-capability-plan.md` | 要求18 专业Skills | “每个工具能证明什么、不能证明什么”的表很好（:19-54）。但把 Playwright、axe 标成 OPTIONAL_PROVIDER（:23-24），要改成必需。并成一页短的能力说明。 | 只读 |
| `references/absorption-superpowers-openspec.md` | 撤 | — | 当初打算从别的框架搬什么的路线图，已完成。失去：不吸收清单的理由（:74）。 | 只读 |
| `references/audit-2026-11-25-full.md` | 撤 | — | 同一天的第二份审计记录。失去：残余风险清单（:51），其中仍有效的已由本次盘点覆盖。 | 只读 |
| `references/audit-2026-11-25.md` | 撤 | — | 某一天对旧版的审计记录。历史，不是指南。失去：当时修了什么；git 里有。 | 只读 |
| `references/framework-research.md` | 撤 | — | 对其他框架的调研笔记。失去两个好想法，要另外记下：撤掉修复后测试必须再变红（:43）；用行为评测场景检查 skill 本身（:47）。 | 只读 |
| `references/migration-v6.md` | 撤 | — | 给旧包使用者的版本说明，其实内容是“不迁移”。失去：旧新名称对照。 | 只读 |
| `references/round-controller.md` | 撤 | — | 只描述要撤的 package_round.py。失去：无。 | 只读 |
| `references/spec-alignment.md` | 撤 | — | 规范逐节对照机制的矩阵，给维护者自查。施工的 AI 用不上。失去：规范条目落在哪的对照。 | 只读 |
| `references/spec-coverage-audit.md` | 撤 | — | 自评覆盖率的报告。覆盖“有”不等于有人读到。失去：自评结论。 | 只读 |
| `references/spec-coverage-current.json` | 撤 | — | 同上的当前版。verify_spec_coverage 实跑通过：72 条路由、60 组、42 组标为可选。失去：无施工内容。 | 实跑 |
| `references/spec-coverage.json` | 撤 | — | 自评的机器账本，只有两个自检脚本读它。失去：无施工内容。 | 只读 |
| `references/spec-to-skill.md` | 撤 | — | 讲怎样维护旧 skill。:43 禁止把施工检查放进门禁，与业主的骨干相反；:25 要兼容三种旧形态。失去：旧维护流程。 | 只读 |
| `references/trace-crosswalk.md` | 撤 | — | TradeOS 编号到本 skill 的对应。对新项目没用。失去：搬家时最易丢的东西清单（:74-85）。 | 只读 |

## 3. 模板

成组的先列在这里，每个文件在 `disposition.json` 里各有一条。

| 一组文件 | 去向 | 理由 | 依据 |
|---|---|---|---|
| 空占位文档（7 份 `docs/00`–`06`） | 撤 | 每份只有一句 Placeholder。空文件让人以为写过；真表在 `templates/` 里。失去：文件编号约定。 | 只读 |
| 空目录说明（`docs/construction`、`docs/specs`、`docs/states`、`infra`、`src`、`tests` 的 README） | 撤 | 一两句话的目录说明，对施工没有指导。失去：规范快照的放置约定。 | 只读 |
| 官方 axe 4.10.3（`vendor/axe-core/` 4 份） | 留 | 本体、哈希、版本、许可证。实跑：扫描器核对哈希后加载并扫出违规；许可证是只读。 | 部分实跑 |
| 变更目录（`CHANGES/` 6 份） | 并 → `references/change-control.md` | 与变更控制是两套账。留三样：为什么改；需求、实现、测试、证据逐行对应；新增、修改、删除的写法。任务清单进唯一计划。 | 只读 |
| 预填通过的评审样例（`CURRENT_SPEC/domains/_template/REVIEW_A、B`，`RECHECK_A、B`） | 撤 | 四份都预填 PASS_WITH_LIMITATIONS（各 :8），REVIEW 两份还有 APPROVED（:16）。复制过去就等于评审过了，有害。失去：发现的字段格式，由 `review-a.md`、`review-b.md` 接替。 | 只读 |
| 没有代码加载、随旧流程撤的格式（`SCHEMAS/` 18 份） | 撤 | 属于草稿、轮次、领域包、资料登记、归属矩阵、G0–G12。代码没有加载它们来校验（只有 `acceptance` 被加载）。失去：机器格式说明，没有实际校验损失。 | 只读 |

### 3.1 `templates/*.md`

| 文件 | 去向 | 服务于 | 理由 | 依据 |
|---|---|---|---|---|
| `templates/acceptance-plan.md` | 接上 | 要求17 TDD和测试、要求19 四级验收、成包步7 唯一计划 | 越权、跨租户、重复提交等负例清单（:42-48），写测试前逐项过。没有任何指南提到它。 | 只读 |
| `templates/onboarding-probe.md` | 接上 | 成包步2 双轴探索、要求22 断点续跑 | 接手已有仓库时先查什么：根目录、版本、命令、环境、未提交内容（:5-31）。正是系统轴探索的第一步。入口不提。 | 只读 |
| `templates/operations.md` | 接上 | 终验6、骨干:部署级验证、要求23 交付物 | 上线冒烟检查和通过条件（:18-27）、监控与回滚。骨干“上线后冒烟”的现成表。入口不提。 | 只读 |
| `templates/project-truth.md` | 接上 | 成包步1 对齐真源、要求03 真源对齐、成包步4 建模 | 权限矩阵、状态机、不变量的表（:35-53），做业务建模前就该填。:7 引用已删除的检查模式，要改。入口不提。 | 只读 |
| `templates/quality-dimensions.md` | 接上 | 要求06 功能深度、要求13 独立审计 | 12 个质量维度，每个给出要问的问题和可执行断言（:6-19）。25 行，密度高。入口不提。 | 只读 |
| `templates/release.md` | 接上 | 骨干:部署级验证、终验2、终验6、要求23 交付物 | 安装部署合同、全系统矩阵、上线授权（:82-100），能直接照填。入口不提。 | 只读 |
| `templates/review-a.md` | 接上 | 要求20 独立评审、施工Task、施工START | 评审 A 的检查点（:20-53）：先自己从需求推一遍该有什么，再看候选漏了什么，沿旅程走到截图。比“请审查代码”强得多。没有任何指南提到它。 | 只读 |
| `templates/review-b.md` | 接上 | 要求20 独立评审、施工Task、要求14 审计报告 | 评审 B：授权、并发、迁移、第三方、证据真假（:20-30），发现要带位置和复现。没有任何指南提到它。 | 只读 |
| `templates/ux-acceptance.md` | 接上 | 要求08 全端UI/UX、施工START、骨干:axe | 完成率、键盘、错误恢复等必查项（:12-23），以及“不许用页面数、截图数代替任务完成”（:39-44）。没有任何指南提到它。 | 只读 |
| `templates/ux-decisions.md` | 接上 | 成包步5 UI/UX与Demo、要求09 设计系统和Demo、要求08 全端UI/UX | 先给两个以上真正不同的方向，再记业主选了哪个、为什么（:5-46）。全仓最接近“先看设计再动工”的表。入口不提。 | 只读 |
| `templates/visual-acceptance.md` | 接上 | 要求08 全端UI/UX、要求19 四级验收 | 16 个视觉面逐项写查什么、最少要什么证据（:6-35），含旧截图、错设备等作假。入口不提。 | 只读 |
| `templates/chain.md` | 改 | 要求16 施工机制、要求25 执行纪律、施工START | 写清“连续不等于跳过门禁”（:109-117），每个任务独立提交。但任何失败都暂停问人（:92）。改成只在三种业主专属情形停。 | 只读 |
| `templates/handoff.md` | 改 | 要求22 断点续跑、要求23 交付物 | “接手第一步是验证，不是施工”很好。但 :64 的命令调用已删除脚本，照做会直接报错；身份栏太多。 | 只读 |
| `templates/prd-intake.md` | 改 | 成包步1 对齐真源、要求03 真源对齐 | 资料、角色、范围、未决问题的表可用。:4 的命令已删除。 | 只读 |
| `templates/start.md` | 改 | 施工START、要求16 施工机制 | 目标、首次证明哪条旅程（:10）、测试欠账不得留到发布（:12），这几栏好。但有两处 STOP 边界和时间（:18、:62），要按“接着做下一个”改写。 | 只读 |
| `templates/task-capsule.md` | 改 | 施工Task、要求16 施工机制 | 任务单 171 行，光身份和摘要就占开头一大段（:3-20），能力计划又占 :74-102。AI 会填表而不是干活。留目标、可写范围、行为和负例、验收命令。 | 只读 |
| `templates/acceptance.md` | 并 → `templates/acceptance-plan.md` | 要求21 证据进度 | 验收记录表，断言与实际并排（:14），整体证据级别取最弱的一项（:18），这两条留。其余 16 栏与证据记录重复。 | 只读 |
| `templates/adoption.md` | 撤 | — | 记录“采用哪版规范、哈希多少、谁批准”。项目不需要。失去：规范版本绑定。 | 只读 |
| `templates/package-audit.md` | 撤 | — | 按已删除脚本的模式填的审计记录（:3）；15 问（:11 起）多已在接手检查里。失去：15 问原表。 | 只读 |

### 3.2 `templates/model/`

| 文件 | 去向 | 服务于 | 理由 | 依据 |
|---|---|---|---|---|
| `templates/model/README.md` | 留 | 成包步4 建模 | 说明每份模型表填什么、不适用要写理由（:5）。入口能引到。去掉 COGNITION 一条（:6）。 | 只读 |
| `templates/model/applicability.schema.json` | 留 | 成包步4 建模 | 哪几份模型需要、哪几份不适用及理由，防止空表。 | 只读 |
| `templates/model/components.schema.json` | 留 | 成包步5 UI/UX与Demo、要求09 设计系统和Demo | 组件要写种类、状态、属性和来源。设计系统的最小清单。 | 只读 |
| `templates/model/journeys.schema.json` | 留 | 成包步4 建模、要求10 旅程闭环 | 旅程要有角色、目标、步骤、经过的对象和页面、验收（8 项）。缺“结果对象和终态”，build_plan 会查，应补进来。 | 只读 |
| `templates/model/ledger.schema.json` | 留 | 成包步4 建模、要求06 功能深度 | 账本要写科目、冲正、对账、不变量。有钱的项目必需，AI 常漏冲正。 | 只读 |
| `templates/model/notifications.schema.json` | 留 | 成包步4 建模、要求06 功能深度 | 通知要写触发、同意、退订、去重。AI 常漏退订和去重。 | 只读 |
| `templates/model/objects.schema.json` | 留 | 成包步4 建模、要求06 功能深度 | 业务对象 12 个必填项，含写入归属、状态、消费者、不变量。表头本身就是好问题。注意没有代码加载它，model_check 另写了一份。 | 只读 |
| `templates/model/providers.schema.json` | 留 | 成包步4 建模、要求11 工程合同 | 外部服务要写真实客户端、密钥来源、没密钥时怎样拒绝（11 项）。 | 只读 |
| `templates/model/roles.schema.json` | 留 | 成包步4 建模、要求11 工程合同 | 角色写清能做和不能做。“不能做”直接变成越权负例。 | 只读 |
| `templates/model/tokens.schema.json` | 留 | 成包步5 UI/UX与Demo、要求09 设计系统和Demo | 设计变量加前景背景对比度，model_check 能真算。 | 只读 |
| `templates/model/transactions.schema.json` | 留 | 成包步4 建模、要求06 功能深度、骨干:行为级TDD | 每个事务要写前后状态、回读、幂等、失败情形（13 项）。直接能变成行为测试。 | 只读 |
| `templates/model/pages.schema.json` | 改 | 成包步5 UI/UX与Demo、要求08 全端UI/UX | 每页 31 个必填项：信息优先级、主次操作、空和错误、恢复。内容强，但每页 31 栏会逼人凑字；分成“必写 12 栏”和“按需”。 | 只读 |

### 3.3 `templates/package/EXECUTION/`

| 文件 | 去向 | 服务于 | 理由 | 依据 |
|---|---|---|---|---|
| `templates/package/EXECUTION/DATA_POLICY.json` | 留 | 要求11 工程合同、骨干:部署级验证 | 14 行：运行时禁假数据，没配置就拒绝。默认值就是对的。 | 只读 |
| `templates/package/EXECUTION/DEPLOYMENT_INVENTORY.json` | 留 | 终验1、终验2、终验6、骨干:部署级验证 | 从已部署系统读回的安装、迁移、重启回读、制品号。骨干的部署验证正好要记这些。 | 只读 |
| `templates/package/EXECUTION/DESIGN_BASELINE.md` | 留 | 成包步5 UI/UX与Demo、要求09 设计系统和Demo | 当前实现的截图不能自动成为标准图，先批方向再定基线（:18-24）。直接防“把错的改成对的”。 | 只读 |
| `templates/package/EXECUTION/NA_REGISTER.md` | 留 | 要求05 范围控制 | “不适用”只许用固定理由（:10-26），挡住随手写 N/A。 | 只读 |
| `templates/package/EXECUTION/POLICY.json` | 留 | 要求25 执行纪律 | 受保护路径、禁止动作（真支付、群发、不可逆迁移）、允许的环境。方案的三种停下情形可直接由它判断。 | 只读 |
| `templates/package/EXECUTION/PROVIDER_CONTRACT.json` | 留 | 要求11 工程合同 | 7 行，运行时禁用假服务。 | 只读 |
| `templates/package/EXECUTION/AUTHORIZATION.json` | 改 | 要求25 执行纪律、终验6 | 记业主原话、范围和不许做的事（真支付、不可逆迁移），这有用。预算上限如 70 个任务、21 天（:21 起）会让施工无故停下，删。 | 只读 |
| `templates/package/EXECUTION/EVIDENCE_INDEX.json` | 改 | 要求21 证据进度 | 证据记录（14 个工具读）。改成由工具写入、AI 不手填，指向原始文件。 | 只读 |
| `templates/package/EXECUTION/REVIEW_RECEIPTS.json` | 改 | 要求20 独立评审 | 空样例加规则。实跑证明随手编两份就通过。改成指向评审报告文件。 | 实跑 |
| `templates/package/EXECUTION/RUN_STATE.json` | 改 | 要求22 断点续跑、方案:一份状态 | 现在只有五行，注明自己是 EXECUTION/STATE.json 的视图，而模板里并没有那个文件。改成真正的唯一状态：当前任务、候选、下一步。 | 只读 |
| `templates/package/EXECUTION/STARTS/README.md` | 改 | 施工START | 说明 START 文件放哪。跟新结构改。 | 只读 |
| `templates/package/EXECUTION/STARTS/START-01.md` | 改 | 施工START | START 单样例。跟新的 START 模板一起改。 | 只读 |
| `templates/package/EXECUTION/TASKS.json` | 改 | 成包步7 唯一计划、施工Task | 被读最多的账本（除总测试外 21 个工具）。应由唯一计划承担，只留任务和状态。 | 只读 |
| `templates/package/EXECUTION/TASKS/README.md` | 改 | 施工Task | 说明任务单放哪。跟新结构改。 | 只读 |
| `templates/package/EXECUTION/TASKS/T-S1-001.md` | 改 | 施工Task | 任务单样例。照精简后的任务单重写，给一个填好的真例子。 | 只读 |
| `templates/package/EXECUTION/ACCEPTANCE.json` | 并 → `templates/package/ONEPACK_PLAN.json` | 要求19 四级验收、成包步7 唯一计划 | 验收命令和判据（18 个工具读）。应写在计划的任务下面，不单独成账。 | 只读 |
| `templates/package/EXECUTION/APPLICABILITY.json` | 并 → `references/project-shapes.md` | 成包步0 模式 | 机制适用表的 JSON 版，只有一个工具读。 | 只读 |
| `templates/package/EXECUTION/CHANGE_CONTROL.json` | 并 → `references/change-control.md` | 要求15 精准整改 | 变更账样例，附带严格度档位。随变更控制简化。 | 只读 |
| `templates/package/EXECUTION/COVERAGE.json` | 并 → `templates/package/ONEPACK_PLAN.json` | 要求12 双向追踪 | 需求到任务的对应。和计划里的来源栏重复，还引出两个编译器口径不一。 | 只读 |
| `templates/package/EXECUTION/FACTS/_template.json` | 并 → `templates/package/EXECUTION/EVIDENCE_INDEX.json` | 要求21 证据进度 | 预期、实际、对象、独立回读的字段好，并入证据记录。 | 只读 |
| `templates/package/EXECUTION/HANDOFF.json` | 并 → `templates/package/EXECUTION/RUN_STATE.json` | 要求22 断点续跑 | 机器版交接，内容是状态的副本。 | 只读 |
| `templates/package/EXECUTION/INTEGRATION_GATES.json` | 并 → `templates/package/ONEPACK_PLAN.json` | 施工START | 跨任务集成检查，应写在 START 的收口条件里。 | 只读 |
| `templates/package/EXECUTION/SHAPE.json` | 并 → `references/project-shapes.md` | 成包步0 模式 | 224 行项目形态表。形态判断写一段话即可。 | 只读 |
| `templates/package/EXECUTION/STARTS.json` | 并 → `templates/package/ONEPACK_PLAN.json` | 施工START、成包步7 唯一计划 | 阶段清单（14 个工具读），并入唯一计划。 | 只读 |
| `templates/package/EXECUTION/TEST_OWNERSHIP.json` | 并 → `templates/package/ONEPACK_PLAN.json` | 骨干:行为级TDD | 共享测试只有一个主人，规则好；写在计划的任务里。 | 只读 |
| `templates/package/EXECUTION/UI_CONSTRUCTION_POLICY.json` | 并 → `references/ux-and-prototype.md` | 成包步5 UI/UX与Demo | 组件复用次序有用，写进设计步骤。 | 只读 |
| `templates/package/EXECUTION/UX_CONTRACT.json` | 并 → `references/ux-and-prototype.md` | 成包步5 UI/UX与Demo | 设计来源、基线状态的空表，14 行。 | 只读 |
| `templates/package/EXECUTION/AGENT_PROTOCOL.json` | 撤 | — | 459 行的角色状态机，没有任何工具读它。失去：无。 | 只读 |
| `templates/package/EXECUTION/BLOCKERS.json` | 撤 | — | 阻塞清单。写进唯一状态。规则“阻塞不得降成通过”（:16）并入执行纪律。失去：无。 | 只读 |
| `templates/package/EXECUTION/CAPABILITY_PLAN.json` | 撤 | — | 157 行能力盘点表，没有工具读。失去：Skill 版本和许可记录；能力说明页一行代替。 | 只读 |
| `templates/package/EXECUTION/DELIVERY_HANDOFFS.json` | 撤 | — | 页面、接口、测试的交接状态，与计划和状态重复。失去：无。 | 只读 |
| `templates/package/EXECUTION/DOMAIN_GATE.json` | 撤 | — | 领域包总门的结果。随领域包撤。失去：无。 | 只读 |
| `templates/package/EXECUTION/DOMAIN_REVIEWS.json` | 撤 | — | 领域包评审登记。失去：无。 | 只读 |
| `templates/package/EXECUTION/FACTS/README.md` | 撤 | — | 事实文件夹说明，与证据记录重复。失去：无。 | 只读 |
| `templates/package/EXECUTION/IMPACT_CONTRACT.json` | 撤 | — | 影响面合同的空样例，内容并进修复范围。失去：无。 | 只读 |
| `templates/package/EXECUTION/INPUTS.json` | 撤 | — | 资料登记的又一份，没有工具读。失去：许可和留存字段；写进资料表。 | 只读 |
| `templates/package/EXECUTION/MODE.json` | 撤 | — | 出厂就填好 START_GATED，defaulted 为 true（:16），锁定时间 1970 年（:21）。看起来模式已选完，掩盖了没选。失去：模式记录；写进唯一状态。 | 只读 |
| `templates/package/EXECUTION/OWNERSHIP.json` | 撤 | — | 事实归属账样例。规则并进模型检查。失去：单独一张归属表。 | 只读 |
| `templates/package/EXECUTION/RECEIPTS.json` | 撤 | — | 样例回执直接写着 APPROVED（:15、:30）。照抄就有了两份通过的评审，有害。失去：无。 | 只读 |
| `templates/package/EXECUTION/RELEASE_CASE_BINDINGS.json` | 撤 | — | 没有工具读。好规则有一条：正例、负例、恢复三个结果分开记，不互相推断（:34），写进验收计划。 | 只读 |
| `templates/package/EXECUTION/TRACE_CROSSWALK.json` | 撤 | — | 跨系统编号对照的样例。失去：无。 | 只读 |
| `templates/package/EXECUTION/UX_GATES.json` | 撤 | — | 261 行 G0–G12 空格子，与 V01–V16 验收表重复。失去：逐门状态。 | 只读 |
| `templates/package/EXECUTION/VIEWS.json` | 撤 | — | 生成的视图。失去：无。 | 只读 |
| `templates/package/EXECUTION/WORKSTREAMS.json` | 撤 | — | 任务下的子工作流账。方案用 Unit 代替。失去：无。 | 只读 |

### 3.4 `templates/package/SCHEMAS/`

| 文件 | 去向 | 服务于 | 理由 | 依据 |
|---|---|---|---|---|
| `templates/package/SCHEMAS/build-receipt.schema.json` | 留 | 终验2 | 构建回执格式，工具要留。17 行。 | 只读 |
| `templates/package/SCHEMAS/deployment-contract.schema.json` | 留 | 骨干:部署级验证 | 各环境的部署约定，20 行。 | 只读 |
| `templates/package/SCHEMAS/journal-event.schema.json` | 留 | 方案:一份日志 | 日志事件格式，工具要留。 | 只读 |
| `templates/package/SCHEMAS/journey-registry.schema.json` | 留 | 要求10 旅程闭环 | 旅程登记格式，E2E 按旅程算覆盖时要用。 | 只读 |
| `templates/package/SCHEMAS/runtime-surface.schema.json` | 留 | 骨干:部署级验证 | 活服务核对的声明格式，工具要留。 | 只读 |
| `templates/package/SCHEMAS/test-history.schema.json` | 留 | 骨干:行为级TDD | 测试历史格式，工具要留。 | 只读 |
| `templates/package/SCHEMAS/README.md` | 改 | 要求21 证据进度 | :26 说 audit_package.py 会加载这些 schema；脚本已删，代码里只有一份被加载。改成如实说明。 | 只读 |
| `templates/package/SCHEMAS/acceptance.schema.json` | 改 | 要求17 TDD和测试 | 37 个文件里唯一被代码真加载的（lint_domains.py:889）。跟新验收格式改。 | 只读 |
| `templates/package/SCHEMAS/e2e-binding.schema.json` | 改 | 骨干:Playwright E2E | 任务与 E2E 的绑定格式。随七种归属简化而改。 | 只读 |
| `templates/package/SCHEMAS/evidence.schema.json` | 改 | 要求21 证据进度 | 259 行 48 个字段。必填的九项（候选、命令、退出码、起止时间等）正好够用，其余删。 | 只读 |
| `templates/package/SCHEMAS/prd-derivation.schema.json` | 改 | 成包步3 双轴探索、要求06 功能深度 | 派生义务的格式。去掉对旧索引哈希的强制绑定。 | 只读 |
| `templates/package/SCHEMAS/state.schema.json` | 改 | 方案:一份状态、要求22 断点续跑 | 状态的必填项（当前、下一步合法动作）方向对。让它成为唯一状态的格式并真的加载。 | 只读 |
| `templates/package/SCHEMAS/authorization.schema.json` | 并 → `templates/package/EXECUTION/AUTHORIZATION.json` | 终验6 | 授权格式，强制要预算和计划哈希。随授权表精简。 | 只读 |
| `templates/package/SCHEMAS/execution-fact.schema.json` | 并 → `templates/package/SCHEMAS/evidence.schema.json` | 要求21 证据进度 | “独立回读”等字段好，并入证据格式。 | 只读 |
| `templates/package/SCHEMAS/handoff.schema.json` | 并 → `templates/package/SCHEMAS/state.schema.json` | 要求22 断点续跑 | 只检查它存在不存在（onepack.py:5032），不用来校验。并入状态格式。 | 只读 |
| `templates/package/SCHEMAS/release.schema.json` | 并 → `templates/release.md` | 终验6 | 发布结论格式，与发布模板重复。 | 只读 |
| `templates/package/SCHEMAS/review.schema.json` | 并 → `templates/review-b.md` | 要求14 审计报告、要求20 独立评审 | 发现要有严重度、位置、证据、修法，字段好；并进评审模板，结论不预填。 | 只读 |
| `templates/package/SCHEMAS/source-index.schema.json` | 并 → `templates/package/checks/build_prd_index.py` | 要求03 真源对齐 | 546 行的索引格式。留章节、行号、原文三项，写进工具说明。 | 只读 |
| `templates/package/SCHEMAS/task.schema.json` | 并 → `templates/package/ONEPACK_PLAN.json` | 成包步7 唯一计划 | 一行，只要求三个字段，约束不了什么。并入计划格式。 | 只读 |

### 3.5 `templates/package/` 其余

| 文件 | 去向 | 服务于 | 理由 | 依据 |
|---|---|---|---|---|
| `templates/package/.gitignore` | 留 | 要求23 交付物 | 四行，挡住缓存、证据临时目录和 .env。 | 只读 |
| `templates/package/CLAUDE.md` | 留 | 要求22 断点续跑 | 两行，把 Claude 引到同一份规则。 | 只读 |
| `templates/package/DECISIONS.md` | 留 | 要求05 范围控制、成包步4 建模 | 决定、状态、来源、负责人、怎样验证，一张表。续跑的 AI 靠它不推翻旧决定。补一栏“理由”。 | 只读 |
| `templates/package/MANIFEST.sha256` | 留 | 要求23 交付物 | 生成物，实跑 147 项一致。改动后重新生成，不手改。 | 实跑 |
| `templates/package/checks/expected_steps.json` | 留 | 仓库自检 | 总测试的步骤名单，防止有人悄悄删测试。随总测试缩小而更新。 | 实跑 |
| `templates/package/docs/prd/README.md` | 留 | 要求03 真源对齐 | 说明 PRD 原文放这里。起步要用。 | 只读 |
| `templates/package/evidence/README.md` | 留 | 要求21 证据进度 | 一句话：真证据放这里，包里的 JSON 不算执行证据。说得对。 | 只读 |
| `templates/package/AGENTS.md` | 改 | 要求25 执行纪律、要求22 断点续跑 | 压缩后要重读当前任务，摘要不算（:9），这条留。开工前要读五份状态、选模式、过认知问答（:3、:5、:9），太重；还要写清“不停下来”。 | 只读 |
| `templates/package/CURRENT_SPEC/README.md` | 改 | 成包步6 工程合同、要求11 工程合同 | 工程合同放在哪。位置对，要改成七份合同的清单，并声明必需。 | 只读 |
| `templates/package/ONEPACK_PLAN.json` | 改 | 成包步7 唯一计划 | 唯一计划的样例，应成为唯一编译器的输入。字段按 Unit、Task、START 三级重写。 | 只读 |
| `templates/package/OPEN_QUESTIONS.md` | 改 | 要求05 范围控制、要求25 执行纪律 | 问题、挡住什么、谁来答，一张表。缺“没答案时先按什么做”一栏，照现在的样子会让施工停下等人。 | 只读 |
| `templates/package/README.md` | 改 | 要求23 交付物 | 包的使用步骤。:17 要求每个 START 后停下，:18 把证据和 TDD 检查标成 optional，两处都和骨干相反。 | 只读 |
| `templates/package/SOURCE_OF_TRUTH.md` | 改 | 要求03 真源对齐 | 资料冲突时的先后次序（:3-9）短而有用。:11 说唯一状态是 EXECUTION/STATE.json，与 START_HERE.md:13 不同，要统一。 | 只读 |
| `templates/package/START_HERE.md` | 改 | 要求22 断点续跑、要求21 证据进度 | 唯一的起步页，位置对。:35 把 TDD、评审标成可选，:71 做完就停，要改写成当前位置、下一步、怎样验证。 | 只读 |
| `templates/package/checks/fixtures/README.md` | 改 | 仓库自检 | 说明样例测试测什么，跟着测试改。 | 只读 |
| `templates/package/docs/README.md` | 改 | 要求23 交付物 | 文档目录说明。空占位撤掉后要重写。 | 只读 |
| `templates/package/CONFLICTS.md` | 并 → `templates/prd-intake.md` | 要求03 真源对齐 | 资料冲突表，并入真源对齐表。 | 只读 |
| `templates/package/CURRENT_SPEC/domains/_template/FIX_MAP.json` | 并 → `references/change-control.md` | 要求15 精准整改、要求14 审计报告 | 每条发现对应哪处修改、怎样复验。并进整改记录。 | 只读 |
| `templates/package/CURRENT_SPEC/domains/_template/acceptance.json` | 并 → `templates/acceptance-plan.md` | 要求17 TDD和测试 | 用例的正例、负例、回读格式。并进验收计划。 | 只读 |
| `templates/package/HANDOFF.md` | 并 → `templates/handoff.md` | 要求22 断点续跑 | 包内的空交接页，与 templates/handoff.md 同用途。 | 只读 |
| `templates/package/PACKAGE_MANIFEST.md` | 并 → `templates/package/README.md` | 要求23 交付物 | 包内文件说明；:5 还说唯一状态在旧路径。内容并进 README。 | 只读 |
| `templates/package/STARTS.md` | 并 → `templates/package/START_HERE.md` | 要求21 证据进度 | 从账本生成的阶段一览；写的状态文件路径还是旧的。放进起步页即可。 | 只读 |
| `templates/package/docs/PRD_INTAKE.md` | 并 → `templates/prd-intake.md` | 要求03 真源对齐 | 与 templates/prd-intake.md 逐字节相同（cmp 核过）。留一份。 | 实跑 |
| `templates/package/CURRENT_SPEC/domains/README.md` | 撤 | — | 领域包的九步流程和机器门（:28）。领域包撤后不用。失去：按领域分工的目录约定。 | 只读 |
| `templates/package/PACKAGE_STATUS.json` | 撤 | — | 又一份从状态生成的状态。失去：无，唯一状态代替。 | 只读 |
| `templates/package/scripts/build_manifest.py` | 撤 | — | 转调 checks/build_manifest.py 的壳，理由是和已删除脚本保持一致（:6）。失去：旧命令路径。 | 只读 |


## 4. 没人会走到的好内容

“没人走到”指入口 `SKILL.md` 从不提这份文件，或只在“可选”一节提到。最后一组例外：文件名提到了，但没说哪一步该读哪几行。

| 位置 | 为什么好 |
|---|---|
| `references/verification-shift-left.md:20-27` | 四条规则保证每个阶段都真跑端到端，不拖到预发 |
| `references/verification-shift-left.md:31-45` | “前面只做单测，最后才第一次跑 E2E”的真实症状和修法 |
| `references/project-shapes.md:25-55` | 八种产品形态各要什么产物，一眼可查 |
| `references/project-shapes.md:100-115` | 改了什么，就加哪族测试 |
| `references/project-shapes.md:121-123` | “不适用”只许用这几种理由 |
| `references/domain-mechanisms.md:17-57` | 外部服务等机制的合同字段，含“结果未知” |
| `references/ai-security-nonfunctional.md:8-36` | AI 功能要写哪些合同 |
| `references/ai-security-nonfunctional.md:46-51` | 每个敏感动作要写谁能做、怎样拒绝、怎样留痕 |
| `references/ai-security-nonfunctional.md:59-73` | 按旅程定性能预算 |
| `references/current-spec-contract.md:7-36` | 每种工程合同写什么、何时必需 |
| `references/current-spec-contract.md:118-132` | 合同常见坏样子，如文档和代码各维护一份 |
| `references/evidence-and-execution-engine.md:28-42` | 缺依赖导致的失败不算 RED |
| `references/evidence-and-execution-engine.md:44-62` | 每种证据必须拒绝什么 |
| `references/autonomous-package-completion.md:35-53` | 哪些事可以停下问，哪些不许问 |
| `references/autonomous-package-completion.md:57-66` | 没有答案时默认怎么做，继续往下走 |
| `references/domain-build-review.md:44-53` | 覆盖数要机器重算；编号先冻结再分工 |
| `references/domain-build-review.md:78-91` | 不该拿去烦业主的事 |
| `references/domain-pipeline-discipline.md:71-79` | 多人并行写合同时真踩过的坑 |
| `references/domain-gate-model.md:14-25` | 八类缺陷和典型错误，可直接做审计分类 |
| `references/multi-path-execution.md:15-24` | 四种并行方式各自的前提 |
| `references/scale-and-anti-patterns.md:17-49` | 规模失控的症状和修法 |
| `references/prd-intake.md:84-128` | 几十万字 PRD 怎样分块读而不漏 |
| `references/prd-intake.md:37-47` | PRD 该逐项看的维度 |
| `references/package-audit.md:75-91` | 检查器必须能拒绝的造假样例 |
| `references/framework-research.md:43` | 撤掉修复后，回归测试必须再变红 |
| `references/deployment-and-full-system-verification.md:76-100` | 干净安装的完整约定（只在“可选”） |
| `references/deployment-and-full-system-verification.md:125-145` | 全系统验证矩阵（只在“可选”） |
| `references/deployment-and-full-system-verification.md:159-177` | 部署脚本的约定和上线后检查（只在“可选”） |
| `references/dynamic-plan-and-ownership.md:57-64` | 测试归谁写、别人能不能改（只在“可选”） |
| `references/dynamic-plan-and-ownership.md:86-97` | 哪种风险要加哪种专项评审（只在“可选”） |
| `templates/review-a.md:20-53` | 产品和体验评审的检查点 |
| `templates/review-b.md:20-30` | 工程和安全评审的检查点 |
| `templates/ux-decisions.md:5-46` | 先出不同方向，再记选了哪个 |
| `templates/visual-acceptance.md:6-35` | 16 个视觉面各要什么证据 |
| `templates/ux-acceptance.md:12-23` | 页面要过的必查项 |
| `templates/ux-acceptance.md:39-44` | 不许拿截图数量代替任务完成 |
| `templates/acceptance-plan.md:42-48` | 越权、跨租户等负例清单 |
| `templates/quality-dimensions.md:6-19` | 12 个质量维度，各带可执行断言 |
| `templates/project-truth.md:35-53` | 权限、状态、不变量的表 |
| `templates/onboarding-probe.md:5-31` | 接手仓库时先查什么 |
| `templates/release.md:33-51` | 安装和部署要记的内容 |
| `templates/release.md:82-100` | 上线授权的硬条件 |
| `templates/operations.md:18-27` | 上线冒烟检查表 |
| `templates/chain.md:109-117` | 连续施工不等于跳过检查 |
| `templates/package/EXECUTION/DESIGN_BASELINE.md:18-24` | 现有截图不能自动变成标准图 |
| `templates/package/checks/team_audit.py:534-592` | 九个审计角色的真提问，只在代码里 |
| `templates/package/checks/quality_rules.py:141-195` | 什么影响必须配什么测试，只在代码里 |
| `references/spec.md:60-64` | 双轴探索的做法。以下各行：入口只说“按章节读” |
| `references/spec.md:178` | 旅程和设计决定要记哪些字段 |
| `references/spec.md:188-196` | 方向要真不同；选定后不许施工中变样 |
| `references/spec.md:234-239` | 四层信息披露，价格和退款不许藏 |
| `references/spec.md:249` | 一个设计决定怎样变成测试的完整例子 |
| `references/spec.md:253-255` | 表单逐字段约定和付款“未知”状态 |
| `references/spec.md:343-345` | 两路结果怎样标来源；新项目何时补反向扫描 |
| `references/spec.md:452` | 候选版本到底怎样才算同一个 |
| `references/spec.md:466-470` | 两份评审各自必须拒绝的情形 |
| `references/spec.md:484-490` | START 何时可以复用已有证据，何时必须重跑 |
| `references/spec.md:564-570` | 五种 E2E 各证明什么、不能推出什么 |
| `references/spec.md:576-585` | 按业务风险列的负例和恢复用例 |
| `references/spec.md:597` | 结算和复杂表单专项 |
| `references/spec.md:683-685` | 检查器要主动试的造假输入 |
| `references/spec.md:736-740` | 全新环境，重启后再查同一个对象 |
| `references/spec.md:752-754` | 迁移、备份和回滚演练 |
| `references/spec.md:758-764` | 预发全量和独立候选版 |
| `references/spec.md:768-780` | 发布清单和上线后冒烟 |
| `references/spec.md:786-792` | 不同产品最后要证明什么 |

## 5. 互相矛盾的规则

| # | 一边 | 另一边 | 矛盾在哪 |
|---:|---|---|---|
| 1 | `SKILL.md:31`、`SKILL.md:93`、`SKILL.md:120` | `SKILL.md:26`、`references/semantic-planning.md:10-15` | 施工验证是可选，还是 TDD 不可选 |
| 2 | `templates/package/START_HERE.md:35`、`templates/package/README.md:18` | `references/quality-and-visual.md:72` | 证据和 TDD 检查可选，还是有网页就必做 |
| 3 | `references/tooling-portfolio.md:23-24` | `references/quality-and-visual.md:72` | Playwright 和 axe 是可选工具，还是必需 |
| 4 | `SKILL.md:71`、`references/package-model.md:315`、`templates/package/START_HERE.md:71` | `SKILL.md:10`、`SKILL.md:200-202`、`templates/chain.md:61` | 每个 START 后停下，还是一路跑完 |
| 5 | `templates/chain.md:92` | `references/autonomous-package-completion.md:35-53` | 条件不全就暂停问人，还是只有白名单的事才问 |
| 6 | `references/execution-contract.md:39` | `SKILL.md:223`、`references/spec.md:476`、`templates/chain.md:114` | 一个 START 一次提交，还是每任务一次 |
| 7 | `templates/package/START_HERE.md:11`、`templates/package/checks/build_views.py:6` | `templates/package/SOURCE_OF_TRUTH.md:11`、`templates/package/STARTS.md:3` | 唯一状态在 `state/` 还是 `EXECUTION/` |
| 8 | `references/scale-and-anti-patterns.md:27` | `references/package-model.md:301` | 只有一个状态源，还是三层状态 |
| 9 | `references/prd-intake.md:90`、`references/prd-derivation.md:38` | `references/source-bundle.md:3-5`、`SKILL.md:25` | PRD 索引写成 `PRD_INDEX.json`，还是只在内存派生；`prd-intake.md` 的 90 与 147 行自己也相反 |
| 10 | `references/mode-router.md:59` | `references/mode-router.md:63-66`、`templates/package/AGENTS.md:5` | 单人默认 DEMO，还是不确定就最严 |
| 11 | `templates/package/checks/mode_route.py:45` | `references/mode-router.md:63` | 工具把缺的数当 0 选最松；文档要求最严（实跑证实） |
| 12 | `SKILL.md:22` | `references/prd-to-package-runbook.md:17-29` | 模式不可跳过，但操作顺序里没有这一步 |
| 13 | `references/package-model.md:226` | `references/current-spec-contract.md:83-98`、`references/package-contract.md:33` | 工程合同可省，还是没有就不能开工 |
| 14 | `references/e2e-and-deployment-model.md:82` | `references/package-model.md:54` | 出包时浏览器配置必须是真文件，还是包阶段不要代码和测试 |
| 15 | `references/semantic-planning.md:185-186`、`references/discovery-delta-evidence.md:52` | `references/semantic-planning.md:222-224`、`references/anti-mechanical-construction.md:80-81` | 不按条数切，还是超过 120 或 60 条就要切 |
| 16 | `references/project-shapes.md:81` | `references/scale-and-anti-patterns.md:7-8`、`references/package-contract.md:233` | 6–10 个 START、40–80 个任务，还是 3–10、20–80 |
| 17 | `references/discovery-delta-evidence.md:19-21` | `references/spec.md:345` | 必须有系统侧发现，还是新项目允许先缺 |
| 18 | `SKILL.md:103`、`SKILL.md:292`、`references/migration-v6.md:9` | `SKILL.md:261-264`、`references/spec-to-skill.md:25` | 旧包只读不迁移，还是给出迁移步骤 |
| 19 | `references/spec-to-skill.md:43` | `references/spec.md:474-490` | 施工检查不许进门禁，还是没过就不能提交和收口；也与业主的主干相反 |
| 20 | `templates/prd-intake.md:4`、`templates/handoff.md:64`、`templates/package/SCHEMAS/README.md:26` | `references/execution-contract.md:304`、`references/package-contract.md:226` | 叫人运行 `audit_package.py`，它已被删除 |
| 21 | `references/domain-build-review.md:99`、`references/autonomous-package-completion.md:24-33`、`references/execution-contract.md:300` | `references/execution-contract.md:304` | 用 `--mode` 当通过条件，而这些模式已不存在 |
| 22 | `references/package-audit.md:71` | `templates/package/checks/fixtures/README.md:5` | 自带 19 个负例，还是已删掉（实跑是 8 个） |
| 23 | `templates/package/EXECUTION/RECEIPTS.json:15`、`templates/package/CURRENT_SPEC/domains/_template/REVIEW_A.json:16` | `references/semantic-planning.md:187` | 样例预填通过，还是编写者不得批准自己 |

## 6. 业主要求的 26 条，旧版哪份最能用

| 条 | 最能用的旧文件 | 够不够 |
|---|---|---|
| 01 总目标 | `references/project-shapes.md` | 只管按形态裁剪；规划、审计、整改几种进入方式没有 |
| 02 专业团队 | `references/team-audit.md`，提问在 `templates/package/checks/team_audit.py:534-592` | 审计期够；规划期没有团队 |
| 03 真源对齐 | `references/prd-intake.md`，次序在 `templates/package/SOURCE_OF_TRUTH.md:3-9` | 分块读和冲突够；索引工具要改 |
| 04 双轴探索 | `references/spec.md:58-64`、`references/spec.md:343-345` | 方法有，步骤和产出物没有 |
| 05 范围控制 | `references/spec.md:387` | 有四种去处，没有业主说的六类 |
| 06 功能深度 | `references/prd-derivation.md`、`references/domain-mechanisms.md` | 部分；没有逐项功能的固定问题 |
| 07 完整 PRD | 没有 | 只收 PRD，不写 PRD；字段可借 `references/prd-derivation.md:67-80` |
| 08 全端 UI/UX | `references/spec.md:216-255`、`templates/model/pages.schema.json` | 内容强，没有产出步骤 |
| 09 设计系统和 Demo | `templates/ux-decisions.md`、`templates/package/EXECUTION/DESIGN_BASELINE.md` | 选方向和基线有；Demo 没有 |
| 10 旅程闭环 | `references/semantic-planning.md:78-85`、`templates/package/checks/build_plan.py:189-427` | 够，要去掉多余账本 |
| 11 工程合同 | `references/current-spec-contract.md` | 清单够；被别处写成可省 |
| 12 双向追踪 | `templates/package/checks/build_plan.py` | 到任务和用例；没到控件和库表 |
| 13 独立审计 | `templates/package/checks/team_audit.py:534-592` | 提问够；没有从需求重新推一遍 |
| 14 审计报告 | `templates/review-b.md`、`references/domain-gate-model.md:14-25` | 有分类和字段，格式没统一 |
| 15 精准整改 | `references/change-control.md:219-248` | 修复范围够，流程太重 |
| 16 施工机制 | `references/semantic-planning.md`、`templates/chain.md:109-117` | 缺 Unit 一级，且做完会停 |
| 17 TDD 和测试 | `references/tdd-behavior.md`、`references/a11y-automation.md`、`references/project-shapes.md:100-115` | 规则够；被写成可选 |
| 18 专业 Skills | `references/professional-capability-plan.md` | 有思路，表太重，没有代码读它 |
| 19 四级验收 | `references/verification-shift-left.md`、`references/spec.md:564-570` | 任务、阶段、系统有；第四级要补 |
| 20 独立评审 | `templates/review-a.md`、`templates/review-b.md`、`references/spec.md:466-470` | 检查点够；独立性现在能造假 |
| 21 证据进度 | `references/evidence-and-execution-engine.md`、`templates/package/checks/host_evidence.py` | 够，要修误判，合并账本 |
| 22 断点续跑 | `templates/package/checks/execution_journal.py`、`templates/onboarding-probe.md` | 够，要给日志加锁 |
| 23 交付物 | `templates/package/checks/export_package.py`、`templates/release.md` | 能打包；给人看的文档层是空占位 |
| 24 全系统终审 | 没有单独一份 | 材料在 `references/deployment-and-full-system-verification.md:125-145`、`references/spec.md:758-764` |
| 25、26 执行纪律 | `references/autonomous-package-completion.md:35-66`、`templates/package/EXECUTION/POLICY.json` | 够，白名单要收成三条 |

## 7. 实跑过什么，没跑什么

全部在断网容器里、仓库外的副本上做。

| 做了什么 | 结果 |
|---|---|
| `verify_skill.py`，有浏览器 | 533 步过 532 步，退出码 1。没过的是 `parallel:tdd-lifecycle`；原因没有查 |
| `verify_skill.py`，没有浏览器 | 在 `templates/package/checks/verify_skill.py:7166` 崩溃，没有报“缺环境” |
| `run_fixtures.py` 和四个 `test_*.py` | 8/8；四个全过 |
| 19 个工具的 `--self-test` | 全过 |
| `verify_spec_coverage --strict`、`skill_lint`、`build_manifest --check`、`build_release` | 全过；打包 305 个文件 |
| axe 扫描：普通页、严格 CSP 页、弹窗状态、只写状态名 | 普通页和弹窗成功；CSP 失败；只写状态名被拒 |
| `.mjs` 版：普通页、严格 CSP 页 | 结果与 `.py` 相同 |
| 第 0 节表里的各项误判 | 逐项复现 |
| 伪造两份评审 | `review_check --strict` 给 PASS |

**没跑（NOT_RUN）**：表里标“只读”的都没单独跑。`release_check`、`runtime_surface_check`、完整导出 zip、`team_audit`、整条出包流程没有由我直接跑，其中一些被总测试间接带过。没有拿真实产品验证过任何一件。Mac 上没跑。
