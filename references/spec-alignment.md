# 规范 → skill 机制对齐矩阵

> 目的：保证 skill **不漏规范机制**，又不复制规范正文。每行给出规范位置、机制、skill 落点、包内检查点。
> 本表按规范位置列落点，**不是覆盖证明**；实际机器覆盖/legacy/文档/缺口见 `spec-coverage-audit.md`。具体覆盖以落点文件、`package-audit.md` 的实际检查与负例为准。
> 规范原文仍是过程权威；本表是路由，不是第二套规范。
> 规范附录（约 892–933 行）的 34 项机制只以 `METHOD_ADOPTED / PATTERN_TO_VALIDATE / OPTIONAL_PROVIDER / REFERENCE_ONLY` 四类进入；**不复制表、不把数量当安装/集成证明**。项目实际选择记录在 `CAPABILITY_PLAN.json`。

## 00｜权威、状态与冲突

| 规范 | 机制 | skill 落点 | 包内检查 |
|---|---|---|---|
| 00 | 规范定“如何做”，PRD 定“做什么”；冲突优先级 | SKILL §0、`templates/package/CONFLICTS.md`、`SOURCE_OF_TRUTH.md` | 冲突有 `sources/winner/resolution/owner`；未裁决阻断 |
| 00 | MUST/SHOULD/MAY；`N/A / ENVIRONMENT_MISSING / NOT_RUN` 不互换 | SKILL §8、`execution-contract §0`、`NA_REGISTER` | 状态枚举不可混用；N/A 有事实理由 |
| 00 | 生命周期/门禁/证据/交付/新鲜度五轴分离 | `execution-contract §0`、`acceptance.md` | 不把 STATIC/包状态当 DONE/GO |
| 00 | 四种“渐进”不等价：Skill 加载 / UX 渐进披露 / 前端渐进增强 / 受控逐步发布 | SKILL §0、`professional-capability-plan`、`ux-and-prototype`、`release.md` | 不互相冒充；各有独立 case/证据 |

## 01｜发现、需求闭包与架构

| 规范 | 机制 | skill 落点 | 包内检查 |
|---|---|---|---|
| 01.1 | 入场真实状态探测（工程根、HEAD、锁、测试、DB、Worker、部署） | `templates/onboarding-probe.md`、adoption | 探测结果有 `ABSENT/UNKNOWN` 与证据 |
| 01.2 | 产品正向 + 系统反向两路发现 | `project-truth.md`、`COVERAGE.json` | 两路来源/盲区/覆盖率可查 |
| 01.2 | 稳定 ID、Delta、双向编译、最小反例 | `project-truth.md`、`COVERAGE.json` | `source_id→task→case→evidence` 全链 |
| 01.3 | 用户行为/心理/不变量/服务蓝图/风险优先 | `project-truth.md`、`ux-decisions.md` | `research_status`/`claim_limitations` |
| 01.4 | 依赖图、架构合同、所有权/事务/幂等/版本/成本 | `docs/01`、`CURRENT_SPEC`、`current-spec-contract §1.1` | 架构合同有 owner/边界/回滚 |

## 02｜宿主、专业输入与 Agent

| 规范 | 机制 | skill 落点 | 包内检查 |
|---|---|---|---|
| 02.1 | 14 类能力状态、NATIVE/ADAPTER、真实调用 | adoption、`POLICY.json` | `issuer/run_id/proof/scope`；未调用不升 HOST_PROVEN |
| 02.2 | 六类专业输入及“不能证明什么” | `professional-capability-plan.md` | 每类输入有 `can_prove/cannot_prove` |
| 02.3 | 资源采用链与状态机、渐进加载、一次有效使用；前端/后端/数据/AI/设备同链；按 Task/Workstream 动态选择 | `CAPABILITY_PLAN.json`、`professional-capability-plan.md`、`multi-path-execution.md` | `DISCOVERED→…→VERIFIED_IN_RUNTIME` 不跳级；四类裁决不混；调用绑定 Task/workstream |
| 02.4 | UX 研究→障碍→决策→页面→断言→Review | `ux-and-prototype.md` §0、`ux_design_contract` | `journey→decision→case→evidence`；设计源/基线/Token/组件可查 |
| 02.5 | 交互参考/组件/原型迁移；Demo→真实 handler；临时原型不保留 | `ux-and-prototype.md` §0、`skill_adoption`、`prototype_refs` | 采用/改造/组合/舍弃理由；安装≠采用；`INPUTS.retention`；无 Mock 残留 |
| 02.6 | 按职责分派但不定人数；默认两次宿主原生独立子 Agent 审查/两个上下文、同候选、只读、真实回执；可顺序、不要求跨厂商；无原生子 Agent 时用独立上下文调用/获授权主体；多路施工仍一个协调器/一个最终候选 | `review-a/b`、`AGENT_PROTOCOL`、`multi-path-execution.md` | `host_call_ref/context_id/candidate_tree`；同一上下文自扮无效；workstream 不立第二套计划/账本/Commit |

