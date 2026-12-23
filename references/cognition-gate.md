# 认知门（Cognition Gate）— 借鉴 AOCI-CODE 的受治理认知循环

> 目的：让“读过施工包”成为可验证事实，而不是 agent 的自我声明。
> 施工包可以很完整，执行 agent 仍可能只读任务标题就开工；上下文压缩后，它也可能把摘要当成系统认知。AOCI-CODE 用机器治理解决这个问题，本 skill 采用它的循环，不采用它的产品依赖。

## 1. 研究对象

- 项目：`aoci-spec/aoci-code`，v0.2.0-rc4，Go 单二进制 + 本地 MCP stdio server。
- 定位：给已有代码库/数据库生成 Git 版本化的“代码认知索引”，让 coding agent 在改代码前先读整个系统。
- 它不是 PRD 解析器，也不是 Task/START/验收/发布系统；它解决的是“agent 当前是否可靠地知道这个系统”。

AOCI 的关键机制（已读源码与公开契约）：

| 机制 | 做法 |
|---|---|
| Whole-Index | Root + Meta + Code + Database Volumes；每个受管对象一条 FRAS 条目 |
| FRAS | `F` 职责、`R` 必须一起读的关系、`A` 对外契约、`S` 不能从代码推断但绝不能破坏的约束 |
| Tag | 层/域/重要性/规模等紧凑坐标，机器校验字典，模型决定语义 |
| Managed Scope | 每个对象一个角色：`index` / `observe` / `exclude`；scope change 走审批 |
| Baseline | 源、索引、数据库绑定的指纹；索引与源不一致即 `stale` |
| Machine plan, model semantics | 机器发目标/批次/摘要，模型写 F/R/A/S；机器不生成业务语义 |
| Overview + Attestation | 分块交付完整索引；抽样 challenge（10 条，80% 通过，最多 1 个身份错误，core-F Jaccard ≥ 0.6）；回执绑定 index/entry-sequence 摘要 |
| Refresh generation | 初始、上下文压缩、阶段转换各有 generation；已知压缩后必须完整重载并重签 |
| Capacity stop | 索引大于宿主上下文时停止重载，回执标 uncertain，任务转为 source-bound，不再循环重试 |
| Maintain | 源达到最终稳定状态后调用一次；机器发受影响目标，模型更新条目，CAS/原子写/ledger/recovery 后回到 `aligned` |
| Terminal proof | 最后一批 Apply 直接带 Verify/Check/Guide 的终态证明；不把“绿”当语义正确 |
| Authority boundary | 索引不是业务真源；源、测试、合同、账本仍是真源；机器只证明结构与治理条件 |

这十项里，真正解决“agent 答不答应”的是 **Overview → Challenge → Attestation → Receipt → Gate**，以及 **压缩后重载**。单纯写一份更长的规范不会产生这个效果。

## 2. 本 skill 采用什么

施工包阶段还没有业务代码，不能假装已经有 AOCI 的代码索引。本 skill 采用同一循环，把“系统”换成“当前 START 的施工合同”：

