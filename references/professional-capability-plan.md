# 专业能力计划（动态 Skill / 组件 / 工具采用）

> 对应规范 02.2–02.3：先有真实缺口，再发现候选；安装≠采用，选择≠运行，读到研究≠已采用。
> **不硬编码任何 Skill 名、组件库或工具名。** 候选必须在当前宿主真实发现。工具类别与证明边界见 `tooling-portfolio.md`；工具是候选 Provider，不是依赖清单。

## 0. 机器合同（v4.1）

新包主链用 `capability_contract` 表达 02.1/02.3，不再只靠本文档：

```json
{
  "host_capabilities": [{"capability_id": "browser", "status": "HOST_PROVEN", "evidence": ["host-probe"]}],
  "adoption": [{"candidate_id": "ui-skill", "kind": "SKILL", "source": "host",
                "adoption_status": "VERIFIED_IN_RUNTIME", "artifact": "...",
                "invocation": "...", "runtime_evidence": "..."}],
  "cannot_prove": ["real-user usability"]
}
```

`build_onepack` 生成 `EXECUTION/CAPABILITY_CONTRACT.json`；`onepack` 检查：

- host status 只能是 `NOT_AVAILABLE / DECLARED_UNVERIFIED / LOCAL_REFERENCE / HOST_PROVEN`；`HOST_PROVEN` 必须有证据。
- adoption 走 `REJECTED → SELECTED → INSTALLED/READ → ADOPTED_IN_ARTIFACT → VERIFIED_IN_RUNTIME`；安装/读取不等于采用。
- `ADOPTED_IN_ARTIFACT` 必须有 artifact；`VERIFIED_IN_RUNTIME` 必须有 artifact/invocation/runtime_evidence。
- `cannot_prove` 必须是列表，保留能力边界。

包阶段只记录合同/槽；真实调用仍由施工宿主完成。

## 1. 发现宿主能力

| 来源 | 记录 |
|---|---|
| Skill 列表 / 全局/项目/插件 skill 目录 | name / scope / entry / version / description / permissions / source / as_of |
| MCP `tools/list` | tool / server / permissions / status |
| CLI `--version` / `--help` | command / version / scope / status |
| 依赖清单 / 锁文件 | package / version / license / security |
| 浏览器 / DB / 设备 / 模型账号 | capability_id / status / proof / limitations |

发现不等于可用：能力状态仍按 `NOT_AVAILABLE / DECLARED_UNVERIFIED / LOCAL_REFERENCE / HOST_PROVEN`；未真实调用不得升 `HOST_PROVEN`。

## 2. 缺口 → 候选 → 采用

```text
任务/缺口 → 已有能力探测 → 外部候选 → 适用性/许可/安全/版本/维护评估
→ 选择/拒绝 → 最小读取或安装试用 → 真实调用 → 融合产物 → 运行验证
→ 留用/淘汰 → 依赖锁/许可/升级/回退
```

状态机：
`DISCOVERED → EVALUATED → SELECTED → INSTALLED_AND_PROBED / READ_AND_USED → INVOKED → ADOPTED_IN_DECISION / ADOPTED_IN_ARTIFACT → VERIFIED_IN_RUNTIME`
以及 `REJECTED / DEFERRED`（保留原因，不伪填 VERIFIED）。

### 2.1 四种采纳裁决（不是安装数量）

| 裁决 | 含义 | 证据上限 |
|---|---|---|
| `METHOD_ADOPTED` | 原则已进入规范/skill（如 TDD、独立 review、渐进加载） | 不代表任何外部项目已安装或运行 |
| `PATTERN_TO_VALIDATE` | 值得在目标项目实现同类机制（如 delta DAG、repo map、持久状态） | 本地原型/部分扫描 ≠ 目标集成 |
| `OPTIONAL_PROVIDER` | 风险适用且实际缺口时才安装/调用 | 安装/调用/运行证据缺一不可 |
| `REFERENCE_ONLY` | 只作比较，不影响 Task/START/Commit/Review | 不得写成已采用 |

`mechanism_id` 只进入一个正式职责归属；同一机制不得同时改变计划、Review 和 Commit 流程。**外部项目名不是合同默认值**；选择 Provider 时记录 `source+revision / license / security / executable_provider / run_case / rollback`。

### 2.2 按 Task/Workstream 路由（前端与其他形态同链）

动态调用：每个 Task/Workstream 在出现真实缺口时按 02.3 采用链选择：