## 03｜产品体验、接口、数据、AI、安全、非功能

| 规范 | 机制 | skill 落点 | 包内检查 |
|---|---|---|---|
| 03.1 | 设计系统、完整交互状态、端差异、工作台/编辑器 | `ux-and-prototype.md`、`components/tokens/states` | 设计系统清单与状态覆盖 |
| 03.1 | 渐进披露四层 | `ux-decisions.md`、Review A | 决策关键事实在决策前可见 |
| 03.1 | 渐进增强/降级、假按钮禁止 | `ux-and-prototype.md`、`ACCEPTANCE` | 声明运行模式；失效路径有测试 |
| 03.1 | 复杂表单/结算字段必要性、费用、未知态 | `ux-decisions.md`、`FORM_FRICTION` | 字段表 + 支付未知态 + 幂等 |
| 03.2 | API/领域/事件纵向合同；202/入队≠完成 | `current-spec-contract`、`runtime-data-and-external-dependencies.md` | 前置/授权/事务/事件/消费/补偿；Provider 真实 client/fail-closed |
| 03.3 | Schema/迁移/数据质量/保留删除/对象存储 | `current-spec-contract`、`runtime-data-and-external-dependencies.md` | 约束/迁移/保留/撤权/清理；runtime 禁止 mock/demo |
| 03.4 | AI 用途/模型/提示/检索/工具/评测/成本/人审 | `ai-security-nonfunctional.md`、`AI_EVAL` | 结构/事实/引用/工具权限/成本分别 Oracle |
| 03.5 | 威胁建模、对象授权、上传/注入/Webhook/密钥/供应链 | `ai-security-nonfunctional.md`、Review B | 安全负例 + `REQUIRES_SPECIALIST_REVIEW` |
| 03.6 | 性能/SLO/RTO/RPO/可观测/降级/成本 | `ai-security-nonfunctional.md`、`ACCEPTANCE` | 按旅程设预算，非全项目同一阈值 |

## 03.x｜业务机制专项（按 APPLICABILITY 启用）

| 机制 | skill 落点 | 包内检查 |
|---|---|---|
| Provider 注册/路由/配额/回执 | `domain-mechanisms.md`、`deployment-and-full-system-verification.md`、`tooling-portfolio.md` | capability/provider 状态、超时未知、重试幂等、成本/配额 |
| 法律/合规/消费者权益/发票 | `domain-mechanisms.md`、`ai-security-nonfunctional.md` | 合同/条款版本、法务 owner、发票/退款/同意路径 |
| 通知/许可/频控/退订/回执 | `domain-mechanisms.md` | 服务 vs 营销、同意账本、抑制、Provider 回执 |
| 搜索/推荐/供给约束/理由 | `domain-mechanisms.md`、`project-shapes.md` | 查询/筛选、真实供给约束、推荐理由、空态 |
| 分析/指标/归因/对账 | `domain-mechanisms.md`、`quality-dimensions.md` | 指标字典、事件 schema、账本对账、样本不足 |
| 支持/运营/工单/SLA/接管 | `domain-mechanisms.md`、`operations.md` | case 生命周期、SLA/升级、人工接管、复盘 |
| 原型保留/观察/覆盖 | `ux-and-prototype.md`、`domain-mechanisms.md` | `INPUTS.retention`、`PROTOTYPE_OBSERVATION`、`PROTOTYPE_ONLY/PRD_ONLY` |

## 04｜Task、START、授权与并行

