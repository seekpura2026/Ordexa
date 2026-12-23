# AI、安全与非功能专项（按形态启用）

> 对应规范 03.4–03.6、06.7。不是所有项目都装全部专项；按 `SHAPE.json` 的 `ai.used`、`identity`、`data`、`device`、`observability` 判定 R/C/N。
> 本文件只给合同形状与门禁，不给通用阈值。

## 1. AI / Agent / RAG

### 必需合同

| 对象 | 字段 |
|---|---|
| 用途/风险 | `use_case / risk_level / human_review / 禁止行为` |
| 模型/提示 | `model_id / version / prompt_id / prompt_version / temperature / max_tokens` |
| 数据/检索 | `corpus_ref / source_digest / permission_scope / freshness / citation_required` |
| 工具 | `tool_id / permission / input_schema / output_schema / side_effect / idempotency / approval` |
| 输出 | `structured_schema / refusal_policy / injection_policy / content_safety` |
| 成本/延迟 | `token_budget / cost_budget / latency_budget / cache / fallback` |
| 评测 | `dataset_id / version / cases / metrics / baseline / run_id` |
| 人审 | `reviewer_role / trigger / queue / SLA / audit` |

### 评测族

正常、边界、冲突、长上下文、未知事实、恶意提示注入、检索污染、工具失败、工具越权、重复请求、成本爆发、延迟退化、模型/提示/索引版本漂移、回退/降级。

### Oracle 分离

- 结构化输出合法 ≠ 事实正确；
- 事实/引用 ≠ 权限正确；
- 模型评分 ≠ 工具可调用；
- 高风险内容/财务/健康/法律/身份判断 ≠ 可无人审自动执行。

### 门禁

- `ai.used=true` → `AI_EVAL` 不得 N/A；缺模型/账号 → `ENVIRONMENT_MISSING`，不是 N/A。
- AI 改变外部业务对象必须经后端授权/状态机/幂等；自然语言不能直接写库/资金。
- 线上漂移需监测/灰度/熔断/回退到已知配置。

## 2. 安全 / 隐私 / 供应链

### 设计期

- 数据分类、威胁建模、最小权限、对象级/跨租户授权；
- 上传类型/魔数/恶意内容/隔离；注入/SSRF/CSRF/CORS；Webhook 签名/重放；密钥/依赖/license；SAST/SCA/容器/IaC；提示注入/工具滥用；
- 生产账户/数据/代码归属；合成数据/清理；`REQUIRES_SPECIALIST_REVIEW`。

### 行为合同

每个敏感动作：`actor / object / action / allowed_roles / deny_semantics / audit / rate_limit`。
关键负例：越权路径、共享链接转授权、撤权缓存、Webhook 假签名/重放、上传后恶意内容、日志泄漏。

### 门禁

- 安全负例必须真实运行；扫描器绿灯 ≠ 无风险。
- 法律/行业结论不由 Agent 自签；未关闭的 `REQUIRES_SPECIALIST_REVIEW` 阻断受影响 Release。
- secret 不写入包、日志、提示词、截图。

## 3. 性能 / 可靠性 / 成本 / 可观测

### 预算

按关键旅程分别定义：`P50/P95/P99 / 错误率 / 吞吐 / 并发 / 队列延迟 / CPU/内存 / 上传/媒体 / AI token 成本 / 缓存 / 搜索 / SLO/SLI / RTO/RPO`。
阈值由业务风险、设备、流量、预算决定；不得全项目固定同一毫秒/并发数。

### 故障

故障域、超时/熔断/退避、降级/重试风暴保护、关联 ID、日志/指标/Trace、告警责任、备份恢复、发布/回滚、成本/容量、退役/删除。

### 门禁

- 每个关键旅程有成功/错误预算和用户可见恢复行为；
- 性能优化不得返回过期价格或跳过授权；
- 监控能从一次用户动作关联到服务/事务/Job/外部回执；
- 无环境/账号 → `NOT_RUN/ENVIRONMENT_MISSING`，不写 `LIVE`。

## 4. 适用性

| 形态 | AI | 安全 | 非功能 |
|---|---|---|---|
| 全栈 Web | 有 AI 则 R | R | R（旅程预算/告警/恢复） |
| 纯前端 | 调用外部 AI 则 C | R（CSP/XSS/依赖） | C（Core Web Vitals/RUM） |
| 后端/CLI | 有 AI 则 R | R | R（延迟/吞吐/恢复） |
| 移动/桌面 | 有 AI 则 C | R（宿主权限/安全存储） | R（电量/弱网/启动） |
| AI/Agent | R | R | R（成本/延迟/漂移） |
| 数据 | 有 ML/语义搜索则 C | R（行列权限） | R（新鲜度/SLA/容量） |
| IoT | 边缘 AI 则 C | R（设备身份/OTA） | R（长稳/断连/车队） |

## 5. 反模式

- 用 LLM 自评替代事实/权限/工具 Oracle；
- 用一次人工试用替代 eval 集；
- 用扫描器绿灯替代对象级负例；
- 用通用阈值替代按旅程预算；
- 缺模型/设备/环境却写 N/A 或 PASS。
