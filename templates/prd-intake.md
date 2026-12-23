# PRD Intake — `<project / PRD 版本>`

> 先完成本文件，再生成 `CHAIN-PLAN`/Task/START。PRD 是业务权威；本文件是提取与覆盖证据，不是第二套需求。
> 机器审计：`python3 -I checks/audit_package.py --mode prd`（输出 `STATIC`，不是产品验收）。

## 1. 输入身份

- PRD 文件 / 版本 / 行数 / sha256：
- 附件 / 链接 / 设计稿 / 旧系统 / 访谈：
- 业务 owner / 决策人 / 开放问题 owner：
- 缺失 / 不可读 / 冲突输入（`ABSENT/UNKNOWN`）：

## 2. 声明台账

| statement_id | class | text（贴近原文） | source_locator | user_job | invariant | surface/command | auth/data/event | observable | task_id | case_ids | coverage |
|---|---|---|---|---|---|---|---|---|---|---|---|
| REQ-... | MUST | | | | | | | | | | UNCOVERED |
| SHOULD-... | SHOULD | | | | | | | | | | UNCOVERED |
| NG-... | NON_GOAL | | | | | | | | | | N/A |
| OPEN-... | OPEN | | | | | | | | | | UNCOVERED |

## 3. 维度清单（R/C/N + 事实理由）

- 角色/用户/外部系统：
- 非目标：
- 业务对象/生命周期/状态机：
- 权限/对象级授权：
- 数据/持久化/迁移/保留/删除/备份恢复：
- 事件/异步/幂等/重试/死信：
- 第三方/Provider/支付/邮件/存储/设备：
- 安全/隐私/合规/性能/容量/可观测/成本：
- UX/设计方向/多端/i18n/a11y/内容：
- 运营/发布/回滚/退役：

## 4. 冲突、开放问题、假设

- `OPEN`（owner / 到期 / 阻断范围）：
- `ASSUMED`（假设 / 验证 case / Review 触发）：
- `CONFLICTS`（来源 / 选项 / 决策人）：

## 5. 覆盖门禁

- Must 总数 / 已归属 / 已映射 case / 仍 UNCOVERED：
- SHOULD/COULD 纳入/延后/拒绝：
- NON_GOAL 数：
- UNCLASSIFIED（必须为 0）：
- 无 oracle 的关键 user_job：
- 下一合法入口：`DRAFT / ASK_USER / CHAIN-PLAN`

## 6. 独立复核

- reviewer / 独立上下文：
- 原文核对范围：
- 发现（遗漏/冲突/不可测/过度推断）：
- verdict：`PASS / PASS_WITH_LIMITATIONS / REJECT`
- 回执 / evidence_refs：
