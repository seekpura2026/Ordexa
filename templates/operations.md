# 发布后运维与 Smoke 卡（规范 08.7）

> 发布 GO 不等于运行稳定。Smoke 默认只读；任何写操作、通知、真实支付或不可逆动作另行授权。

## 1. 运行基线

```text
release_id / artifact_digest:
environment:
deployed_at / deployed_by:
enabled_capabilities[]:
disabled_capabilities[]:
core_probes[]:             # 只读、可重复、带超时
slo[]:                     # 指标 / 目标 / 窗口 / 数据源
dashboards[] / alerts[]:
```

## 2. Smoke

| 检查 | 通过条件 | 证据 |
|---|---|---|
| 健康探针 | 只读、稳定、无副作用 | 原始响应/时间戳 |
| 关键旅程 | 只读或获批的受控路径 | Trace/截图/Oracle |
| 依赖 | DB/队列/对象存储/Provider 状态 | 探针结果 |
| 身份/权限 | 未授权访问被拒绝 | 拒绝响应 |
| 回滚可用 | 上一制品/迁移可回退 | 回滚演练记录 |
| 观测 | 日志/指标/告警可查，无密钥 | 查询链接/脱敏摘录 |

## 3. 事故与恢复

```text
incident_id / severity:
detected_at / detected_by:
impact:
stop_or_rollback:
root_cause:
recovery_steps / recovered_at:
follow_up_owner / due:
```

## 4. 拒绝

- 用“部署成功”代替 Smoke 通过。
- 用静态配置/健康页面代替关键业务只读回查。
- 未授权执行生产写操作、批量通知、真实支付或不可逆迁移。
- 事故后只写复盘不改测试/告警/回滚路径。
