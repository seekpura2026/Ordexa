# 执行事实、原生清册与消费者影响

> 这三块来自 TradeOS 1.5.7 的真实施工反馈，补的是“证据随施工产生”与
> “原生测试选择器精确匹配”，不改变本 skill 的 START/Task 计划。

## 1. 执行事实（FACT）

每次集成/E2E/a11y 组 PASS、OPS、Task 结果，落一份
`EXECUTION/FACTS/<RUN>.json`：

```json
{
  "case": "A1",
  "commit": "<40-64 hex>",
  "expected": "<原业务期望>",
  "observed": "<实测结果>",
  "runtimeIdentity": "<服务版本/实例/健康/构建摘要或规格身份>",
  "actor": "<真实角色>",
  "objectOrFixture": "<真实对象/夹具>",
  "requestOrAction": "<真实请求/用户动作>",
  "independentReadback": "<独立查询/回读>",
  "negativeOrBoundary": "<独立负例/边界>",
  "specReview": "<业务语义逐项复核>",
  "codeReview": "<代码/事务/权限/影响/测试有效性复核>",
  "reviewMode": "SELF_REVIEW|INDEPENDENT_AGENT|HUMAN|CI",
  "reviewer": "<independent 时的真实身份>",
  "factRefs": [{"path": "evidence/run.log", "sha256": "<64 hex>"}]
}
```

规则：

- `factRefs` 必须指向 `evidence/` 或 `EXECUTION/` 内真实文件，摘要匹配；不能引用
  自己、临时文件或另一个未归档路径。
- `expected` 是原始期望，不能被 `observed` 覆盖。
- `SELF_REVIEW` 只是本地自检；`INDEPENDENT_AGENT/HUMAN/CI` 必须有 `reviewer` 和真实
  外部回执。独立评审不能由自填字符串冒充。
- 事实是观察，不是裁决；真实原生测试、业务断言和独立评审仍必须做。

校验：`python3 -I checks/fact_check.py validate --root .`。

## 2. 原生清册（NATIVE_INVENTORY）

原生测试必须同时有：

1. 真实 `list`/`--list` 收集清册；
2. 真实执行报告；
3. 两者选择器精确相等。

拒绝：目标跳过、漏项、意外执行、重复、错误项目、错误框架、无报告、报告与清册
不一致。Vitest 允许“非目标用例因筛选被跳过”，但目标用例不允许 skip/only。

```bash
python3 -I checks/native_inventory.py compare \
  --collection test-results/tradeos/run.collection.json \
  --report test-results/tradeos/run.report.json \
  --runner vitest
```

它只比对选择器，不判断断言语义；语义仍靠真实断言 + 评审。

## 3. 消费者影响（CONSUMER_IMPACT）

`EXECUTION/IMPACT_CONTRACT.json` 把“业务消费候选”和“排期后代”分开：

```json
{
  "consumer_candidates": [
    {"task_id": "T1", "consumer_task": "T2", "reason": "shared read model",
     "status": "PENDING|VERIFIED|NOT_AFFECTED", "evidence_refs": []}
  ],
  "schedule_descendants": [
    {"task_id": "T1", "descendant_task": "T3", "reason": "transitive depends_on"}
  ],
  "verified_impacts": [
    {"task_id": "T1", "consumer_task": "T2", "commit": "<sha>",
     "run_refs": ["RUN-1"], "verdict": "NOT_AFFECTED|REGRESSED|FIXED",
     "evidence_refs": ["evidence/impact.json"]}
  ]
}
```

规则：

- `schedule_descendants` 不是消费者；不能用“排期后继”冒充“已复核影响”。
- `PENDING` 是待办；`VERIFIED/NOT_AFFECTED` 必须有当前提交的真实回归/fact。
- 每个 `VERIFIED` 候选必须有匹配的 `verified_impacts` 行；不能只改状态。
- START/T99 关闭前未处理的 consumer/dependency review 必须阻断。
- 影响回归仍必须复用历史真实测试身份；换测试/换夹具不算。

校验：`python3 -I checks/impact_contract.py validate --root .`。

## 4. 边界

- 这三块是执行层工具，不是包门禁；账本通过不等于产品验收通过。
- 没有真实原生工具/数据库/浏览器时，保持 `NOT_RUN`/`BLOCKED`，不得用自填事实替代。
- 历史证据只读；修复走 `CHANGE_CONTROL.repair_scopes`，不借 `reopen` 改写旧测试。
