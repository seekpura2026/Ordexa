# 证据与执行引擎合同（规范 05/07/09.2）

> 参考实现用于抽取机制；任何宿主可用等价工具实现同一逻辑职责；不能以“有 orchestrator 脚本”证明执行过。
> 本文件只定义逻辑职责、证据形状与失败边界，不复制任何参考包的规模或实现。

## 1. 控制面十类逻辑职责（规范 09.2）

| 职责 | 最小产物/证据 |
|---|---|
| 事实与覆盖解析 | 项目真源、Delta、追踪图、COVERAGE 全链 |
| 双向影响/选测 | 产品发现 + 系统发现、impact_profile、quality_selection |
| 宿主与 Skill 探测 | 14 类能力状态、CAPABILITY_PLAN、真实调用引用 |
| Task/START 状态与授权 | STATE/STARTS/TASKS、AUTHORIZATION、锁/租约 |
| 真实测试执行 | Runner 子进程、退出码、JUnit、Trace、日志 |
| 业务 Oracle | 服务端/DB/事件/设备/另一角色回查 |
| UX/视觉验收 | UX case、真实截图、axe/键盘/几何、Review A |
| 双审与证据绑定 | 默认两次宿主原生独立子 Agent 调用/两个上下文、同一 candidate_tree、真实宿主回执；不要求跨厂商或签名，高风险另加独立主体 |
| Fresh/Release | 同制品、Fresh/Staging/RC/授权生产/Smoke |
| Handoff/恢复 | resume point、外部副作用、失败补偿、STOP |

## 2. 协调器逻辑职责

协调器是**逻辑角色**，可由宿主原生工具/CI/脚本实现，不要求特定语言或框架。

1. **状态与证据在源码仓库之外**：运行状态/证据目录不得位于目标 repo 内；避免测试写源码树、泄漏密钥。
2. **preflight**：目标 Git 干净、依赖/命令存在、授权范围/预算、环境/Provider、高危 allowlist、Reviewer/Integrator 独立配置；缺一项 → BLOCKED/ENVIRONMENT_MISSING，不静默继续。
3. **隔离写集**：每 Task 独立 worktree/写集；共享 Schema/迁移/锁文件/测试 DB/端口/设备串行；scope 越界 → FAIL。
4. **TDD 由宿主执行，不由 Agent 自报**：
   - RED：必须新增失败测试；命令真实执行且断言失败；缺依赖/命令不存在不算 RED；
   - 测试文件哈希在 RED 后冻结；GREEN/REFACTOR 不得改/删 RED 测试；
   - GREEN 跑同一批断言并通过；REFACTOR 保持通过；
   - 每阶段保留命令、退出码、JUnit、候选身份；最后只允许一个 Task Commit。
5. **独立审查**：默认两次宿主原生独立子 Agent 调用、两个不同审查上下文；无原生子 Agent 时用不同执行上下文的独立审查调用或获授权其他主体。审同一 candidate SHA；不得修改被审工作树；回执绑定 diff digest、测试收据、SHA；人类可读 APPROVE 不是唯一授权。同一上下文自扮 A/B 无效；签名/独立账号只用于高风险或生产审查。
6. **验收套件由工作项推导**：API/页面/实体/事件/设备/AI/数据/CLI 等工作对象决定必需 suite；风险域（资金/权限/迁移/恢复）追加专项；不能每个 Task 固定跑同一套。
7. **证据格式校验**：
   - JUnit：非空、无 failure/error/skip、必需 kind 由**不同 testcase**覆盖；
   - Trace：可解析 Playwright ZIP，含 trace + network、完成动作与真实 HTTP 响应；限制 zip 大小/条目；
   - 工件：manifest 绑定 source SHA/suite、路径不得逃逸、逐文件 SHA256；
   - LIVE：独立 verifier/签名回执、pinned executable、source SHA/suite/business state、check kind、≤5 分钟新鲜度；未启用 Provider 不要求 LIVE。
8. **合并与合并后复验**：合并后在被审 SHA 的 detached worktree 重跑集成测试；HEAD/工作树变化 → 证据失效；已合并失败只允许新修复提交，禁止盲目重合并。
9. **有界重试与恢复**：重试只针对未合并候选；默认 1–3 次；已合并/可能合并 → fail closed；中断从 Git/依赖/回执/外部副作用重建，不重放未知支付/发布。
10. **Secret 隔离**：Agent 环境变量 allowlist；阻断 Provider/生产密钥；日志脱敏；证据目录权限受限；不把密钥写入任务卡/截图/提示词。

## 3. 证据最小校验

| 证据 | 必须拒绝 |
|---|---|
| JUnit | 空/零用例、全 skip、failure/error、单个 testcase 冒充多个 kind、旧报告 |
| 浏览器 Trace | 任意 bytes 冒充 ZIP、无 trace/network、无完成动作、无 HTTP 响应、zip bomb |
| 工件 | 绝对路径/`..` 逃逸、空文件、SHA 不符、缺必需 kind |
| LIVE 回执 | 本地 dict 自签、无独立 verifier、source SHA/suite 不符、超 5 分钟、未认证 callback、未验证设备身份 |
| 代码/候选 | 测试后改源码、HEAD 漂移、候选 tree 与 Commit tree 不同、build inputs 不同 |

