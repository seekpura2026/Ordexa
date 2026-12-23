# 工程工具组合与证明边界（候选 Provider，不是依赖清单）

> 规范 02.3 / 06 / 07 / 08 / 09.2。工具是**候选 Provider**，不是项目默认技术栈；是否采用由 Task 风险与真实缺口决定，记录在 `CAPABILITY_PLAN`。
> 本文件只回答：某类工具**能证明什么、不能证明什么、缺什么证据不能算采用**。
> 11 个 Agent/工程方法参考项目的逐项研究、差距与吸收顺序见 `references/framework-research.md`。

## 1. 定性规则

| 说法 | 需要的证据 | 不够的写法 |
|---|---|---|
| 已安装 | `package.json`/锁文件/版本、配置文件、可执行入口 | README 提到、文档示例、Markdown 命令 |
| 已接入 | 真实调用引用、命令、输入输出、run_id | 装包成功、`--version` 通过 |
| 已采用 | `CAPABILITY_PLAN` 状态 + 产物路径 + 运行 case | 读了文档、选了候选 |
| 已验证 | 当前候选 Tree + 真实环境 + 断言/Oracle + 证据 | 本地参考、静态检查、Mock |
| 已交付 | Release 记录 + 同制品 + Staging/RC/授权/Smoke | Task DONE、CI 绿、截图 |

**不要用一个“工具清单”当工程保障体系；工具只覆盖它实际运行的那一层。**

## 2. 前端 / UX 工具与检测面

| 工具/检测面 | 能证明 | 不能证明 | 采用模式 |
|---|---|---|---|
| Playwright | 真浏览器行为、Trace/网络/截图/多状态、跨页流程 | 业务规则、服务端授权、数据正确性 | `OPTIONAL_PROVIDER`；受影响 Web Task 才要求 |
| axe-core | 自动可访问性子集（语义/ARIA/对比度等） | 完整 WCAG、屏幕阅读器体验、认知可用性、审美 | `OPTIONAL_PROVIDER`；必须配键盘/焦点与人工检查 |
| Lighthouse CI | Lab 性能、Core Web Vitals、SEO、部分 a11y | 真实用户性能、业务正确性、交互质量 | `OPTIONAL_PROVIDER`；预算型项目选用 |
| Storybook | 组件状态、交互、复用文档 | 页面/业务 Journey、真实 API/DB | `OPTIONAL_PROVIDER`；组件库项目选用 |
| Chromatic | 组件视觉回归、评审工作流 | 全页/跨端/业务正确性、a11y | `OPTIONAL_PROVIDER`；托管服务需许可/成本 |
| Cypress | E2E 备选 | 与 Playwright 同时重复建设无额外价值 | `OPTIONAL_PROVIDER`；二选一，不双栈 |
| 视觉 diff | 已批准基线的回归 | 首次设计批准、审美正确、业务正确 | 技术族；基线来自同候选真实截图 |
| DOM BoundingBox / ComputedStyle | 几何、溢出、遮挡、点击落点、实际样式 | 语义、业务结果、视觉方向 | 技术族；V02/V04 |
| Accessibility Tree | 角色/名称/状态/语义结构 | 真实 AT 体验、认知可用性 | 技术族；V12 |
| Keyboard / Focus | Tab 顺序、焦点陷阱、ESC、错误焦点 | 屏幕阅读器全体验 | 技术族；必须手工/自动结合 |
| Responsive / 多视口 | 真实布局/折行/溢出 | 真机性能/触控/宿主能力 | 技术族；模拟器 ≠ 实机 |
| 真实浏览器 Trace | 操作、网络、错误、性能轨迹 | 服务端/DB/事件最终态 | 证据；需 Oracle 补后置 |
| API + DB + Event 回查 | 界面动作是否真实落库/发事件/可回查 | 用户理解、审美、业务策略 | `BUSINESS_ORACLE`；不可用 Toast 替代 |

**组合原则**：Playwright + axe + 视觉回归 + Lighthouse 是常见**前端基线**，不是完整质量体系；还必须有业务 Oracle、服务端权限、真实数据、键盘/焦点、响应式、错误/恢复、独立 Review A。没有 UI 的形态不强行安装这些。

## 3. 后端 / 数据 / 安全 / 运行

