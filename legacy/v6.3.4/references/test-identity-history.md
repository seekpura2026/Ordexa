# 测试与夹具历史身份

> 参考 TradeOS 的最终测试身份、scoped AST、历史夹具；以及 PrivateCommerce 的已接受回执归档。  
> 目标是防止“旧 RED + 新最终测试”或“旧测试被悄悄改写”。

## 1. 记录

`EXECUTION/TEST_HISTORY.json` 保存每个已接受测试路径的最新记录：

```json
{"test_path":"tests/x.py","runner":"pytest","test_nodes":["tests/x.py::test_a"],
 "file_sha256":"sha256:...","mode":"EXACT|APPEND_ONLY",
 "fixtures":[{"path":"tests/fixtures/f.json","sha256":"sha256:..."}],
 "helpers":[{"path":"tests/helpers/h.py","sha256":"sha256:..."}],
 "owner_task":"T1","accepted_run_id":"RUN-...","accepted_commit":"..."}
```

## 2. 规则

1. Task/START 关闭时记录真实已接受测试；后续只追加新记录，不删除旧记录。
2. 测试文件默认 `EXACT`；只有显式 `APPEND_ONLY` 且适配器证明旧声明未被改写时接受新版本。
3. Python 使用 AST：旧顶层声明必须原样保留；新增顶层节点只能是 `test_*` 函数。
4. TS/JS 在真实 TypeScript 可用时使用 scoped AST；否则使用 `GENERIC_LINE_GUARD`（旧字节前缀 + 实际收集 + 独立 review），不得宣称通用 AST。
5. 夹具与 `tests/` 辅助文件摘要固定且必须 Git 已跟踪。
6. 最终 Release 必须使用同一 `test_path`、`test_node`、夹具/辅助摘要；换测试、换节点、改夹具都拒绝。
7. 历史测试文件允许追加新测试，不允许删除/改写旧测试；修复旧测试必须重开原责任。
8. 每条记录带 `prev_record_digest`/`record_digest` 链，改写或删除中间记录会被发现；截断末尾仍需要外部信任根或远端只追加存储，不能只靠本地文件。

## 3. 工具

`checks/test_history_check.py write|verify|final --root .`。

`onepack evidence run --write` 在正式证据 PASS 且记录带 `test_file`/`test_node` 时自动写入一条历史；文件缺失或未跟踪会在记录中留下 `test_history_error`，不把静态声明冒充为历史。Task/START 收口可用 `verify`，Release 用 `final`。

## 4. Test revision（合法改写）

本文件的默认规则仍是 EXACT/APPEND_ONLY：旧测试不能被悄悄改写。当规格或设计
确实要求修改既有 canonical 测试时，使用 `EXECUTION/CHANGE_CONTROL.json` 的
`test_revisions`，而不是临时改控制面或直接覆盖测试：

- 记录 `test_path`、`test_nodes`、`base_sha256`、`new_sha256`、`reason`、
  `semantic_change`、保留/删除的断言和替换证据；
- `removed_assertions` 非空时必须有 `replacement_evidence`；不能靠删断言变绿；
- 同一测试的多次修订必须 `base_sha256 → new_sha256` 链式衔接；
- `APPROVED/APPLIED` 需要独立 review 和真实证据；
- 修订后重跑受影响行为与历史回归；旧 `TEST_HISTORY` 记录保留，不就地覆盖。

规则和示例见 `references/change-control.md` §1；校验用
`python3 -I checks/change_control.py validate --root .`。Test revision 是
TEST_HISTORY 的合法变更补充，不是第二套测试身份。