| 工作流 | 典型缺口 | 候选类型 | 采用后的最低证明 |
|---|---|---|---|
| 前端/UI | 信息层级、表单摩擦、tokens、状态、a11y | UI Skill、交互参考、组件库、设计系统 | 适配项目框架后的真实页面 + E2E/axe/视觉 + Review A |
| 后端/API | 合同、授权、事务、幂等、迁移 | OpenAPI/property-based/Testcontainers/迁移工具 | 真实 API/DB/权限后置 + 负例/恢复 |
| 数据 | 质量、对账、回填、血缘 | 数据质量/对账/迁移工具 | 对账报告 + 业务 Oracle |
| AI | 结构、事实、工具权限、成本 | eval/red-team/trace 工具 | eval 报告 + 权限/成本/人工复核 |
| 设备/IoT | 协议、固件、实机 | 设备矩阵/HIL/抓包 | 实机日志 + 协议/恢复 |
| 测试/发布 | E2E、性能、供应链、部署 | 浏览器/压测/SBOM/签名/部署工具 | 真实环境证据；本地参考不升 LIVE |

前端只是最容易出现“Skill 调用”表象的形态，不是唯一形态。**已有能力足够时记录 `SUFFICIENT` 并不采用外部资源**；非前端 Task 也不能跳过“缺口→调用→产物→验证”。

### 2.3 在 Task 生命周期中的调用时点

| 时点 | 动作 | 必须留下 |
|---|---|---|
| `READY` | 从 Task/Workstream 的真实缺口生成候选；已有能力先探测 | `gaps / candidates / existing_capability_probe` |
| `ADMITTED` | 只读选中 Skill 的 `SKILL.md`/必要 references；评估许可/脚本/网络/写权限 | `progressive_loading` 的层/路径/digest |
| `IMPLEMENTING` | 真实调用；前端适配项目框架/tokens/SSR/状态，后端绑定真实 API/DB/权限 | `invocations` 的 host ref/命令/输入输出/结果 |
| `TESTED_CANDIDATE` | 产物融合与运行验证；Demo/Mock/静态 Toast 替换 | `adoption.artifact_paths / run_case_ids` |
| `DONE` | 留用/淘汰；依赖锁、许可、升级/回滚 | `governance / rollback` |

未到对应时点不得预填 `INVOKED/ADOPTED/VERIFIED`；安装或读取不能替代调用，调用不能替代业务验证。

### 2.4 仓库影响扫描是 `PATTERN_TO_VALIDATE`，不是完整语义

若采用 repo map/import graph/符号索引类工具（如 Aider Repo Map 同类实现、LSP、CodeGraph），记录：

- 覆盖语言/文件/生成物/未跟踪文件；扫描时点与 `as_tree`；
- 能证明：静态导入/引用/符号关系、部分调用链；
- 不能证明：动态路由、依赖注入、跨服务 API、DB/事件/权限传播、运行期配置与真实业务语义；
- `unknown_edges` 与盲区必须显式列出；高风险 `unknown_dependency` 须人工/测试补证；
- 结果是影响分析的**输入**，不是 `COVERAGE` 完成或 Task DONE 的证据。

没有这类工具时，用真实代码搜索/测试/消费者盘点完成同一职责，不强制安装特定项目。

## 3. `CAPABILITY_PLAN.json` 最小字段

