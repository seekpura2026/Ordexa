# 多路施工、子 Agent 与动态专业能力（规范 02.3 / 02.6 / 04.2 / 04.6 / 05.4）

> 目的：允许“一个 Task 跨前端/后端/数据/测试多个文件或 Agent”，允许只读探索并行，允许独立 Task 并行；但**不产生第二套计划、账本、审查、提交或状态**。
> 规范原文仍是权威；本文件只把“多路”落成可执行合同。

## 0. 先分清四个词

| 概念 | 定义 | 边界 |
|---|---|---|
| 多 Agent | 多个专业角色/子 Agent，可顺序或并行 | 写者数、独立双审需单独证明 |
| 多写者 | 同时写同一候选/共享资源的执行体 | 按并发写者计数；只读 Reviewer 不计入 |
| 多路 workstream | 一个 Task 内按文件/层/专业拆出的可独立返回的工作流 | 仍属同一 Task，不拆成多个“假 Task” |
| 双 Review | 两次独立审查调用/上下文，同一冻结候选 | 审查范围与角色标签单独记录 |

## 1. 允许的四种模式

| 模式 | 是否写候选 | 前置条件 | 典型用途 |
|---|---|---|---|
| `PARALLEL_RECON` | 否 | 只读；输出提案/证据/风险，不写主工程 | 多路代码检索、UX 研究、API/DB 影响分析、测试设计 |
| `TASK_PARALLEL` | 是，各自 worktree | 独立 Task、独立 worktree、写集不相交、独立 DB namespace/测试资源/端口/日志；Commit/合并在协调器串行 | 两个无依赖的纵切 Task 同时施工 |
| `TASK_WORKSTREAMS` | 是，同一 Task 内 | 文件独占认领 + 七类隔离（文件/工作树、Git index、DB namespace、测试资源、端口、会话/租约、日志）；一个集成 owner | 结算 Task 内前端表单、后端订单、E2E 三条工作流 |
| `REVIEW_PARALLEL` | 否 | A/B 只读同一冻结候选；审查窗口主 Agent 暂停写 | Task/START 双审；顺序执行也有效 |

无法证明隔离 → `SINGLE_WRITER_FALLBACK`：一个写者，其他 Agent 只读。**不得把并行 Agent 数量当性能收益。**

`TASK_PARALLEL` 自 v5.24.0 由 `run group-open|group-import|group-integrate|group-verify|group-close` 实现：worker 在独立 worktree 冻结并导出，协调器按声明顺序串行重放为线性提交；命令、账本与准入见 `execution-contract.md` 的 v5.24.0 节。

## 2. 不允许的模式

- 每个子 Agent 自己维护一份计划、`STATE`、账本、审查或 Commit；
- 子 Agent 自行批准自己的产物，或代替 A/B 写审查结论；
- 多个写者同时改同一文件/同一候选，却只靠“Coordinator claim”；
- 以“前端 Task / 后端 Task / 测试 Task”虚拆一个本来不可独立验收的结果；
- 为凑并行增加 Review Panel、二次预审、固定多轮审稿；
- 子 Agent 自行安装 Skill、改授权、改计划、改保护路径；
- 把只读研究的结论直接写成实现完成；
- 跨主机用普通 JSON 文件冒充分布式锁/CAS。

## 3. Workstream 合同

`EXECUTION/WORKSTREAMS.json` 可选；只要出现多路写或一个 Task 分派多个子 Agent，就必须有。

| 字段 | 说明 |
|---|---|
| `workstream_id / parent_task_id` | 唯一 ID；父 Task 必须存在且仍是一个可观察结果 |
| `kind` | `RECON / IMPLEMENTATION / TEST / REVIEW / INTEGRATION` |
| `objective` | 一个可返回的具体结果，不是“帮忙看看” |
| `owner_role / owner_context_ref` | 专业角色与真实执行上下文；不是固定 Agent 数量 |
| `write_scope / read_scope / file_claims` | 写集必须落在父 Task 的 `write_scopes` 内；文件认领唯一 |
| `depends_on / base_tree` | 依赖与起始树；并行写必须基于同一冻结基线或明确分叉 |
| `isolation_ref` | 宿主真实隔离证据：worktree、文件锁、DB namespace、端口、日志等 |
| `capability_plan_ref` | 本工作流的动态 Skill/工具采用与调用记录 |
| `acceptance_ids / expected_artifact` | 返回什么、如何验、绑定哪个 case |
| `status` | `PLANNED / READY / RUNNING / RETURNED / INTEGRATED / REJECTED / BLOCKED` |
| `returned_evidence_refs / integration_owner` | 真实回传证据与唯一集成者 |

协调器职责：分派 → 冻结基线 → 收齐回传 → 解决冲突 → 集成 → 在最终候选上重跑受影响测试 → 一组 A/B → 最后一次 Commit。**子 Agent 的返回是输入，不是 DONE。**

## 4. 动态专业能力：Task/Workstream 级调用

规范 02.3 的采用链对**所有资源类型**生效，不限于前端：

