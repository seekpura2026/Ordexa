# 11 个参考项目研究：机制、边界与吸收建议

> 研究日期：2026-11-25。范围：官方 README + 关键 workflow/skill 文档；**未逐行审计全部源码**。
> 结论先行：不换 one-pack 底座。吸收 Superpowers 的执行纪律、OpenSpec 的变更验证、GSD 的上下文预算与验证报告、Anthropic Skills 的技能规范、Eval Harness 的负例评估；其余按参考/可选处理。

## 1. 总表

| 项目 | 定位与核心循环 | 最值得吸收 | 明确不吸收 |
|---|---|---|---|
| **Superpowers** | 完整开发方法论：brainstorm → worktree → plan → subagent/execute → TDD → review → finish | TDD 铁律、RED 失败原因、完成前验证、每 Task 独立审查、两阶段 Review | 2–5 分钟固定 Task、强制自动触发、强制 worktree |
| **Spec Kit** | constitution → specify → clarify → plan → checklist → tasks → analyze → implement → converge | clarify/analyze/converge 的“实现后收敛”思想；需求质量检查 | 把 constitution/checklist 变成包阶段硬门禁 |
| **OpenSpec** | proposal → delta specs → design/tasks → apply → verify-change → archive | 变更验证三维（完整性/正确性/一致性）、归档前 CRITICAL 门 | stores 多仓、bulk archive、把 change 当第二套 Task |
| **BMAD** | Clarify → Plan → Build & verify → Learn & adjust；按规模选路线 | 按风险/规模选择规划深度；ticket 内稳定 ID/约束/Done/Boundaries/References | 固定角色体系、固定 ticket 树层级 |
| **GSD Core** | Discuss → Plan → Execute → Verify → Ship；fresh-context 子 Agent | 上下文预算、plan-checker、验证报告、跨阶段回归、验证过期指纹 | 强制五阶段仪式、固定 2–3 Task/plan |
| **mini-SWE-agent** | 极简 Agent：只有 bash、线性历史、每步 subprocess | 最小执行接口、沙箱隔离、可回放轨迹 | 把它当运行时依赖或替代协调器 |
| **Aider Repo Map** | 仓库符号图 + 依赖图排序 + token 预算 | CHANGE/brownfield 的 repo map/影响面输入 | 自建多语言解析器 |
| **LangGraph** | 有状态 Agent 编排：checkpointer、store、interrupt、durable execution | checkpoint/resume、interrupt/审批语义、状态版本 | 引入 LangGraph 运行时 |
| **MCP** | Host/Client/Server、JSON-RPC、capabilities、tools/resources/prompts | 工具信任边界、最小权限、OAuth/Token audience/consent、服务器隔离 | 把 MCP 服务器当默认依赖 |
| **Anthropic Skills** | SKILL.md + 渐进披露 + scripts/resources + eval | frontmatter/触发描述、引用完整性、技能体积预算、技能 eval | 把“装了技能”当采用证明 |
| **Agent Eval Harness**（概念，非单一仓库） | 场景 + 负例/失败注入 + 轨迹/证据评分 | 工作流合规场景、负例夹具、Pass^N/恢复验证 | 在 CI 里跑真实模型/危险模式 |

## 2. 逐项研究结论

### 2.1 Superpowers

**核心机制**（README + skills）：

- `brainstorming`：先问清目的，再给设计；小改动聊天确认，大项目写设计文档。
- `using-git-worktrees`：隔离工作树，先跑干净基线。
- `writing-plans`：2–5 分钟粒度的 Task，每个 Task 有精确文件路径、完整代码、验证步骤。
- `subagent-driven-development` / `executing-plans`：每 Task 一个 fresh subagent，Task 后 Review；或单上下文执行、最后整体 Review。
- `test-driven-development`：Iron Law「没有失败测试不写生产代码」；RED 必须“正确地失败”（不是编译/环境错误）；GREEN 最小实现；REFACTOR 保持绿；先写实现就删掉重来。
- `verification-before-completion`：没有新鲜验证证据不得声称完成；必须跑完整命令、读完整输出、看 exit code/失败数；Agent 自报成功不可信。
- `requesting-code-review`：按严重度报告，Critical 阻断；`subagent-driven-development` 是 spec compliance → code quality 两阶段 Review。
- `systematic-debugging`：四阶段根因流程，禁止盲目重试/删断言。
- `superpowers-evals`：真实 Agent CLI 的工作流合规 eval，含触发、worktree、subagent、验证反射、Review 质量、成本；静态检查与 live eval 分离。

**我们已经有的**：TDD 合同、RED/GREEN/REFACTOR 证据门禁、独立 Review 概念、证据链、验证前完成原则。