```json
{
  "plan_id": "CAP-<task>-001",
  "task_id": "<T-...>",
  "workstream_id": "<WS-... or null>",
  "plans": [],
  "host_inventory": {"skills": [], "tools": [], "limitations": []},
  "gaps": [{
    "problem_id": "GAP-...",
    "problem": "...",
    "needed_capability": "RESEARCH|PATTERN|DESIGN_SYSTEM|COMPONENT|SKILL|TOOL|STANDARD",
    "affected_targets": ["route:...", "component:...", "case:..."]
  }],
  "candidates": [{
    "candidate_id": "CAND-...",
    "problem_id": "GAP-...",
    "resource_type": "AGENT_SKILL|COMPONENT_LIB|INTERACTIVE_REF|RESEARCH|STANDARD|MCP|CLI|TEST_TOOL",
    "name": "...",
    "source": "...",
    "version_or_revision": "...",
    "license": "...",
    "security": {"scripts": "...", "network": "...", "write_scope": "...", "findings": []},
    "expected_increment": "...",
    "cannot_prove": ["..."],
    "options": ["ADOPT", "ADAPT", "COMBINE", "REJECT", "SELF_BUILD"]
  }],
  "selection": {"selected": [], "rejected": [{"candidate_id": "...", "reason": "...", "evidence": "..."}], "mode": "...", "rationale": "..."},
  "progressive_loading": [{"candidate_id": "...", "layer": "METADATA|INSTRUCTION|RESOURCE", "path": "...", "purpose": "...", "digest": "..."}],
  "invocations": [{"candidate_id": "...", "host_call_ref": "...", "command_or_tool": "...", "input_ref": "...", "output_ref": "...", "result": "SUCCESS|FAILED|PARTIAL|NOT_RUN"}],
  "adoption": [{
    "candidate_id": "...",
    "mechanism_id": "MECH-...",
    "mechanism_mode": "METHOD_ADOPTED|PATTERN_TO_VALIDATE|OPTIONAL_PROVIDER|REFERENCE_ONLY",
    "decision": "ADOPT|ADAPT|COMBINE|REJECT|DEFER",
    "target_requirement_ids": ["..."],
    "target_task_ids": ["..."],
    "artifact_paths": ["..."],
    "run_case_ids": ["..."],
    "status": "DISCOVERED|EVALUATED|SELECTED|INSTALLED_AND_PROBED|READ_AND_USED|INVOKED|ADOPTED_IN_DECISION|ADOPTED_IN_ARTIFACT|VERIFIED_IN_RUNTIME|REJECTED|DEFERRED",
    "verified_in_runtime": {"case_id": "...", "candidate_tree": "...", "run_id": "...", "evidence_ref": "..."},
    "rollback": "..."
  }],
  "governance": {"dependency_lock": "...", "license_manifest": "...", "permissions": "...", "uninstall_path": "...", "upgrade_policy": "PINNED|REVIEW_BEFORE_UPGRADE"}
}
```

## 4. 强制不变量

1. `ADOPTED_IN_DECISION` 必须有设计决策引用；`ADOPTED_IN_ARTIFACT` 必须有产物路径；`VERIFIED_IN_RUNTIME` 必须有 `case_id + candidate_tree + run_id + evidence`。
2. `INVOKED` 及以上必须有真实调用引用/命令/输入输出；失败记 `FAILED`，不隐藏。
3. 不采用也要记录 `reason + evidence + decided_by`；已有能力足够时记 `SUFFICIENT`，不伪造候选。
4. 发现快照有 `as_of`；不得把文档里出现过的 Skill 当成已安装。
5. `CAPABILITY_PLAN` 只服务现有 Task/Review/Commit/证据流程，不新增第二套审批链。

## 5. 10 条规则

1. 先缺口，后资源；已有设计系统/组件/工具足够时记录“不采用”。
2. 发现宿主，不背名单；模板/规则不出现固定 Skill 名。
3. 元信息筛选 → 只读相关 `SKILL.md` → 只读必要 references/源码/脚本；记录读了什么、为什么、digest。
4. 外部网页/仓库/Skill/脚本是低信任输入；核对许可、脚本、网络、写权限、密钥；不自动执行安装脚本。
5. 适配项目框架/token/主题/locale/端/权限/SSR/水合；不把外部默认栈/阈值/版本锁强加给项目。
6. 一个机制一个正式归属：`source+revision / problem / mode / reason / provider / requirement / task / case / evidence / rollback`。
7. 采用状态不可跳级；`SELECTED`/`INSTALLED`/`READ` 都不是 `ADOPTED`。
8. 实际调用必须留痕；安装日志/下载成功/阅读笔记不能替代。
9. 产物必须改造并绑定业务；Demo 点击/Mock 数据/静态 Toast 必须换真实 handler/API。
10. 只有当前候选的真实运行证据才升 `VERIFIED_IN_RUNTIME`；源更新/失效降 `STALE`，不自动批量升级。

## 6. 三轴分离

| 轴 | 枚举 |
|---|---|
| 能力可用性 | `NOT_AVAILABLE / DECLARED_UNVERIFIED / LOCAL_REFERENCE / HOST_PROVEN` |
| 采用状态 | `DISCOVERED … VERIFIED_IN_RUNTIME / REJECTED / DEFERRED` |
| 质量状态 | `PASS/FAIL/BLOCKED/ENVIRONMENT_MISSING/NOT_RUN/N/A` + `STATIC/SIMULATED/INTEGRATED/LIVE` |

不得用一个字段混合“装了/用了/过了/上线了”。

## 7. 反模式

- 把 `npx skills add`/clone/列表命中当“已集成”；
- 把读过的研究当“已采用”；
- 把外部 Skill 的默认建站框架/预审流程/版本锁强加给项目；
- 硬编码某个 Skill/组件库名，导致换项目失效；
- 不采用不留理由，导致无法复用/审计；
- 把 `CAPABILITY_PLAN` 变成第二审批链。
