# 机读合同层（`CURRENT_SPEC/`）合同

> 目标：把 PRD 的业务意图编译成**可生成、可测试、可校验**的合同，让任何 Agent 不必读长文就能施工。
> PRD 仍是业务权威；`CURRENT_SPEC/` 是实现合同，不是第二套业务真源。
> **不是固定六件套**：由 `SHAPE.json` 逐项判 `REQUIRED / CONDITIONAL / N/A`。

## 1. 合同注册表

| 合同 | 内容 | 何时必需 |
|---|---|---|
| `CONTRACT_REGISTRY.json` | 合同索引：path/kind/authority/source/digest/status/owner_tasks/covered_statements | 任何 `CURRENT_SPEC/` 非空时 |
| `openapi.yaml` | 路径/方法/请求/响应/错误码/授权 | 有自有 HTTP/RPC API |
| `entities.json` | 实体、字段、类型、约束、关系、不变量 | 有持久化/领域对象 |
| `status_machines.json` | 状态、事件、守卫、副作用 | 有状态机 |
| `permissions.json` | 对象 × 动作 × 角色、拒绝语义 | 有多主体/对象授权 |
| `routes.json` | 页面/路由、角色、关键状态、journey | 有 UI/路由 |
| `components.json` | 组件 API/状态/变体/许可/采用 | 有 UI/组件 |
| `tokens.json` | 语义 token、主题/断点/对比度/来源 | 有视觉设计 |
| `states.json` | empty/loading/error/conflict/denied/unknown 等 | 有交互状态 |
| `content.json` | 文案 key/locale/占位/法务/长度/a11y 标签 | 有文案/多语 |
| `prototype_refs.json` | HTML/Figma/截图/录屏/Storybook 引用与采用决定；`authority=design_evidence` | 有原型/设计输入且保留或需外部引用；不保留时用 `INPUTS.retention`/`EXTERNAL_EPHEMERAL`，不强制文件 |
| `sql/` | `reference` 或 `migration`，必须标注 | 有关系型 DB |
| `ai/` | 模型/提示/检索/工具/eval/成本/人审 | 有 AI/Agent/RAG |
| `device/` | 协议/命令/遥测/配网/OTA/设备矩阵 | 有设备/IoT |
| `data/` | 源合同/管线/质量/血缘/SLA/回填 | 有数据/ETL/报表/搜索 |
| `cli|sdk/` | 命令/参数/退出码/stdio、SDK 公共 API/semver | 有 CLI/SDK/库 |

## 1.1 非文件型合同字段（仍写入 `CURRENT_SPEC/` 或项目合同）

- **architecture**：所有权、读写真源、同步/异步、事务、幂等、缓存、版本、跨组织授权、生命周期、性能、观测、部署单元、秘密、升级/恢复。
- **command**：输入 Schema、错误表、重试/超时、outbox/inbox、correlation ID、幂等键、补偿/恢复。
- **data-lifecycle**：保留/删除、对象存储、搜索索引、备份/恢复、迁移 expand–contract、回填/回滚。
- **release**：按 `SHAPE.release` 映射制品、环境、授权、Smoke、回滚；不要强造云。
- **prototype-observation**：`source_digest / retention / observed_at / coverage / can_prove / cannot_prove`；仅当原型未保留或只作观察时使用，不是业务合同。

这些字段不要求固定文件名，但必须有 owner、source_digest、status 与可执行验收。

## 2. 权威矩阵

每个合同文件必须写：

```json
{
  "authority": "authoritative | generated | design_evidence",
  "source": "PRD | user_decision | code | migration | design_input",
  "source_digest": "sha256:...",
  "generated_by": "script/command or null",
  "generated_at": "...",
  "contract_version": "v1",
  "status": "CURRENT | STALE | REVERIFY_REQUIRED"
}
```

- `authoritative`：人工维护、经评审；变更需 impact 分析。
- `generated`：由 PRD/代码/迁移/脚本生成；源变化必须重生成并更新 digest，否则 `STALE`。
- `design_evidence`：只用于 `prototype_refs`/设计观察；可证明交互意图，不证明业务规则或生产实现；不得当业务权威。
- `sql/reference`：只读参考，不得作为测试/迁移输入；`sql/migration` 才是真实迁移权威。
- 合同与 PRD 冲突：写 `CONFLICTS.md`（`sources / winner / resolution / resolved_by / at`），不静默改写。

### 2.1 `CONTRACT_REGISTRY.json`（必须）

每个合同文件在注册表里有一条记录，字段至少：

```json
{
  "path": "CURRENT_SPEC/openapi.yaml",
  "kind": "API",
  "authority": "authoritative",
  "source": "PRD",
  "source_digest": "sha256:...",
  "status": "DRAFT | CURRENT | STALE | REVERIFY_REQUIRED",
  "contract_version": "v0.1",
  "owner_tasks": ["T-P02", "T-P03A"],
  "covered_statements": ["PRD-BIZ-005", "PRD-CFG-039"]
}
```

