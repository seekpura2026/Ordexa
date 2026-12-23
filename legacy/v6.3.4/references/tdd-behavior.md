# 行为级 TDD（每个行为一轮 RED → GREEN → REFACTOR）

> 参考：Superpowers `test-driven-development` 与 `writing-good-tests`。  
> 核心不是“有 TDD 记录”，而是**一个行为、一个失败测试、一次最小实现、一次保持绿色的重构**。

## 1. Superpowers 的判据

- **Iron Law**：没有先失败的行为测试，不写生产代码。
- **One behavior**：一个测试只表达一个行为；测试名里出现 “and” 就拆。
- **Verify RED**：必须亲眼看它失败，且失败原因就是待实现行为缺失，不是拼写、依赖或环境错误。
- **GREEN minimal**：只写让该测试通过的最小代码，不顺手加功能。
- **Stay green**：实现后测试通过，项目测试套件仍通过。
- **REFACTOR**：只有在 GREEN 之后重构，重构期间测试保持绿色。
- **Mutation check**：对生产代码做一次真实突变，至少一个测试应当失败。
- **Test the real thing**：断言真实行为，不用 mock 自证；期望值独立手算，不复用被测代码。

## 2. 我们原来的粒度

v5.25.0 起已经是**逐验收案例**（`tdd_cases`），不是 task 级：每个案例有独立 RED/GREEN/REFACTOR、独立 JUnit、测试字节冻结、候选绑定、断言下限。  
但“验收案例”不等于“行为”：

- 一个 gate 可能覆盖多条 `DER-*` 义务；
- 一个测试可能同时证明状态迁移、通知和幂等；
- 负例常常被塞进同一个测试，没有独立的行为身份；
- 计划层没有“两个行为共用一个测试节点”的硬检查。

所以它比 task 级强，但仍不是 Superpowers 的行为粒度。

## 3. v5.30 的行为合同

`PRD_DERIVATION` 的每条 reviewed `DER-*` 义务，在计划中生成一个行为：

- `behavior_id` = `BEH-<derivation_id>`；
- 保留 `derivation_id`、`given/when/then`、`outcome`、`readback`、`oracle`、负例数量；
- `covers`：该义务绑定的 acceptance gate；
- `test`：该 gate 的 `file::nodeid`；
- `min_assertions`：至少 `1 + 负例数`，正例和每个负例都要有断言。

硬门禁：

1. **一个行为一个 gate**：两个行为共享同一个 gate → `TDD_BEHAVIOR_SHARED_GATE`；拆 gate 或合并义务。
2. **一个行为一个测试节点**：两个行为共用同一 `file::nodeid` → `TDD_BEHAVIOR_NODE_SHARED`；除非记录 `shared_review.reviewer/reason`。
3. **一个行为一条 TDD 记录**：缺记录 → `TDD_BEHAVIOR_RECORD_MISSING`；重复 → `TDD_BEHAVIOR_RECORD_DUPLICATE`。
4. **测试节点一致**：计划节点与证据节点不一致 → `TDD_BEHAVIOR_NODE_MISMATCH`。
5. **断言下限**：记录断言数低于行为下限 → `TDD_BEHAVIOR_ASSERTION_FLOOR`。
6. **每个 gate 的 DER 都有行为**：gate 带 `derivation_ids` 但 Task 上没有对应行为 → `TDD_BEHAVIOR_NOT_BOUND`。

Task 胶囊会列出 `## Behaviors (one TDD cycle each)`：行为、DER、结果、测试节点、覆盖 gate、负例数。

## 4. 执行方式

```bash
# RED：先写失败测试，指定行为
python3 -I scripts/onepack.py evidence tdd --root . --task T00 \
  --case A-T00-1 --behavior BEH-DER-001 --phase red \
  --command "python3 -m pytest tests/store/test_store.py::test_store_once --junitxml=evidence/T00/red.xml" \
  --test-file tests/store/test_store.py --test-node tests/store/test_store.py::test_store_once \
  --junit evidence/T00/red.xml --write

# GREEN / REFACTOR 同理，指定同一 --behavior
```

兼容规则：

- 一个 gate 只对应一个行为时，`--behavior` 可省略，系统自动绑定；
- 一个 gate 对应多个行为时，必须显式 `--behavior`；
- `tdd-suite` 遇到一个 gate 多行为时拒绝，要求拆 gate 或逐行为运行；
- 没有 `PRD_DERIVATION` 的包保持原逐案例 TDD，不凭空生成行为。

## 5. 机器不能替代什么

- “这条测试是否真的只表达一个行为”仍需 reviewer 判断；
- “GREEN 是否最小”仍需 reviewer 判断；
- “失败原因是否就是预期行为缺失”由 RED 的 failure type/message、候选差异和 reviewer 共同判断；
- mutation check 目前是评审动作，不是自动变异测试；
- 真实运行器、Git 与 Reviewer 回执仍由宿主提供。

## v6
- `tdd_git_mode=DIFF_GUARD` is the current mode.
- RED may only change declared test paths; source changes before RED are `TDD_RED_SOURCE_BEFORE_TEST`.
- GREEN must change an in-scope implementation path and may not change test bytes; REFACTOR is limited to effective writes.
- `--phase baseline` records existing correct behavior with passing tests and test-only changes; execution/evidence gates accept it.
