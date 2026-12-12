# Ordexa

Ordexa（原 engineering-delivery v7）：一个“需求 → 场景 → 任务 → 证据”的施工协调器 skill。
agent 只写语义；工具决定下一步、亲自跑测试、记录证据，并如实标注可信等级与评审来源。

- 状态：规划已批准（2026-12-12），P1 建设中。
- 规划：`docs/PLAN.md`（唯一依据）。初版规则目录：`docs/rules.p1.json`。
- 开发示例：`examples/meeting-room/PRD.md`。
- 约束：Python 3.9+ 标准库，零依赖；不使用 POSIX 专用 API；单行 ≤ 120 字符。

## 使用（P1a）

- 运行：`python3 -I bin/ordexa <command>`（在项目目录里）。`-I` 会把当前目录移出 `sys.path`，
  所以 `python3 -I -m ordexa` 只有在 ordexa 已安装到 `sys.path` 上时才可用；启动器 `bin/ordexa` 自己补路径。
- 命令：`init`、`intake add|blocks`、`add --from`、`plan [--scope|--check]`、`review scope`、`next`、
  `verify [--quick]`、`help`、`doctor`。从 `ordexa next` 开始。
- 测试：`python3 -m unittest discover -s tests`（临时项目建在 `TMPDIR` 下）。
- 预算：`python3 tools/check_budgets.py`；规则目录：`python3 tools/build_rules.py [--check]`。