`缺口 → 已有能力 → 候选 → 许可/安全/版本评估 → 选择/拒绝 → 最小读取/安装 → 真实调用 → 融合产物 → 运行验证 → 留用/淘汰`

| 工作流 | 典型缺口 | 可调用能力 | 不能证明 |
|---|---|---|---|
| 前端/UI | 信息层级、表单摩擦、组件、tokens、a11y | UI Skill、交互参考、组件库、设计系统、Playwright/axe | 装了 Skill/组件 ≠ 页面正确 |
| 后端/API | 合同、授权、事务、幂等、迁移 | OpenAPI 工具、property-based、Testcontainers、迁移工具 | Schema/单元测试 ≠ 真实 DB/权限后置 |
| 数据 | 质量、对账、回填、血缘 | 数据质量/对账/迁移工具 | 行数相等 ≠ 业务正确 |
| AI | 结构、事实、工具权限、成本 | eval/red-team/trace 工具 | 调用模型 ≠ 业务正确 |
| 设备/IoT | 协议、固件、实机 | 设备矩阵/HIL/抓包 | 模拟器 ≠ 实机 |
| 测试/发布 | E2E、性能、供应链、部署 | 浏览器/压测/SBOM/签名/部署工具 | 本地参考 ≠ 目标环境 LIVE |

每个 workstream 记录 `problem_id → candidate/source+version → actual_invocation → artifact → run_case/evidence → review`。`SELECTED / INSTALLED / READ` 都不是 `ADOPTED`；`VERIFIED_IN_RUNTIME` 必须有当前候选的真实运行证据。

**前端示例**：结算表单工作流先识别字段负担/错误焦点/费用披露缺口；检索并读取一个 UI Skill 或交互参考；适配项目框架/tokens/SSR/状态/a11y；把 Demo 替换为真实 handler/API；在父 Task 的 Playwright + axe + 后端 Oracle 中验证；Review A 看真实截图。Skill 的存在、调用成功、页面好看是三个不同结论。

**非前端同理**：API 工作流可调用 contract/property-based 工具；数据工作流可调用对账工具；AI 工作流可调用 eval 工具；设备工作流可调用实机工具。不能因为“不是前端”就跳过采用链，也不能因为“是前端”就强制安装某个 UI Skill。

## 5. 与 Superpowers / 34 项机制的关系

- `M01 Superpowers` 是 `METHOD_ADOPTED`：吸收真 TDD、plan review、系统化 debug、隔离 worktree、独立 review、完成前验证、有效 ledger 的**原则**；明确**不新增第二套 Commit/Review 流程**。
- `M06 SuperSpec`、`M07 Super-Spec` 是 `REFERENCE_ONLY`：不引入第二套组合工作流，不做 Review Panel  proliferation。
- `M02 OpenSpec`、`M05 GSD`、`M10 Aider Repo Map`、`M13 LangGraph` 是 `PATTERN_TO_VALIDATE`：可在目标项目实现同类机制，但本地原型/静态 import 图不等于完整业务图，也不等于已集成这些项目。
- 其中 19 项是 `OPTIONAL_PROVIDER`：只有风险分析选中、实际安装/调用并验收后才算采用；另有 7 项 `METHOD_ADOPTED`、4 项 `PATTERN_TO_VALIDATE`、4 项 `REFERENCE_ONLY`。`REFERENCE_ONLY` 不影响 Task/START 权威。
- **34 项不是依赖清单，不是“已安装 34 项”**；`METHOD_ADOPTED` 只表示原则进入规范。

## 6. 集成与审查

- 每个 workstream 返回自己的 diff/候选片段、命令、退出码、产物、未覆盖项；协调器在集成树上重跑受影响测试。
- 只要候选变化，受影响的测试与 A/B 回执标 `STALE`；最终 A/B 必须指向同一最终 Tree。
- 一个 Task 仍只有一组正式 A/B；高风险可加专项角色，但不增加固定审稿轮次。
- START 阶段审查按 05.6 重算：`STAGE_AB_REQUIRED` 或 `REUSE_VALID_TASK_REVIEWS`；不为并行 workstream 自动新增阶段审查。

## 7. 反模式

| 反模式 | 后果 | 修复 |
|---|---|---|
| 多个子 Agent 各写一份计划/账本 | 状态分裂、无法裁决 | 一个协调器、一个 `STATE`、一个最终候选 |
| 多个写者同文件并行 | 覆盖/丢改动 | 文件认领 + 七类隔离，否则单写者 |
| 前端/后端/测试各立 Task | 没有一个能独立验收 | 按可观察结果切 Task；内部用 workstream |
| 子 Agent 自审 | 独立性造假 | A/B 独立上下文；同一上下文无效 |
| 安装 UI Skill 当页面完成 | 原型/组件冒充产品 | 真实 handler/API/DB + E2E + Oracle + Review A |
| 把 34 项报告当“已集成” | 能力虚报 | 四类处置 + 真实调用证据；本地参考标 `LOCAL_REFERENCE` |
