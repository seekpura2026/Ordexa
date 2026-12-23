# 规模纪律与反模式

## 1. 规模预算（软约束）

| 项 | 建议 |
|---|---|
| START | 3–10，按业务能力簇和真实依赖决定 |
| Task | 20–80，每 START 3–8 个 |
| Must | 40–150（按 PRD 真实规模调整） |
| 验收套件 | 8–10 个核心套件，按启用能力增加 live 套件 |
| 集成门禁 | 20–40 |
| 每 Task 工作对象 | 1–4 |
| 单 Task 依赖 | DAG，不强制单链 |

这些是软预算，不是形态模板。纯 CLI/库可能 3–5 个 START，纯前端 4–6 个，数据/IoT 5–8 个。规模与质量分开判断；规模扩大不产生完成度。

## 2. 规模反模式

| 反模式 | 症状 | 修复 |
|---|---|---|
| 规模膨胀 | START/Task/API 数量很大，首个可运行纵切被推后 | 先做最小纵切；START 按业务能力簇切 |
| 占位当实现 | adapter-only / `_example_only` / 占位 CLI 被写成已实现 | 状态轴拆 `engine_code / adapter_code / agent_connected / product_code`；占位标 `NOT_CONFIGURED` |
| 静态审计当产品验收 | 结构校验 PASS 被写成“验收通过” | 审计输出 `STATIC`；产品门禁需真实 JUnit/浏览器/DB/Oracle |
| Mock Agent 当自动化 | 调度器测试/模拟 Agent 被写成“多 Agent 已运行” | `engine_tests` 与 `product_tests` 分账；Mock 显式标记 |
| 状态字符串堆叠 | 一个字段塞入多轴含义 | 每轴固定枚举；一个字段一个结论 |
| 多套版本号 | 包/合同/Task 各自版本漂移 | 一个 `contract_version` + `lineage[]` |
| 多状态源 | 多个文件各自声明当前状态 | `STATE.json` 唯一；其余视图标 `generated_from` |
| 绝对路径指针 | 包移动后找不到规范 | 只读快照 + digest 或 resolver + 离线回退 |
| 规格覆盖当产品完成 | API/CTA 计数被当完成 | `COVERAGE.json` 用证据 ID；`UNCOVERED` 不算 PASS |
| 文档当可变状态 | 文档写 ACTIVE，链写 PAUSED | 文档只做视图；状态冲突 STOP |
| 全栈偏置 | 纯前端 PRD 被强塞 API/DB | `SHAPE.json` 逐项 R/C/N；无后端写 mock_contract + SIMULATED |
| Web 测试偏置 | 纯 API/CLI 被要求 axe/键盘/视觉 | 按形态选测试族；调用者 E2E/CLI 合同/设备矩阵/实机 |
| 硬编码 Skill | 模板写死某 Skill/组件库名 | 运行时发现宿主能力；`CAPABILITY_PLAN` 记录候选与调用 |
| 原型当成品 | HTML/Figma 可点通就写“页面完成” | 真实 handler/API/DB + E2E + Oracle；原型只是输入 |
| 截图当基线 | 当前实现截图/外部截图直接做视觉黄金基线 | 先批方向 G1 + Review A；基线来自同候选真实截图 |
| 设计稿当业务真源 | 设计稿画了价格/流程/权限就照做 | PRD/确认业务优先；缺口写 CONFLICTS |
| 晚期大爆炸验证 | 前面只做单元/合同，Staging 才第一次全量 E2E | Task 做 focused E2E；START 闭合集成；Staging/RC 只复验 |

## 3. 执行纪律反模式

| 反模式 | 修复 |
|---|---|
| 单 START 强制单链 | 用能力簇 DAG；依赖按业务/集成边界 |
| 自动套件替代 A/B/UX | 自动套件与独立 A/B、专业 UX/视觉审查分账 |
| 设计意图当设计基线 | 先批准方向，再用同候选真实截图建基线 |
| 引擎测试当产品验收 | 审计输出 `STATIC`；产品门禁需真实 Runner/浏览器/DB/Oracle |
| 占位配置当已接入 | 占位标 `NOT_CONFIGURED`；未接入时 `NOT_RUN` |
| 无原型/Token/组件/状态/内容产物 | 按 `ux-and-prototype` 提取 routes/components/tokens/states/content/prototype_refs |
| 无 Skill/组件采用账本 | 按 `professional-capability-plan` 记录发现/调用/产物/运行证据 |

## 4. 验证分层

| 层 | 放在哪 | 内容 |
|---|---|---|
| Task-focused | 每个 Task 的 `quality_selection` / `formal_test_plan` | UI E2E/axe/键盘/几何/视觉、API 合同、DB、事件、AI 等最小纵切 |
| START-integrated | 每个 START 的 `integration_journeys` / `required_stage_tests` | 本能力簇组合行为；复用同一候选的 Task 证据；必要时阶段 A/B |
| System / Release | 独立晚期 START/Task，或 `system_gates` | Fresh local/remote、Staging full E2E、独立 RC、Production smoke、迁移/恢复、跨域/安全/可观测 |

发布阶段化规则：

- 发布 START 独立授权、独立 Release 门禁，不并入普通连续链。
- 阶段按形态和风险决定；静态前端可能只有构建/CDN/Smoke，CLI 是 registry/安装，移动是商店/签名/升级，AI 是模型/索引/回滚，数据是回填/对账，IoT 是 OTA/实机。
- 每阶段有证据、环境指纹、失败恢复和独立 Reviewer；不能把 Task DONE 当 Release GO。
- 早期 Task 仍有 focused 验证；Staging/RC 做聚合复验与独立复核。

## 5. 升级为工程包的条件

1. Bootstrap 落地：依赖锁、启动命令、健康探针、DB 基线 → `SKELETON_RUNNING`。
2. 第一条真实纵切：产品源码 + 真实测试 + 真实证据。
3. 真实 Task/START 执行：至少一个 Task 与 START 完成 TDD、独立 Review、Commit。
4. 需求级覆盖：`source_id → task_id → case_id → evidence_id` 每行有真实证据。
5. 真实部署清单：从运行环境导出；只对已启用能力跑 live 套件。
6. 采用/授权/CHAIN-PLAN/handoff/release 记录齐全。

规格包可以完整，但 `SPEC_PACK` 不等于 `SKELETON_RUNNING` 或 `PACKAGE_DELIVERED`。