| 工具/机制 | 能证明 | 不能证明 | 采用模式 |
|---|---|---|---|
| API/Contract Tests | 请求/响应/错误码/权限合同 | 业务最终态、UI 可用性 | 技术族；按 API 形态 |
| Property-based / Fuzz | 边界/不变量/异常输入 | 业务语义完整 | `OPTIONAL_PROVIDER`（如 Schemathesis） |
| DB/Transaction Tests | 约束、事务、并发、幂等、迁移 | 跨服务业务闭环 | 技术族；真实 DB，不用 Memory 替代 |
| Testcontainers | 真实 disposable DB/缓存/服务 | 生产配置/容量/网络 | `OPTIONAL_PROVIDER` |
| Fault Injection | 超时/重试/死信/恢复 | 生产真实故障 | 技术族；高风险/异步适用 |
| Semgrep / Trivy / Snyk | 代码模式/依赖/镜像/secret 风险 | 无漏洞、业务安全、已修复 | `OPTIONAL_PROVIDER`；发现需 triage/fix |
| OWASP/NIST 检查表 | 风险覆盖提醒 | 合规认证/实际安全 | 方法/检查表；不是自动通过 |
| OpenTelemetry / 日志/指标/Trace | 运行可观测、关联 | 业务正确性 | `OPTIONAL_PROVIDER`；配置 ≠ 观测有效 |
| Fresh/Staging/RC/Smoke | 环境级真实运行 | Task 逻辑正确、生产长期稳定 | Release 门禁；按形态映射 |
| Git + SHA256 | 版本/内容完整性 | 抗同权限篡改、独立签名 | 证据身份；高风险才加签名/保护域 |

**安全工具边界**：扫描通过不等于安全；扫描发现不等于已修复；依赖漏洞需结合可达性/利用条件/补偿；生产 GO 仍需授权与真实环境证据。

## 4. Agent / 工程方法

| 来源 | 规范处置 | 实际含义 |
|---|---|---|
| Superpowers | `METHOD_ADOPTED` | 吸收 TDD、系统 debug、隔离 worktree、独立 review、完成前验证；不新增第二套 Commit/Review |
| Spec Kit | `METHOD_ADOPTED` | 规格→计划→Task 的收敛；不建第二套 constitution |
| OpenSpec | `METHOD_ADOPTED` | 吸收变更生命周期（proposal/delta/design/tasks → validate → archive，`changes_check.py`）；不是安装依赖 |
| BMAD | `METHOD_ADOPTED` | 专业责任视角；不声称固定数量真实模型 |
| GSD | `PATTERN_TO_VALIDATE` | 状态/续工/阶段冻结模式；不是完整项目集成 |
| mini-SWE-agent | `METHOD_ADOPTED` | 最小 Agent-Computer Interface、真实命令迭代 |
| Aider Repo Map | `PATTERN_TO_VALIDATE` | 仓库符号摘要；静态 import ≠ 业务影响图 |
| LangGraph | `PATTERN_TO_VALIDATE` | 持久状态/恢复语义；不强制引入框架 |
| MCP | `METHOD_ADOPTED` | 工具/资源信任边界与权限；不是 Agent 框架 |
| Anthropic Skills | `METHOD_ADOPTED` | 渐进式 Skill 发现/加载/采用；不是“装了就好” |
| Agent Eval Harness | `METHOD_ADOPTED` | 用负例审计验收器本身；不证明产品 |

这些是**方法/模式**，不是 11 个必须安装的运行依赖；采用状态仍按 `CAPABILITY_PLAN` 记录。

## 5. 五层模型的正确用法

“需求与施工 / 前端与体验 / 后端与安全 / Agent 与审查 / 交付与运行”可以作为**覆盖检查表**，但不能直接当门禁层级：

- 每层必须有 owner Task/START、产物、证据、判定与 N/A 理由；
- 同一能力不要重复建设（Playwright + Cypress、A/B + Review Panel、两套状态账本）；
- 五层之外还要有：证据/反作弊、发布授权、供应链、数据治理、隐私/法务、可观测/DR；
- 层内工具是候选，层间交接靠 `CASE → EVIDENCE → REVIEW → COMMIT → RELEASE`，不是靠工具名。

## 6. 参考包核对结论

- 规格/施工包可以没有 `package.json`/锁文件/真实测试运行；`playwright` 出现在 Task 文档中不等于已安装。
- 有依赖清单但产品目录为占位时，仍是合同/控制面，不是产品 E2E。
- 执行器/合同测试 PASS 不能替代产品测试；没有真实 Runner/浏览器/DB/Provider 证据时，只能标 `STATIC/NOT_RUN`。
- 工具清单只能写成“要求/候选/借鉴”；要证明采用，至少需要依赖锁、测试配置、CI 运行、JUnit/Trace、`CAPABILITY_PLAN`、`DEPLOYMENT_INVENTORY` 与真实环境证据。
