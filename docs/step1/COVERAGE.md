# 总规范 26 条，各自落在哪

“谁来保证”：**工具**会拦；**评审**由另一个会话查；**说明**只靠照做。路径省略 `guides/`，`plan/3` 指 `guides/plan/3-spec.md`，`build/1` 指 `guides/build/1-task.md`。

| 条 | 要求（概括） | 落在哪 | 谁来保证 |
|---|---|---|---|
| 01 | 规划、施工、审计、整改都能进 | 这个 skill 只管出包；施工、评审、整改的说明在包里：`build/1` 到 `build/7`。没有包的审计和整改不管 | 说明 |
| 01 | 一套规格、一份计划、一条能关闭和续跑的主线 | `SKILL.md`“不能破的规矩”4；`plan/7`；`templates/START.md` | 工具 |
| 02 | 按项目组织各专业视角 | `roles/product-explorer.md`（用户、经营、客服、财务）、`tech-explorer.md`（数据、安全、测试、运维）；`plan/3` 第 7、8 点 | 说明 |
| 02 | 独立复审；只有一个会话时如实标明 | `SKILL.md`“把活交给另一个会话”；`DECISIONS.md` 的“做法说明” | 评审 |
| 03 | 读全资料，建基线，看代码真实状态 | `plan/1` 第 1、2、7 点 | 工具查出处，其余说明 |
| 03 | 冲突裁决，按最新决定 | `plan/1` 第 5 点 | 评审 |
| 03 | 正式规格里不混历史 | `plan/3`“只写现在成立的内容” | 评审 |
| 04.1 | 业务独立探索 | `roles/product-explorer.md` | 说明；隔离靠分开的目录 |
| 04.2 | 技术独立探索，查官方资料 | `roles/tech-explorer.md` | 同上 |
| 04.3 | 双轴交叉核销 | `plan/2` 第 4 点；`compare.json` | 工具查去处，内容靠说明 |
| 05 | 六类归属，范围单独管 | `plan/2` 第 5、7 点 | 工具查归类 |
| 05 | 允许建议合并、重做、换技术，要论证 | `plan/2` 第 8 点；`product-explorer.md` 第 7 点；`tech-explorer.md` 第 4 点 | 说明 |
| 06 | 每项功能写清对象、条件、处理、权限、异常、下游 | `plan/3` 第 3 点 | 评审 |
| 06 | 专业方法、样例、评价标准 | `plan/3` 第 7 点；行为见 `plan/7` 第 1 节末 | 评审 |
| 06 | AI 能力的机制、成本、失败 | `plan/3` 第 8 点；`tech-explorer.md` | 评审 |
| 07 | 完整、独立、能直接用的规格 | `plan/3`；`templates/spec.md` | 工具查编号，评审查内容 |
| 07 | 商业模式、经营规则 | `plan/3` 第 1、6 点；`plan/4` 第 7 点（钱） | 评审 |
| 08.1 | 各端、各角色 | `plan/1`“面”；`surfaces.json`；`plan/5` 第 1 节；没有屏幕的 `plan/5b`，小程序 `plan/5c` | 工具查六件事写全，其余说明 |
| 08.2 | 从动作推页面 | `plan/5` 第 1 节；`design/system.md` 页面总表 | 评审 |
| 08.3 | 逐页、逐字段、逐动作 | `plan/5` 第 4 节；`templates/each/page.md` | 工具查表头，评审查正文 |
| 08.4 | 真会出现的全部状态 | `plan/5` 第 4 节，每页一样的在 `system.md`；每个状态都有行为走到、查无障碍（`plan/7`） | 工具 |
| 08.5 | 正反核对 | `plan/5` 第 6 节；`plan/6` 第 5 点 | 工具查断链，评审查意思 |
| 09 | 方向、视觉语言、设计变量、组件 | `plan/5d`（招牌、颜色、字、动效）、`roles/designer.md`；`plan/5` 第 2 节；`templates/design/` | 评审：`reviewer-look.md` 的“看样板”和第 10 项 |
| 09 | 框架、组件库、设计系统之间的实现关系 | `plan/5` 第 2 节：先定库，再写“用库里哪个、从哪导入、和默认不同在哪”和变量名 | 说明，工程评审查第二套 |
| 09 | 参考、视觉探索、负责人认可 | `plan/5d` 第 3 节（看同类、三个主意）；`plan/5` 第 3 节（点头才成包；有完整原型的发一次） | 说明；点没点头 `pack` 会看那条决定的 `answer` |
| 09 | 图表、动效 | 很薄：图表在 `plan/5` 第 4 节一句，动效在 `plan/5d` 第 4 节 | 说明 |
| 09 | 能点的 Demo，标明演示数据 | `plan/5` 第 5 节；`templates/demo/index.html` | 评审 |
| 10 | 从起因到恢复的整条旅程 | `plan/4` 第 6 点；`build/3`“收口一块业务” | 工具跑旅程，评审查意思 |
| 10 | 正常、反向、异常、极端推演 | `roles/package-auditor.md`“审模型时” | 评审 |
| 11 | 架构、库表、接口、事务、安全、配置、运维、迁移 | `plan/6`，没有服务的 `plan/6a`，有服务、有登录的 `plan/6b`；`templates/design/architecture.md` | 工具查接口和表的归属，评审查内容 |
| 11 | 方案要比较、要能落地 | `tech-explorer.md` 第 4 点；`plan/6` 第 1 点；`decisions.json` 的 `alternative` | 评审 |
| 12 | 需求到证据双向追踪 | 各 JSON 的编号；页面和任务的表头；测试标题里的编号 | 工具 |
| 12 | 追踪到真实代码、共用能力 | `plan/6` 第 2 点和 `architecture.md` 的“共用的”；`build/3`“收口一块业务”第 3 点；`final-auditor.md` 第 5 点 | 评审 |
| 13.1 | 正向重推审计 | `package-auditor.md`“先自己推”；`final-auditor.md` 第 1、2 点 | 评审 |
| 13.2 | 反向质询 | `package-auditor.md`；`final-auditor.md` 第 4 点 | 评审 |
| 13.3 | 隐藏缺陷 | `reviewer-engineering.md` 的表；`final-auditor.md` 第 3、4、6 点 | 评审 |
| 13.4 | 分清“写了、设计了、实现了、能跑、验过、外部验过” | `surfaces.json` 的 `not_run`；`build/4`“交付说明” | 说明 |
| 14 | 发现的写法，验过和没查的都列 | 各评审话术的“交回”；`RESULT.json` | 工具查位置和动手记录 |
| 14 | 同一根因集中修 | `build/2`“处理发现”；`build/5` | 说明 |
| 15 | 基线、复现、修、复验、对照 | `build/6`“重开一张卡” | 工具 |
| 15 | 不重复改已修好的，不乱加限制 | `build/6`“重开一张卡” | 说明 |
| 16 | START、Unit、Task、Behavior，纵切 | `plan/7` 第 2 节 | 工具查结构，评审查切法 |
| 16 | 任务卡的内容；唯一下一步；不反复确认 | `templates/each/task.md`；`next`；`SKILL.md` 四种停下的情况 | 工具 |
| 17 | 先失败、再通过、整理 | `build/1` | 工具 |
| 17 | 各种测试按需要做 | `plan/7` 第 1 节的表；`plan/6` 第 7 点（别的端）；`build/0` 的测试配置 | 工具查接口、页面、旅程；其余评审 |
| 17 | 断言有效 | `build/1`“先失败”；`reviewer-engineering.md`（弄坏代码看会不会红） | 评审 |
| 18 | 按需要用专业 Skill，遵守架构和设计系统 | `plan/7` 第 4 节（卡里点名）；`build/1`“整理”。定设计时用不用，没写 | 说明 |
| 19 | 四级验收 | 行为 `build/1`；块和阶段 `build/3`；发布 `build/4` | 工具 |
| 19 | 模拟、真外部、人工、生产分开记 | `build/4`“交付说明”的表 | 说明 |
| 20、25 | 不同视角的独立评审，修完再评；不重复审计 | 按 Unit 评：`build/2`、`plan/7` 第 2 节；`reviewer-product.md`、`reviewer-engineering.md` | 工具查记录 |
| 20 | 结果和提交绑定，说完成前先运行 | `done`、`verify`；`build/4` | 工具 |
| 21 | 证据可复核，进度来自事实 | `construction/`；`status`；`SKILL.md` 规矩 4、5 | 工具 |
| 22 | 断点续跑，重开已关的卡 | `next`；`templates/START.md`；`build/6`“重开一张卡” | 工具 |
| 23 | 交付物齐，解开再验 | `plan/8`；`build/4`“交付说明” | 工具 |
| 23 | 历史和废案不进包 | `plan/3`；`pack` 只导出 `package/` | 工具 |
| 24 | 全系统终审，发现的整改后重验 | `build/5`；`roles/final-auditor.md` | 评审，工具查记录 |
| 25 | 执行纪律 | `SKILL.md`“不能破的规矩”“只有四种情况停下来”；`START.md` | 说明 |
| 26 | 以真实产品和验收为准 | `build/4`；`final-auditor.md`；`SKILL.md`“工具证明不了什么” | 评审 |