**真实差距**：

1. RED 只校验 `exit_code != 0`，没有区分“断言失败”与“编译/缺包/环境错误”。Superpowers 明确要求后者不算 RED。
2. 没有回归测试的“反向验证”证据（写完测试通过 → 撤修复必须失败 → 恢复再通过）。
3. 没有每 Task fresh-context subagent + 两阶段 Review 的执行协议。
4. 没有 Agent 行为级 eval；现有 `verify_skill` 只验证脚本和夹具。

**建议**：P0 补 RED `failure_type`；P1 补回归反向验证、subagent 双阶段 Review、行为 eval 场景。

### 2.2 Spec Kit

**核心机制**：

- `constitution`：项目原则，后续阶段都对照。
- `specify → clarify → plan → checklist → tasks → analyze → implement → converge`。
- `clarify`：最多 5 个针对性问题，把答案写回 spec。
- `checklist`：需求质量检查表，不是实现完成标记。
- `analyze`：只读检查 spec/plan/tasks 的冲突、缺口、歧义。
- `converge`：实现后对照 artifacts 评估；只允许往 `tasks.md` 追加 Convergence 任务；输出 severity findings；重复直到 `Converged`。

**我们已经有的**：PRD 台账、覆盖闭包、质量选择、`onepack verify`、变更 validate/archive。

**差距**：没有“实现后收敛”步骤；没有把未覆盖项自动追加为后续 Task 的机制；澄清问题没有结构化落点。

**建议**：P1 做 `converge` 式执行后检查（读 coverage/acceptance/evidence，输出缺口并追加 Task 建议），不进入包阶段。

### 2.3 OpenSpec

**核心机制**：

- `proposal.md`（Why/What Changes/Impact）、`design.md`、`tasks.md`、`specs/<capability>/spec.md` delta。
- delta 操作：ADDED / MODIFIED / REMOVED / RENAMED Requirements；需求带 Scenario。
- `verify-change`：三维检查
  - Completeness：Task 完成度 + spec 覆盖；
  - Correctness：ADDED/MODIFIED 需求是否实现、Scenario 是否有测试；REMOVED 是否真的移除；RENAMED 行为是否保留；
  - Coherence：design 决策是否被遵循、代码模式是否一致。
- 输出 CRITICAL / WARNING / SUGGESTION；CRITICAL 阻止 archive；跳过项必须标 `Not verified`，不能当通过。
- `archive`：把 delta 合并进主 specs，移动到 `archive/<date>-<id>/`。

**我们已经有的**：`changes_check validate/archive`，文本级四类合并，事务性归档。

**差距**：没有 `verify`；`archive` 不要求“任务完成 + 需求有实现/证据映射 + design 一致”。当前只能证明结构，不证明变更完成。

**建议**：P0 增加 `changes_check verify`：Task checkbox 完成度、change 内 `verification.md` 的需求→代码/测试/证据映射、REMOVED/RENAMED baseline、design 决策映射；输出三级 findings；`archive` 可要求无 CRITICAL。只做结构化证据，不做假代码搜索。

### 2.4 BMAD

**核心机制**：

- 四阶段：Clarify → Plan → Build & verify → Learn & adjust；按输入成熟度从任意阶段进入。
- 按规模选路线：小改动直接 build；大想法走 initiative/epic/story。
- 「Ticket is the spec」：initiative/epic/story 三层；需求有稳定 ID（如 R1）、约束引用来源、Done when、Boundaries、References。
- 角色：Analyst/PM/PO/UX/Architect/Dev；技能与角色分离。
- Eval Runner：评估 skills/agents/modules。

**我们已经有的**：PRD 声明 ID、覆盖矩阵、Task 合同、验收、handoff。

**差距**：没有显式“规划深度选择”；没有 epic/story 层映射；没有 retro/learn 环节。

**建议**：P1 增加可选 `planning_profile`（LIGHT/STANDARD/DEEP）与 `retro` 模板；不引入固定角色和 ticket 树。P2 参考其 eval runner。

### 2.5 GSD Core

**核心机制**：

- 五步循环：Discuss（实现决策）→ Plan（research/plan/plan-checker）→ Execute（fresh-context executor，按 wave 并行）→ Verify（对照 goal/decisions/plans/summaries，输出 VERIFICATION.md + fix plans）→ Ship（PR/archive）。
- 上下文工程：主会话只做编排；研究/规划/执行/验证各自 fresh subagent；`STATE.md`/`CONTEXT.md`/`PLAN.md` 持久化。
- 上下文预算：plan 约 50% context；2–3 Task/plan；PEAK/GOOD/DEGRADING/POOR 分级；MCP tool schema 也占每轮预算。
- 验证过期：VERIFICATION 记录输入文件 digest；输入变化即 `stale`，必须重验。
- 跨阶段回归：执行后跑所有已完成阶段的测试，报告 cross-phase regression。
- 机器状态契约：`state.json` 固定字段、semver、缺失值为 null、派生缓存可删。