- `DRAFT`：已写但未与代码/测试/DB 对齐；不得当实现证据。
- `CURRENT`：已评审、与来源和下游一致；变更需 impact 分析。
- `STALE`：来源/代码变化未重生成；不得用于 Task 验收。
- `owner_tasks` 与 `covered_statements` 为空 → 合同没有承接对象，不得 `CONTRACTS_READY`。

### 2.2 合同覆盖门禁（`CONTRACTS_READY` 的真正条件）

- 每个有 `A` 声明的 Task 至少有一个具体合同 ref；`PLANNED`/`DRAFT` 不是 `CURRENT`。
- 每个 UI surface 有 `routes/components/tokens/states/content/prototype_refs`，或逐项有事实理由的 N/A；`prototype_refs` 缺失输入时标 `ABSENT`/`NOT_TRIGGERED`，不是 N/A；有输入但不保留时标 `EXTERNAL_EPHEMERAL` + digest，不强制本地文件。
- OpenAPI `operationId` ↔ Task capsule `A` ↔ acceptance gate 三方可回指。
- typed/event/DB/permissions 的字段名与 OpenAPI 一致；不一致写 `CONFLICTS.md`。
- 只写了 S1/一个纵切的合同，不等于整包 `CONTRACTS_READY`；其余 Task 的合同状态必须逐项列出。

## 3. `CONTRACTS_READY` 门禁（按形态）

- `SHAPE.json` 的 `artifacts` 中所有 `REQUIRED` 合同存在且元数据齐全；`CONDITIONAL` 有触发与 owner；`N/A` 有理由与批准。
- `openapi.yaml` 的每个 path 有授权规则与错误码；`entities.json` 有主键/唯一约束/关系；`status_machines.json` 每个状态有 owner/副作用；`permissions.json` 覆盖 PRD 权限矩阵；`routes.json` 覆盖 PRD 页面/角色。
- UI 形态：`components/tokens/states/content/prototype_refs` 至少存在或逐项 N/A；`prototype_refs` 允许 `EXTERNAL_EPHEMERAL`（不保留）或 `NOT_TRIGGERED`（无输入）；状态覆盖 PRD 负例；设计方向已批准。
- AI/设备/数据/CLI：分别有 eval/device matrix/data quality/CLI 合同；不得用通用六件套替代。
- 交叉校验：OpenAPI path ↔ routes/permissions；entities ↔ SQL；status machines ↔ entities/actions；components ↔ tokens；states ↔ errors；content ↔ validation；prototype_refs ↔ routes/states。
- 首个触及该类合同的 Task 前必须完成 `CONTRACTS_READY`；链计划中必须有负责 Task。

## 4. 生成与漂移

- 优先从单一源生成：entities → SQL/OpenAPI schema；permissions → 授权中间件/测试矩阵；status machines → 状态机代码/测试；tokens → 主题/样式。
- 源变化（PRD/代码/迁移/设计输入）→ 受影响合同标 `STALE`，重新生成或人工复核；未复核不得用于 Task 验收。
- 手写合同必须由 Review B 检查与代码/迁移/设计输入的一致性；参考 Schema 不得冒充真实迁移。

## 5. 最小可行合同（首个纵切）

不必一次生成全部合同。按形态选最小集：
- 全栈 Web：认证/Workspace 的 3–5 个 endpoint + 对应实体/权限/状态机/路由/首批组件。
- 纯前端：首批 routes/components/tokens/states/content + mock contract。
- API/CLI：核心命令/endpoint + 错误/退出码 + 权限 + 持久化（如有）。
- AI：eval harness + 检索/权限 + 工具合同 + 成本/延迟。
- 数据：源合同 + 摄入/转换 + 质量/血缘 + 对账。
- IoT：协议/配比 + 遥测 + 命令/ACK + 设备矩阵。

后续 START 按同一格式扩展，禁止“先写代码后补合同”。

## 6. 反模式

- 手写 OpenAPI 与代码双份维护，无生成/校验；
- `sql/` 既当参考又当迁移；
- `entities.json` 没有约束/关系，只剩字段名；
- `permissions.json` 只有角色没有对象/动作/拒绝语义；
- UI 合同只有 routes，没有 components/tokens/states/content/prototype_refs；
- AI/数据/IoT 项目强行套六件套，缺 eval/质量/设备合同；
- 合同与 PRD 冲突不记录；
- 用合同存在证明功能完成；
- 只写了一个 START/纵切的合同，就宣称整包 `CONTRACTS_READY`；
- `CONTRACT_REGISTRY.json` 缺失，或 `owner_tasks/covered_statements` 为空；
- 把 `DRAFT/PLANNED` 合同当 `CURRENT` 去关闭 Task；
- 把临时 HTML 当合同、把 `prototype_refs` 标成 `authoritative`、或为“有合同”而强行复制源文件；
- 有原型但不保留时伪造本地 `prototype_refs.json`，或把 `EXTERNAL_EPHEMERAL` 写成 `CURRENT`。
