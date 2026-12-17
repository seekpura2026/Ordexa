# Ordexa

Ordexa（原 engineering-delivery v7）：一个“需求 → 场景 → 任务 → 证据”的施工协调器 skill。
agent 只写语义；工具决定下一步、亲自跑测试、记录证据，并如实标注可信等级与评审来源。

- 状态：见 `docs/PLAN.md` 开头的版本记录（每一版一行，最新的在最后）；这里不重复写，免得过时。
- 规划：`docs/PLAN.md`（唯一依据）。初版规则目录：`docs/rules.p1.json`。
- 测试数据：`examples/` 下的示例 PRD（只用于测试，不是文档示例）。
- 约束：Python 3.9+ 标准库，零依赖；不使用 POSIX 专用 API；单行 ≤ 120 字符。

## P1 包含什么（之后各段加的内容见 `docs/PLAN.md` §8 和 `ordexa help`）

- 13 个命令：`init`、`intake add|blocks`、`add --from|--list`、`plan [--scope|--check]`、`review scope|task`、
  `next`、`verify [--quick] [--all]`、`help`、`doctor`、`begin`、`run red|green|refactor`、`submit`、`close`。
- 源文档切块（段落 / 列表项 / 表格行 / 代码块），块 ID 由标题文本路径 + 内容哈希组成；覆盖检查、排除、外部引用。
- 台账（需求、场景、任务、OPEN / 假设 / 决定 / 冲突 / 外部依赖 / 外部引用、评审、排除），批量写入、别名、撤回。
- 负责人语言（`lang`，默认 zh）的 SCOPE.md 与任务卡，范围确认绑定页面哈希，并显示自上次评审以来的变化。
- 施工循环：RED / GREEN / REFACTOR 提交协议（区间按开工时记下的文件分类，不计入的文件：工具文件、源文件）、
  pytest 插件（JSON 报告）、失败分类（ASSERTION 按最内层项目帧）、令牌清册、repeat、金丝雀（按环境指纹）、
  证据存在 `refs/ordexa/runs/*`、进度只看 HEAD 历史上的运行、`submit` 在 HEAD 的干净检出里复跑得 L1（自验证）、
  关闭时在干净检出里回归（E23）并记下测试身份基线。
- 返工（第 4 版 S1 表）：GREEN 之后随时可以再跑 RED / GREEN；被拒的运行不写 Run，每个拒绝都给出现在走得通的命令；
  反例（`run red --against`）、`--unproven`、改测、钩子检测、评审触发项、评审包（`.ordexa/local/review/`）和
  算数的批准（`review task … --commit --answers --dispose`）。格子清单在 `docs/statemachine.p1.json`。
- 规划侧（第 4 版 S0 / S2 表）：任务风险由需求推出、只能调高；工具在任务上写“依据”，依据变了任务转为需重新规划
  （`add` 写 `replan`）；决定分范围类和过程类，只追加、用 `corrects` 更正，过程类决定可以 HOLD；任务撤下
  （理由必填、不可撤销）和场景退役；WAITING 只看没 DONE 的依赖；陈述与原文的对照标记（节选 / 另引 / 改写）。
- 运行时检测：钩子和 autouse fixture、被替换的写范围函数（导入后绑定快照）、测试身份（解包后的代码、闭包、
  参数和标记）、文件摘要按 AST；所有运行都在提交的干净检出里做（直接写原始 blob）。
- 22 条阻断规则（E01–E17、E19–E23），观察项 O01、O03–O11；每个代码都有 `ordexa help <code>`。
- 里程碑（P2c-1）：任务的 `milestone`（默认 M1）；成员全部 DONE 以后 `close <M>` 在干净检出里重跑全部收集到的测试
  （E22），记录在 `refs/ordexa/milestones/`，再由 `review milestone` 评审；`verify` 和 `next` 给出交付状态。
- 交付（P2c-2）：`ordexa handoff` 写 `plan/DELIVERY.md` 和 `HANDOFF.md`；`handoff --export <目录>` 导出 git bundle
  和 HEAD 的 zip，并从导出包克隆自检（E20：密钥和指向仓库外的符号链接）；DEMO profile 只在负责人要求时使用。
- profile 有 DELIVERY 和 DEMO（只在负责人要求时）；修订、里程碑和交接已在 P2 完成，L2 验证者在后续步骤。

## 运行

- `python3 -I bin/ordexa <command>`（在项目目录里）。`-I` 会把当前目录移出 `sys.path`，
  所以 `python3 -I -m ordexa` 只有在 ordexa 已安装到 `sys.path` 上时才可用；启动器 `bin/ordexa` 自己补路径。
- 从 `ordexa next` 开始。项目的 Python（需带 pytest）由 config `python` 指定；`ordexa doctor` 检查并给出修法。
- pytest 插件在 `ordexa_runtime/`，只加到子进程的 `PYTHONPATH` 上。

## 测试

```
ORDEXA_TEST_PYTHON=<带 pytest 的 python> python3 -m unittest discover -s tests
```

- 临时项目建在 `TMPDIR` 下（本机用 `~/.local/.sys/.v2/ws/ordexa/.work/tmp`）。
- 不设 `ORDEXA_TEST_PYTHON` 时，施工类测试（build、tamper、S1、路径、E09）带说明跳过。
- 篡改语料的 P1 子集在 `tests/test_tamper.py` 和 `tests/test_tamper_v4.py`，按 `test_T04_…` 等命名；
  S1 格子测试在 `tests/test_s1.py`（`test_S1_A1_…`），路径测试在 `tests/test_paths.py`（`test_S3_Q01_…`）。

## 预算（`python3 tools/check_budgets.py`，测试里也会跑）

上限以 `docs/PLAN.md` §9.1 为准；`python3 tools/check_budgets.py` 打印每一项的当前用量和上限：
核心代码行数（`ordexa/`、`ordexa_runtime/`、`bin/ordexa`，非空行，不含测试和工具）、SKILL.md 和单个说明页的
token 数（近似：ASCII 字符 / 3.5 + 每个非 ASCII 字符 1）、命令数、阻断规则数、单行长度。

规则目录：`python3 tools/build_rules.py [--check]`，由 `docs/rules.p1.json` 生成 `rules.json`。