1. **机器发 brief**：`onepack` 从有效计划、Task capsule、Acceptance、合同派生一份 scope 内的 `COGNITION BRIEF`。它是**派生投影**，不是第二真源；`authority=DERIVED_PROJECTION_NOT_SOURCE`。
2. **模型读 brief**：`cognition brief --start <START>` 输出 F/R/A/S 形式的紧凑视图；每个对象都有 `F`（可观察结果）、`R`（依赖/合同/对象）、`A`（写路径/测试/验收命令）、`S`（不变量/回滚/停止边界）。字段按 AOCI 的密度校准收敛：F ≤ 160 字符，R ≤ 8 项/360 字符，A ≤ 6 项/400 字符，S ≤ 8 项/600 字符；brief 同时绑定每个 `source_ref` 的 `sha256`，源文件一变，回执即失效。
3. **机器抽样 challenge**：`cognition challenge --start <START> --write` 生成 challenge，只给对象身份，不给答案；绑定 `brief_digest` 与交付文本的 `brief_sha256`。
4. **模型回答，机器评分**：`cognition attest --start <START> --answers <file> --write` 用与 AOCI 相同的口径评分：
   - challenge 10 条（scope 不足 10 条时取全部）；
   - 通过线 80%；
   - 对象身份错误最多 1 个；
   - core-F 采用规范化 token 的 Jaccard ≥ 0.6，允许复述，不允许拿另一个对象的 F 冒充；
   - R/A/S 也必须回答：对 brief 中非空的每个轴，按目标项 recall **和** precision 计算（默认 `core_ras_similarity=0.6`），关系、动作/契约、约束/状态三类都要读到；只答 F 的对象记 `CORE_RAS_MISMATCH`。
   - 只答 F 或把全 brief 的轴合并进每个对象都不能算 RELIABLE；至少一个对象有非空轴，且所有有轴对象都必须通过该轴的 recall/precision 下限（`require_ras`）。
   - 评分分别输出 `coverage_percent`（F+R/A/S 全通过的对象比例）与 `ras_percent`（R/A/S 轴平均 recall），`RELIABLE` 仍要求对象通过率 ≥ 80%、身份错误 ≤ 1。
5. **回执绑定精确版本**：receipt 同时绑定 `plan_digest`、`brief_digest`、`challenge_digest`、`brief_sha256`、评分与结果。计划、Task 或合同一改变，旧回执立即失效。
6. **start/dispatch 门禁**：`onepack start` / `dispatch` 只有在存在该 START 的 `RELIABLE` 回执且摘要与当前 brief 一致时才继续；否则返回 `COGNITION_RECEIPT_MISSING` 或 `COGNITION_RECEIPT_STALE`。
7. **压缩后重载**：handoff 只保留 `cognition_receipt_id`、摘要和 `cognition_reload_required=true`；不得携带 brief/索引正文。上下文压缩后必须重新 `brief → challenge → attest`，不能复用摘要或旧回执。
8. **变更后维护**：计划、Task capsule、Acceptance 或合同变化后，brief 摘要变化；下一次 `start` 会要求新回执。执行的 Task 在最终稳定状态后用 `cognition attest --event PHASE_TRANSITION`（或新的初始回执）记录，避免把中间态当成已完成认知。
9. **容量停止**：当 brief 超过宿主上下文时，允许 `source-bound` 继续，但回执标 `UNCERTAIN`，不得声称完整系统认知；高风险 START 必须完整重载。
10. **权威边界**：brief 不是 PRD/合同；F/R/A/S 与机器评分只证明“读到了、记住了、版本对上了”，不证明业务语义正确，也不关闭 Task/START/Release。回执是治理记录，不是密码学证明；有写权限的 agent 仍可伪造记录，所以它和证据门禁、独立 Review、真实运行一起使用。

## 3. 数据与命令

包内文件：

```text
EXECUTION/COGNITION_CONTRACT.json   机器合同：brief_version、challenge_size、pass_percent、core_f_similarity、core_ras_similarity、require_ras、scope、plan_digest
EXECUTION/COGNITION_RECEIPTS.json   回执账本：每 START 的回执、generation、结果
state/cognition/brief-<START>.md    本次交付的 brief 正文（--write 时）
state/cognition/challenge-<START>.json  本次 challenge（--write 时）
```

命令：

```bash
python3 -I checks/onepack.py cognition brief --root . --start START_00
python3 -I checks/onepack.py cognition challenge --root . --start START_00 --write
python3 -I checks/onepack.py cognition attest --root . --start START_00 --answers answers.json --write
python3 -I checks/onepack.py cognition status --root .
python3 -I checks/onepack.py start START_00 --root .
python3 -I checks/onepack.py dispatch START_00 --root . --write
```

回答文件：