| 规范 | 机制 | skill 落点 | 包内检查 |
|---|---|---|---|
| 04.1 | Issue/Task/START/BUILD/Release 层级 | package-contract、`STARTS/TASKS` | 各层判据不互相替代 |
| 04.2 | 一个 Task 一个可观察结果；可跨文件/多 Agent；不按前端/后端/测试层虚拆 | SKILL §5.5、`TASKS.json`、`WORKSTREAMS.json`、`multi-path-execution.md` | Task 仍有独立验收/最终候选；workstream 写集 ⊆ Task 写集 |
| 04.3 | START 分组字段、依赖、集成边界、STOP | `STARTS.json`、`chain.md` | DAG、能力簇、环境、风险 |
| 04.3 | 绿地 `GREENFIELD_NO_SYSTEM` + 补扫 | project-truth、release | 首纵切后/每 START 收口补扫 |
| 04.3 | 两路选测 `product_discovery/system_discovery/reconciliation` 与 REQUIRED/CONDITIONAL/N/A 冻结 | `task-capsule`、`acceptance-plan` | 两路来源/盲区可查；条件在 TESTED_CANDIDATE 前评估 |
| 04.4 | Task 输入合同 + impact/quality/UX/form | `task-capsule.md`、`TASKS.json`、`ACCEPTANCE.json` | `impact_profile/quality_selection/focused_e2e/checks` 机读；缺字段/无 oracle 不得 ADMITTED |
| 04.5 | 默认单 START；连续链必须授权/预算/高危/STOP | `chain.md`、`AUTHORIZATION.json` | 无授权→ASK_USER；无计划不连跑 |
| 04.6 | 共享 Schema/迁移/锁/DB/端口等冲突时串行或隔离；并行前证明七类隔离；否则单写者 | `POLICY.json`、`AGENT_PROTOCOL` | 隔离证据 + 文件认领；`max_parallel_writers=1` 只是项目默认 |

## 05｜施工、双审、提交与恢复

| 规范 | 机制 | skill 落点 | 包内检查 |
|---|---|---|---|
| 05.1 | Task/START 状态机、回退表、DONE 不可改写 | `execution-contract §0`、`AGENT_PROTOCOL` | 状态合法；失败保留生命周期 |
| 05.2 | 有意义 TDD、bug/安全/竞态反例、等价检查 | `task-capsule`、`AGENT_PROTOCOL` | RED 因行为失败；命令/断言/候选 |
| 05.3 | 候选身份 = git tree + build inputs + runtime manifest | `task-capsule`、`acceptance` | 四处同源；变化→STALE |
| 05.4 | 一组正式 A/B、同候选、修复后新 Tree | `review-a/b`、`acceptance` | 两份回执同最终 Tree；disposition |
| 05.5 | 最后独立 Commit、Tree/build 一致、只读终态 | `acceptance`、`AGENT_PROTOCOL` | `HEAD^{tree}` = 已审候选 |
| 05.6 | START 闭合、证据复用、条件阶段 A/B、handoff；本 START 集成 Journey 闭合，不把首次验证推给最后一个 START | `start.md`、`chain.md`、`verification-shift-left.md` | 复用理由/阶段审查模式可查；`INTEGRATION_GATES.due_start` 已过未证明 → FAIL |
| 05.7 | 失败分类、有限重试、未知副作用先查权威 | `execution-contract`、handoff | `failure_class`、幂等/补偿/租约 |

## 06｜测试、UX 与视觉

| 规范 | 机制 | skill 落点 | 包内检查 |
|---|---|---|---|
| 06.1 | 风险驱动选测、12 技术族、N/A 由 B 核对；Task/START/Staging/RC 分层，首次验证左移 | `task-capsule`、`acceptance-plan`、`verification-shift-left.md` | REQUIRED 真跑；CONDITIONAL 已评估；`layer/first_run_due/recheck_of` 可查 |
| 06.1 | 工具组合的证明边界（axe/Lighthouse/Storybook/Chromatic/Cypress/Semgrep/Trivy/Snyk 等） | `tooling-portfolio`、`CAPABILITY_PLAN` | 安装/接入/采用/验证分开；工具通过不等于业务验收 |
| 06.1 | Q01–Q12 质量维度 | `quality-dimensions.md` | 每维度有主风险/断言/证据/N/A |
| 06.2 | 五种 E2E 身份不可互冒充 | SKILL §7、release | Task/START/Staging/RC/Smoke 分开 |
| 06.3 | 正反/边界/冲突/异步/恢复用例族 | `acceptance-plan` | 权限/事务/输入/异步/迁移/UI/非功能/安全 |
| 06.4 | UX 可用性验收、关键旅程、claim limitations | `ux-and-prototype.md`、`UX_GATES.json`、`quality-and-visual.md` | 入口/事实/下一步/错误/恢复；包阶段槽位、施工期证据 |
| 06.5 | V01–V16 视觉检测面、基线策略 | `visual-acceptance.md` | 按影响选面；坏图不更新基线 |
| 06.6 | Web/移动/小程序/桌面/CLI/IoT 真实宿主 | `project-shapes.md`、`ACCEPTANCE` | 模拟器≠实机；PC≠小程序 |
| 06.7 | API/数据/事件/AI/安全/性能专项 | `ai-security-nonfunctional.md` | 专项卡 + Oracle + 环境条件 |