**我们已经有的**：START/Task 上下文、`state/STATE.json`、`HANDOFF`、manifest、source_sha、stale 检查、system_gates。

**差距**：没有上下文预算 advisory；没有“验证报告 + 缺口 plan”的执行协议；没有跨 START 回归范围字段；没有统一的外部状态快照契约（我们的 STATE 更偏内部控制面）。

**建议**：P0 只做上下文预算 advisory（P2 告警，不硬切 Task）；P1 做 `verify_work`/converge、START `regression_scope`；P2 考虑 `state.snapshot.json`。

### 2.6 mini-SWE-agent

**核心机制**：只有 bash；完全线性历史；每步 `subprocess.run` 独立执行；无状态 shell；易沙箱、易回放；不依赖 tool-calling 接口。

**价值**：提醒执行器应最小化、可回放、每步独立、沙箱隔离；不要把 Agent 框架复杂度带进包。

**建议**：参考。最多在 Task/START 合同里增加可选 `execution_interface`（bash/sandbox/network），不引入 runtime。

### 2.7 Aider Repo Map

**核心机制**：全仓符号地图（文件、类、函数、签名）；用依赖图做 graph ranking；按 token 预算只发最相关部分（默认 1k，动态扩展）；帮助模型理解跨文件关系。

**价值**：CHANGE/brownfield 的影响面分析不能只靠 `affected_layers` 自述；需要真实符号/依赖输入。

**建议**：P1 可选 `repo_map_ref`/`impact_scan` 字段，由执行环境提供；不自建多语言解析器。

### 2.8 LangGraph

**核心机制**：checkpointer（thread 级状态快照）、store（跨 thread 长期记忆）、interrupt（暂停/恢复，thread_id 作为游标）、durable execution、time travel、human-in-the-loop。

**价值**：状态/恢复/审批语义的参考；我们的 `STATE`/`HANDOFF`/STOP 已覆盖大部分，不需要框架。

**建议**：参考。可补 `resume_cursor`/`interrupt` 语义到 handoff，但不引入 LangGraph。

### 2.9 MCP

**核心机制**：Host/Client/Server；JSON-RPC；capability negotiation；tools/resources/prompts；服务器之间隔离，host 控制权限与同意；OAuth 2.1、PKCE、token audience binding、禁止 token passthrough、confused deputy/SSRF 防护。

**价值**：工具接入的核心是权限/信任边界。

**建议**：P1 在 `CAPABILITY_PLAN`/`tooling-portfolio` 增加 MCP server 采用清单：transport、auth、token audience、consent、resource allowlist、server isolation、prompt injection 处理。P2 机器检查。

### 2.10 Anthropic Skills

**核心机制**：`SKILL.md` + YAML frontmatter（name/description）；渐进披露：先 metadata，激活后读正文，资源/脚本按需加载；scripts 可在不进入上下文的情况下执行；技能应自包含、可评测。

**价值**：我们的 skill 本身应遵守的规范；目前 `verify_skill` 只验证脚本，不验证 SKILL.md frontmatter、引用完整性、体积预算。

**建议**：P0 增加 `skill_lint.py`：frontmatter、description 触发词、引用文件存在、SKILL.md 行数/体积、无规范正文复制；纳入 `verify_skill`。

### 2.11 Agent Eval Harness（概念）

用户列表中没有唯一仓库；研究了三个代表：

- **Inspect AI（UK AISI）**：LLM eval 框架，200+ 预置 eval，支持 tools、多轮、model-graded。
- **Claw-Eval**：300 个人工验证任务、2,159 rubrics，Completion/Safety/Robustness，Pass^3，全轨迹审计。
- **Superpowers Evals**：工作流合规 eval，场景 + 用户式对话 + 独立证据评分 + 确定性 post-check；静态检查与 live eval 分离。

**价值**：评估对象不只是“代码能不能跑”，还包括“Agent 是否按流程工作”：是否触发技能、是否读当前 START、是否停、是否伪造 DONE、是否跳过验证。

**建议**：P1 建 `skill-evals/` 场景集（静态夹具 + 可选 live），至少覆盖：错误 START、缺证据 DONE、跳过 TDD、越权写入、伪造 Review、未 STOP。P0 继续用 `verify_skill` 负例做静态评估。

