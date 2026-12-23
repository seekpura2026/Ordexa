# 代码认知与 FRAS（借鉴 AOCI-CODE，不是硬依赖）

> 现行门禁与命令见 `references/cognition-gate.md`。本文只解释 Task 级 F/R/A/S 字段和采用时机；施工包阶段的 read-before-act 回执由 cognition gate 执行。
>
> 目的：让 Builder 在改代码前先读系统；让 Task capsule 携带“责任/必读/公开合同/不变量”，并在代码变化后保持索引与事实对齐。
> **适用性**：改代码/数据库的 Task `REQUIRED`；纯文档/设计/研究 Task `CONDITIONAL`（至少 F/R，A/S 可 N/A 并写理由）；纯规划/无代码 Task `N/A`。不要为了形式给每个 Task 硬塞 FRAS。

## 1. 借鉴什么

来自 AOCI-CODE 的可借鉴机制：

1. **FRAS 单条认知**：`F` 职责、`R` 必须一起读的对象、`A` 对外契约、`S` 不能从代码推断但绝不能破坏的不变量。
2. **Whole-Index**：模块/文件/数据库对象的整体索引，覆盖当前 diff 之外的上下文。
3. **Aligned state**：索引与代码/数据库的同步状态；变化后未重读 → `STALE`。
4. **Read-before-act / verify-after-change**：动手前读索引，验证后更新受影响条目。

不借鉴/不依赖：

- AOCI-CODE 是代码/数据库认知工具（CLI + 本地 MCP），不是 PRD 解析器；不能替代 PRD 覆盖、Task/START、双 Review、证据门禁。
- 不在没有真实代码时把 AOCI 当硬依赖；它现在只能索引文档，价值低。
- 不把 AOCI 写入的 `AGENTS.md`/`aoci*.txt` 直接覆盖本项目控制面；采用前需做许可证、写入范围、MCP 配置与冲突评估。

## 2. 在 Task 级怎么落

每个 Task capsule 增加 `## FRAS`：

- `F`：一个可观察结果，与 `observable_outcome` 一致。
- `R`：`PRD_INDEX` statement IDs / sections、对象/状态、政策/合同、相邻 Task、测试与证据。
- `A`：本 Task 新增/修改/必须保持的 API、命令、事件、页面、组件、SDK、数据库写主。
- `S`：资金、权益、权限、租户、状态、幂等、审计等不变量；每条绑定反例/账本断言。
- `index_ref`：`EXECUTION/FRAS_INDEX.json#<task_id>`。
- `refresh`：Task/PRD/代码变化后先重读 R/S，再更新 A/F；未重读即改 → `STALE`。

## 3. 包级台账

- `EXECUTION/FRAS_INDEX.json`：Task 数 的 F/R/A/S；`status=PRD_ALIGNED`。
- `EXECUTION/INDEX_ALIGNMENT.json`：PRD→Task 对齐；`status=PRD_ONLY`，`code_index=NOT_AVAILABLE`。
- 真实代码出现后，增加模块/数据库对象索引，状态改为 `CODE_ALIGNED`；代码变更未重读则 `STALE`。
- 该台账是**计划/认知索引**，不是实现或运行证据；不能用来关闭 Task/START/Release。

## 4. 采用时机

- **现在（PACKAGE）**：用 `cognition brief` 把 Task 的 F/R/A/S 派生给执行 agent，并用 challenge/attestation 回执放行 `start`/`dispatch`；不安装 AOCI。
- **有真实代码后（CODE）**：把 AOCI-CODE 作为可选 Provider 评估；先在分支试点，审查许可证/写入范围/`AGENTS.md` 冲突，再决定是否常驻。若不安装，则按 `cognition-gate.md` 的 CODE 模式由模型读源码写对象级 FRAS。
- **接管既有代码库时**：优先评估 AOCI 的 Whole-Index/FRAS，作为“读系统再改”的加速器；不替代本项目控制面。

## 5. 禁止

- 不把 AOCI 的索引当业务真源；业务真源仍是 PRD/合同/账本/服务端事实。
- 不把 `PRD_ALIGNED` 写成 `CODE_ALIGNED`。
- 不把索引存在写成实现/验收已完成。
- 不让 AOCI 的写入覆盖 `STATE.json`/`AUTHORIZATION.json`/`TASKS.json`/`COVERAGE.json` 等控制面。