## 4. 失败分类、重试与恢复

失败分类至少：`CODE / ASSERTION / ENVIRONMENT / PROVIDER / SECURITY / DESIGN_CONFLICT / FLAKY / UNVERIFIED`。

- 保留首轮真实结果；定位身份、条件、反例；修复源头后有限重跑。
- 禁止无限重试、全 skip、删断言、放宽阈值、旧缓存冒充通过。
- 支付/资源/发布等**未知副作用**：先查权威源与幂等/补偿记录，不清楚是否成功时不得盲目重试。
- 已合并失败：新建修复 Task，禁止无控制覆盖已交付证据。
- 续工：从受保护账本、Git/环境、原始证据、handoff 恢复；校验租约/前置条件/半完成写入/已审候选是否失效。

## 5. 静态审计边界

结构审计当前**可以**检查：JSON 合法、ID 唯一、计数/引用、状态冲突、Task capsule 存在、builder/reviewer 标签不同、scope 与受保护路径/共享测试冲突、manifest/evidence index 引用、未伪造进度。它**不能**检查证据内容是否真实、Reviewer 是否独立、Commit Tree 是否同源、测试是否真的运行。

它**不能**证明：真实命令执行、断言质量、浏览器/DB/设备后置、Reviewer 真正独立、制品已部署。输出必须标 `kind: STRUCTURE|CONTRACT|MIXED`、`evidence_level: STATIC`、`audit_class: LINT_ONLY`、`can_close_task/start/release: false`；不得签发 DONE/GO/LIVE。

## 6. 常见缺口（不能照搬）

- 产品代码 `NOT_IMPLEMENTED`；真实 Agent/模型 `NOT_RUN`；LIVE 测试 `NOT_RUN`；Release `HOLD`。
- UX 是 `DESIGN_ONLY_NO_BROWSER_SCREENSHOTS`，无 Figma/视觉签核、无真实用户研究；无 tokens/components/states/content/prototype_refs。
- 没有动态 Skill/组件采用账本；没有前端原型/设计输入合同。
- 固定 START/Task/API 数量不作为模板；静态审计/引擎测试不能替代产品验收。
- `manual_acceptance_required=false` 不能替代规范要求的 A/B 双审与专业 UX/视觉审查。
- 多版本号/长状态字符串易混淆，不能复制。

## 7. 在 skill 中的使用

- 默认按本文件定义逻辑职责与证据形状；项目可用 CI、脚本、宿主原生工具实现等价能力。
- 没有真实 Runner/Reviewer/Git/业务 Oracle 时，保留 `NOT_RUN/BLOCKED/ENVIRONMENT_MISSING`，不得用静态审计升级完成状态。
- `checks/onepack.py verify` 做结构与负例检查，自标 `STATIC`；历史包只读；产品门禁仍由真实执行与独立审查决定。
- 多路施工/子 Agent 按 `references/multi-path-execution.md`：一个 Task 仍一个最终候选/Commit/一组正式 A/B；本地参考控制面不等于目标宿主集成。

## 8. v6.2 证据工具（宿主执行，不是产品验收）

| 工具 | 输入 | 真实执行 | 拒绝的伪造 |
|---|---|---|---|
| `execution_journal.py` | `EXECUTION/JOURNAL.jsonl` | 追加/校验/重放/断尾恢复 | 改旧行、跳 seq、断链、重复 event_id、state head 漂移 |
| `test_history_check.py` | `EXECUTION/TEST_HISTORY.json` | 摘要、Git 跟踪、Python AST、字节守卫 | 改写旧测试/夹具/helper、换测试节点、未跟踪夹具 |
| `runtime_surface_check.py` | `EXECUTION/RUNTIME_SURFACE.json` | 运行项目 `inventory_command` | 静态 schema 冒充活路由、隐藏/重复/空方法、OpenAPI 漂移、身份过期 |
| `build_receipt.py` | `EXECUTION/BUILD_RECEIPT.json` | 运行构建命令并记录产物/锁 | 旧提交回执、非零退出、产物缺失 |
| `ownership_check.py` | `EXECUTION/OWNERSHIP_MATRIX.json` | 计划/验收/矩阵交叉检查 | 孤儿 owner、重复 id、未登记 acceptance |

命令示例：

```bash
python3 -I scripts/execution_journal.py verify --root .
python3 -I scripts/test_history_check.py final --root .
python3 -I scripts/runtime_surface_check.py verify --root . --commit "$(git rev-parse HEAD)"
python3 -I scripts/build_receipt.py --root . --command "pnpm build" --artifact apps/web/dist
python3 -I scripts/ownership_check.py verify --root . --require
```

这些工具只证明命令在宿主真实运行、证据与当前提交/运行身份一致、历史未被静默改写；它们不运行产品验收，也不替代独立 Reviewer。静态审计不能把 `NOT_RUN` 升级为完成。