## 3. 对照我们 skill 的差距（按层）

| 层 | 已有 | 缺口 |
|---|---|---|
| 规格/变更 | PRD 台账、覆盖闭包、delta 字段、changes validate/archive | change verify（完成度/正确性/一致性）、clarify/converge |
| 计划/上下文 | ONEPACK_PLAN、START/Task 上下文、state、handoff | 上下文预算、repo map/影响面、规划深度选择 |
| 执行 | TDD 合同 + RED/GREEN/REFACTOR 证据 | RED 失败原因、回归反向验证、subagent 双阶段 Review、跨 START 回归 |
| 能力/协议 | CAPABILITY_PLAN、工具证明边界 | MCP 安全采用清单、技能 lint |
| 评估 | verify_skill 40 步、负例夹具 | 工作流行为 eval、verification 报告/缺口 plan |

## 4. 建议升级顺序

### P0（先做，低风险、直接补洞）

1. **TDD RED 失败原因**：`evidence_check` 要求 `failure_type`，拒绝 ENVIRONMENT/COMPILE/MISSING_DEPENDENCY/AUTH/TIMEOUT；只有 ASSERTION/NOT_IMPLEMENTED 算有效 RED。
2. **OpenSpec change verify**：`changes_check verify`，三维检查 + 三级 findings；`archive` 可选要求无 CRITICAL。
3. **Skill lint**：`skill_lint.py`，frontmatter/引用/体积/触发描述；纳入 `verify_skill`。

### P1（执行层协议，按需启用）

4. **converge/verify_work**：实现后对照 coverage/acceptance/evidence，输出缺口并追加 Task 建议。
5. **跨 START 回归范围**：START `regression_scope`，执行后跑已完成 START 的测试。
6. **Subagent 双阶段 Review**：每 Task fresh reviewer，spec compliance → code quality，回执绑定候选。
7. **Repo map/impact scan**：CHANGE/brownfield 可选输入，不自建解析器。
8. **MCP 安全清单**：CAPABILITY_PLAN 增加 transport/auth/audience/consent/allowlist。
9. **Skill eval 场景**：错误 START、缺证据 DONE、跳过 TDD、越权写入、未 STOP。

### P2（参考/后续）

- LangGraph 运行时、mini-SWE 执行器、OpenSpec stores/bulk archive、BMAD 角色/ticket 树、Spec Kit constitution/checklist、GSD fresh-context 全自动编排。
- `state.snapshot.json` 外部状态契约。

## 5. 判据

- 吸收后三种参考形态仍 `onepack verify` 无 P0/P1（PASS 或 WARN）；
- 包阶段仍只 `STATIC/LINT_ONLY`，不把执行层协议变成包门禁；
- 每项吸收必须有机器检查或明确的执行层协议，不能只写文档；
- 不引入第二套 Task/START、第二套状态账本、第二套 Review 流水线。

## 6. 落地状态（v3.3.0）

- [x] P0-1 TDD RED `failure_type`（`evidence_check.py`）
- [x] P0-2 change verify（`changes_check.py verify` + `--require-verified`）
- [x] P0-3 skill lint（`skill_lint.py`，纳入 `verify_skill`）
- [x] P1-4 verify_work/converge（`verify_work.py`，执行层）
- [x] P1-5 START regression_scope（`build_onepack`/`onepack`）
- [x] P1-6 两阶段独立 Review（`review_check.py`，执行层）
- [ ] P1-7 repo map/impact scan
- [ ] P1-8 MCP 安全清单
- [ ] P1-9 工作流行为 eval 场景
- [ ] P2 其余

## 7. 主要来源

- Superpowers: https://github.com/obra/superpowers
- Spec Kit: https://github.com/github/spec-kit
- OpenSpec: https://github.com/Fission-AI/OpenSpec
- BMAD: https://github.com/bmad-code-org/BMAD-METHOD
- GSD Core: https://github.com/open-gsd/gsd-core
- mini-SWE-agent: https://github.com/SWE-agent/mini-swe-agent
- Aider Repo Map: https://aider.chat/docs/repomap.html
- LangGraph: https://github.com/langchain-ai/langgraph
- MCP: https://modelcontextprotocol.io / https://github.com/modelcontextprotocol/modelcontextprotocol
- Anthropic Skills: https://github.com/anthropics/skills / https://code.claude.com/docs/en/skills
- Inspect AI: https://github.com/UKGovernmentBEIS/inspect_ai
- Claw-Eval: https://github.com/claw-eval/claw-eval
- Superpowers Evals: https://github.com/prime-radiant-inc/superpowers-evals