## 07｜证据、门禁与反作弊

| 规范 | 机制 | skill 落点 | 包内检查 |
|---|---|---|---|
| 07.1 | 原生证据链最小字段、UX 证据链 | `evidence.schema.json`、`acceptance` | run/candidate/oracle/artifacts/limitations |
| 07.2 | 三态分离、缺陷政策、DONE/START/GO 条件 | `execution-contract`、`acceptance` | P0/P1 阻断；不聚合升级 |
| 07.3 | 主动反作弊负例 | `package-audit.md`、`checks/fixtures/README.md` | 篡改/空 JUnit/旧 Tree/Mock LIVE |
| 07.4 | 机器合同不等于执行；Schema 不能签发 DONE | `onepack.py verify`、`SCHEMAS` | 输出 `STATIC`；不能写 `runtime_verified` |

## 08｜发布与运维

| 规范 | 机制 | skill 落点 | 包内检查 |
|---|---|---|---|
| 08.1 | 制品/构建输入/锁/生成物同身份 | `release.md` | artifact digest + build inputs |
| 08.2 | LOCAL_FRESH、干净安装、重启回查、恢复 | `release.md` | 空数据/迁移/重启后同一对象 |
| 08.3 | STAGING、TLS/secret/DB/Worker/观测 | `release.md` | 真实环境差异记录 |
| 08.4 | 迁移/回填/回滚/前滚演练 | `release.md` | 空库/存量/中断/回滚 |
| 08.5 | Staging Full E2E + 独立 RC | `release.md` | journey 字段；RC 回执 |
| 08.6 | 生产 GO、授权、同制品、Smoke | `release.md`、`AUTHORIZATION` | `authorization_ref` + `rc_receipt` |
| 08.7 | Smoke、SLI/SLO、事故/维护/退役 | `operations.md` | 告警→停止→回查→恢复→复盘 |
| 08.8 | 按产品形态映射末端验证 | `project-shapes.md`、`release.md` | 库/CLI/移动/AI/数据/IoT 各自映射 |

## 09｜采用、机器协议与交接

| 规范 | 机制 | skill 落点 | 包内检查 |
|---|---|---|---|
| 09.1 | 首次采用 7 步 | SKILL §3 | 采用/真源/合同/切片/执行/交接 |
| 09.2 | 控制面十类逻辑职责、能力声明上限；本地参考控制面≠目标集成；宿主原生工具优先 | `evidence-and-execution-engine §1`、`execution-contract`、`multi-path-execution §5` | `LOCAL_REFERENCE ≠ HOST_PROVEN`；本地自测/台账完整性≠产品验收 |
| 09.3 | adoption/chain/task/start/acceptance/receipt/release 对象 | `EXECUTION/` | ID 唯一可回查；DONE 有 A/B 回执；Release 有同制品/RC |
| 09.4 | handoff、续工先验证、禁止重复提交 | `handoff.md`、`STATE.json` | resume point / 外部副作用 |
| 09.5 | 最终约束、五段输出 | SKILL §10 | 结果/测试身份/未验证/阻断/下一入口 |

## 如何使用

1. 编译 PRD 时，对适用行选择 `skill 落点` 的产物；不适用行写 `N/A` + 事实理由 + 非 Builder 批准（见 `NA_REGISTER`）。
2. 包审计时，按行抽查：产物是否存在、门禁是否真实运行、证据是否绑定候选；`STATIC` 只证明结构。
3. 新增/修改规范时，先改本矩阵，再改 skill/模板；不要把规范正文复制进来。

## 不应复制进 skill

- 规范全文、逐章摘要、示例合同、34 项机制表、外部仓库 URL/安装命令。
- 项目业务事实、设计 token 实际值、页面/API 清单、实际证据。
- 法律/合规结论、生产授权、组织签名。
- 任何项目的固定 START/Task 数量。

## v6
- `SOURCE_REGISTRY` v6 supports `PRD_ONLY`, `TECH_DESIGN_ONLY`, `DUAL` and `MULTI_SOURCE`; every PRESENT source has an index_ref.
- `gspec.spec_digest` binds round, registry, all source indexes, reviews, derivation and bindings.
- `build_plan`/`build_onepack` compiler digests must match the current source index and registry.
- A source change produces `GSPEC_STALE` (and evidence `EVIDENCE_STALE`), never a silent reuse.
