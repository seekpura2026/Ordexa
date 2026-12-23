# Release — `<release_id>`

> `PACKAGE_DELIVERED ≠ RELEASE_GO ≠ LIVE_VERIFIED`。本记录是 Release GO 的唯一入口；handoff 只能引用 `release_id`。
> **先按 `SHAPE` 判 `REQUIRED / CONDITIONAL / N/A`**：纯库/CLI/本地脚本/文档/设计不需要 Staging/Production Smoke；单机/私有化可无 Staging，但仍需 clean install/upgrade/rollback；N/A 必须有事实理由，不得用未运行冒充。

| 段 | 适用性 | 理由/触发 |
|---|---|---|
| 自动安装/部署 | REQUIRED/CONDITIONAL/N/A | |
| Fresh Local/Remote | | |
| Staging / RC | | |
| Production / Smoke | | |
| Post-release 30d | | |

## 制品身份

- **release_id / candidate_commit / git_tree**：
- **artifact_digest**（容器/包/二进制/静态产物）：
- **build_inputs_digest[]**（源码、锁文件、生成物、模型、配置 Schema）：
- **build_command / toolchain**：
- **可复现构建证明**（若平台重建）：
- **SBOM / 依赖 / secret 扫描**（适用）：

## 部署清单（DEPLOYMENT_INVENTORY）

- **inventory_digest / source_sha**：
- **实际启用的能力**（payments/email/feishu/mac/storage/ai/device/...）：
- **明确 DISABLED 的能力**：
- **核心配置探针**（域名/TLS/DB/迁移/Auth/Worker/存储/备份/监控）：
- **Provider 配置状态**：`NOT_CONFIGURED / CONFIG_READY_LIVE_NOT_VERIFIED / TESTED_SIMULATED / LIVE_VERIFIED / FAILED / DISABLED`
- **独立 live verifier / 签名回执**（仅启用能力）：
- **配置 ≠ 测试通过；模拟 ≠ LIVE**：

## 自动安装/部署合同

- **install_command / exit_code / run_id**：
- **start_command / health/readiness**：
- **lockfile digest / runtime / DB version**：
- **空数据存储证明**（新 DB/bucket/queue）：
- **迁移 / 回填 / 回滚 / 前滚**：
- **部署脚本**（`scripts/install|deploy|migrate|smoke`）：
- **幂等/可重入/日志/secret 脱敏**：
- **Fresh Local 与 Fresh Remote 是否独立**：

## LOCAL_FRESH

- **checkout commit / lockfile digest**：
- **空数据存储证明**：
- **安装/迁移/启动命令与退出码**：
- **核心读写/权限/负例**：
- **重启后同一对象回查**：
- **run_id / raw_log**：

## STAGING

- **environment_id / URL / 版本**：
- **部署的制品 digest**：
- **配置差异（与生产）**：
- **全局关键 Journeys / 角色 / 端**：
- **模拟 vs 真实 Provider**：
- **迁移 / 种子 / 回填**：
- **axe / 键盘 / 视觉 / Oracle 适用证据**：
- **run_id / Trace**：

## 全系统验证矩阵

| 维度 | 覆盖 | 证据 |
|---|---|---|
| surface（消费者/店长/店员/商家/平台/企业/Agent） | | |
| journey（内容→商品→报价→支付→履约→售后→复购） | | |
| role/permission（合法/越权/字段/租户/时效） | | |
| data/ledger（订单行/付款组/退款/佣金/积分/权益/对账） | | |
| provider（模拟/真实/未知/超时/重复回调） | | |
| nonfunctional（安全/隐私/a11y/性能/恢复） | | |

## 独立 RC

- **rc_receipt**：执行者 / 独立环境或新鲜上下文 / 调用引用 / verdict
- **覆盖的高风险项**：
- **发现与修复**：
- **RC 制品 digest**：

## 生产授权（硬门禁）

- **authorization_ref**（用户消息/工单 + 时间）：
- **授权范围 / 目标环境 / 账号**：
- **制品 digest / 时间窗**：
- **Release Operator**：
- **备份 / 恢复演练**：
- **回滚 / 前滚演练**（不可逆迁移必须）：
- **停止条件 / on-call**：

## 生产执行

`Authorization → Freeze → Backup → Config/Secret → Deploy Same Artifact → Migration/Worker → Readiness → Limited Traffic → Smoke → Observe → Record`

- **实际部署制品 digest**：
- **迁移版本 / 结果**：
- **Smoke（只读 + 适用合成写）**：
- **合成写 object_id / 幂等 / 清理**：
- **观察窗口 / SLI / 告警**：
- **LIVE_VERIFIED(capability) 范围**：

## Post-release

- **30 天健康/Smoke/错误率/延迟**：
- **账本/Provider/备份恢复对账**：
- **告警/客服/质量事件**：
- **回滚/前滚演练**：
- **POST_RELEASE_STABLE 结论**：

## GO / NO-GO

| 项 | 结果 | 证据 |
|---|---|---|
| 制品同源 | | |
| Fresh / Staging / RC | | |
| 迁移 / 回滚 | | |
| 授权 | | |
| Smoke / 观测 | | |
| 阻断缺陷 | | |

- **结论**：`GO / NO-GO`
- **未验证项与外部阻断**：