```json
{
  "challenge_id": "COG-...",
  "brief_digest": "sha256:...",
  "brief_sha256": "sha256:...",
  "run_id": "agent-run-42",
  "agent": "builder-context-A",
  "event": "INITIAL",
  "answers": [
    {"object_id": "T01",
     "core_f": "登录成功后建立会话并进入工作台",
     "R": ["Session 合同", "User 对象"],
     "A": ["src/auth/", "tests/auth/", "acceptance:A-T01-1"],
     "S": ["未授权不得建立会话", "失败可回滚"]}
  ]
}
```

评分结果写入 `EXECUTION/COGNITION_RECEIPTS.json`（含 `ras_percent`/`ras_floor`/`ras_objects`）；`RELIABLE` 才开 `start`/`dispatch`，`UNCERTAIN` 保留为诚实记录但不放行普通 START。

## 4. 状态与错误

| 状态/错误 | 含义 | 合法下一步 |
|---|---|---|
| `COGNITION_RECEIPT_MISSING` | 该 START 还没有回执 | 读 brief，跑 challenge，attest |
| `COGNITION_RECEIPT_STALE` | 回执存在，但 brief/plan 已变化 | 重新读当前 brief 并重签 |
| `COGNITION_RECEIPT_RESULT_INVALID` | 回执结果不是 RELIABLE/UNCERTAIN | 修正回执账本 |
| `COGNITION_RECEIPT_UNKNOWN_START` | 回执指向不存在的 START | 删除或重绑 |
| `COGNITION_BRIEF_BUILD_FAILED` | 计划/Task/合同缺失，brief 无法派生 | 先修包，再谈认知 |
| `COGNITION_BODY_IN_HANDOFF` | handoff 携带了 brief/索引正文 | 只保留回执身份、摘要、重载指令 |
| `COGNITION_RELOAD_FLAG_MISSING` | handoff 有回执但没有重载标记 | 设 `cognition_reload_required=true` |
| `COGNITION_CODE_INDEX_REQUIRED` | CODE 模式下的高风险 START 没有代码索引回执 | 先建立代码索引，再启动 |

## 5. 采用与不采用

采用：

- 机器发计划、模型写语义、机器校验治理的分离；
- Whole-Index 的“先读整体，再改局部”；
- challenge/attestation 回执与精确摘要绑定；
- 压缩后强制重载、容量停止、source-bound 诚实降级；
- 变更后维护、terminal proof、权威边界。

不采用：

- 把 AOCI-CODE 作为硬依赖：它是 FSL-1.1-MIT 的 Go 二进制 + 本地 MCP，需要安装、重启宿主、写 `AGENTS.md`/`.aoci/`；施工包阶段没有代码，装了也只能索引文档。
- 让机器自动生成 F/R/A/S：那是伪造语义；包阶段由计划/Task 合同派生，代码阶段必须由模型读源码后写。
- 把 brief 当第二真源：源、PRD、合同、账本仍是真源。
- 用“回执存在”冒充“验收通过”：回执只证明认知，不证明实现、测试、部署或发布。

## 6. 阶段路线

- **PACKAGE（当前）**：brief 从计划/Task/Acceptance/合同派生；每个 START 必须有 `RELIABLE` 回执才能 start/dispatch。
- **CODE（有真实代码后）**：包可声明 `cognition_contract.mode=CODE`；此时需要模型读源码后写对象级 FRAS 索引，机器只发目标、校验结构/摘要/CAS/回执；高风险 START 无代码索引回执即 `COGNITION_CODE_INDEX_REQUIRED`。
- **接盘既有系统**：优先评估 AOCI-CODE 的 Whole-Index/FRAS 作为读系统加速器；采用前审查许可证、写入范围、MCP 配置与 `AGENTS.md` 冲突。它仍不替代本包的 PRD 覆盖、Task/START、双审、证据和发布门禁。

## v6
- The brief/receipt binds `plan_digest`, `brief_digest`, `challenge_digest` and the current `source_round_digest`.
- `START_PACKET` carries the runtime receipt state; `PENDING` is explicit when no valid receipt exists.
- A source or plan change invalidates old receipts; re-attest before start/dispatch.
- Round and task epochs are part of the execution identity; do not reuse a prior epoch's receipt.
