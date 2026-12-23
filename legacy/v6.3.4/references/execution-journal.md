# 追加式执行事件账本

> 参考 TradeOS `events.jsonl` 与 PrivateCommerce 的 run/closure 回执。  
> 本文件只定义逻辑职责与失败边界，不复制任何项目的业务数据。

## 1. 目的

`state/STATE.json` / `state/RUN.json` 是可重建投影；`EXECUTION/JOURNAL.jsonl` 是不可改写的执行事实。每次真实命令、评审、提交、关闭只追加一条事件；当前状态由 state 投影并绑定 `journal_head`。

## 2. 事件

每行一个对象：

```json
{"schema_version":"1.0","event_id":"EVT-...","seq":1,"at":"...","type":"TASK_BEGIN",
 "task_id":"T1","start_id":"S1","actor":"host","run_id":"RUN-...",
 "candidate":"sha256:...","commit":"...","payload":{},"payload_digest":"sha256:...",
 "prev_event_digest":"sha256:...","event_digest":"sha256:..."}
```

事件类型：`TASK_BEGIN / TASK_RED / TASK_GREEN / TASK_REFACTOR / TASK_FREEZE / REVIEW / TASK_COMMIT / TASK_DONE / START_CLOSE / REWORK / ABORT / RELEASE / JOURNAL_CHECKPOINT`。

## 3. 硬规则

1. 已写入行不得修改或删除；纠正只能追加新事件。
2. `seq` 连续，`event_id` 唯一，`prev_event_digest` 成链。
3. 事件必须来自真实命令/宿主回执，不是 agent 自报。
4. 最后一行不完整时，先备份原文件，再恢复到最后完整行；中间行损坏直接失败。
5. state 的 `journal_head`/`journal_seq` 必须与 journal 末尾一致。
6. 包阶段允许空 journal；新包首个事件必须是已接受的执行事件（通常是 `START_BEGIN` 或 `TASK_BEGIN`），不能是自报完成。
7. 旧包没有 journal 时只读，不补造历史。
8. journal 是本地可审计证据，不是抗同权限篡改的签名系统。

## 4. 工具

`checks/execution_journal.py append|verify|replay|recover --root .`。

- `append` 只追加；
- `verify` 检查链、重复、断尾、state head；
- `replay` 只读投影；
- `recover` 只处理断尾，不修中间损坏。
