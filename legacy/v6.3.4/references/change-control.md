# 变更控制：测试修订、工具登记、设计修订与竣工符合性

> 来源：PrivateCommerce 最终收口包的真实施工反馈。控制面只有“新增/追加”通道时，
> 施工方会被迫做临时控制面扩展；设计基线只按理想稿验收时，会把“映射问题”误判成
> “真缺口”。本文件给出合法的变更入口和降本规则，不放宽任何业务门禁。

## 0. 一个账本，五类变更

`EXECUTION/CHANGE_CONTROL.json` 是执行期变更的唯一机器账本（不是第二套 START/Task）：

```json
{
  "schema_version": "1.0",
  "_template": false,
  "rigor_profile": {},
  "test_revisions": [],
  "tooling_register": [],
  "design_revisions": [],
  "design_conformance": [],
  "repair_scopes": [],
  "control_plane_extensions": []
}
```

- `_template=true` 只表示模板未填写，校验结果为 `NOT_APPLICABLE`，不是通过。
- 生成包使用本账本时必须 `_template=false`；没有变更时各数组为空。
- 校验：`python3 -I checks/change_control.py validate --root .`（skill 模板路径；生成包为
  `python3 -I scripts/change_control.py validate --root .`）。这是执行期检查，不是包门禁。
- 每一类变更都必须有真实 review、证据和回滚；账本本身不证明实现正确。

## 1. 测试修订（test revision）

默认规则仍是“旧测试只追加、不改写”。当规格/设计确实变化，必须修改既有
canonical 测试时，走 `test_revisions`，不再靠临时改控制面：

```json
{
  "id": "TR-001",
  "test_path": "tests/unit/test_auth.py",
  "test_nodes": ["tests/unit/test_auth.py::test_login"],
  "base_sha256": "<64 hex>",
  "new_sha256": "<64 hex>",
  "reason": "规格把手机号登录从可选改为必需",
  "semantic_change": "旧断言只检查 200；新断言检查身份绑定与拒绝分支",
  "preserved_assertions": ["错误手机号仍被拒绝", "不泄露账号是否存在"],
  "removed_assertions": ["旧的匿名登录成功断言"],
  "replacement_evidence": ["ACCEPTANCE:AUTH-03", "RUN:.../auth-red.json"],
  "review": {"decision": "APPROVE", "review_mode": "INDEPENDENT_AGENT",
             "reviewer": "<真实评审身份>", "finding": "<实质发现>"},
  "evidence_refs": ["<测试运行、JUnit、截图或 claim>"],
  "status": "APPLIED"
}
```

规则：

1. `test_path` 必须是已跟踪的测试文件；`test_nodes` 必须属于该文件。
2. `removed_assertions` 非空时，`replacement_evidence` 必须非空；不能用“删掉旧断言”让
   行为变绿。
3. `preserved_assertions` 必须逐条对应真实断言；评审要核对语义，不是只看文件 diff。
4. 同一测试的多次修订按 `base_sha256 → new_sha256` 形成链；断链拒绝。
5. `APPROVED/APPLIED` 必须有独立评审；`SELF_REVIEW` 只能用于非交付/演示范围，且要在
   `rigor_profile` 中声明。
6. 修订后必须重跑受影响行为与历史回归；只改测试不跑证据，状态只能是 `PROPOSED`。
7. 不能用测试修订替代 `TEST_HISTORY`；两者是“历史身份”和“合法变更”的关系。

## 2. 工具登记（tooling register）

安装/引用不等于采用，采用不等于验证。新增或升级测试工具（Playwright、axe、
miniprogram-automator、pytest 插件、浏览器、构建工具）必须登记：

```json
{
  "tool_id": "playwright",
  "kind": "TEST_RUNNER|BROWSER|A11Y|NATIVE|BUILD|SCANNER",
  "version": "1.49.0",
  "source": "npm|pip|system|binary",
  "scope": "PACKAGE|TASK|START|RELEASE",
  "owner_task": "T00",
  "install_evidence": ["package-lock.json#...", "npm ls playwright"],
  "adoption_status": "REGISTERED|INSTALLED|ADOPTED|VERIFIED",
  "verification_evidence": ["RUN:.../web-native.json"],
  "limitations": ["Chromium 不能替代微信真机"],
  "rollback": "回退 lockfile 与 runner 配置",
  "review": {"decision": "APPROVE", "review_mode": "INDEPENDENT_AGENT",
             "reviewer": "<真实评审身份>", "finding": "<实质发现>"}
}
```

规则：

1. `version` 必须锁定；`latest`、`*`、空值拒绝。
2. `REGISTERED` 只表示知道这个工具；`INSTALLED` 需要安装证据；`ADOPTED` 需要真实使用
   产物；`VERIFIED` 需要运行回执、限制和回滚。
3. 工具通过不等于业务验收；原生/小程序工具不能被 Web 工具替代。
4. 工具不得改变业务范围、权限、数据或验收责任；升级导致证据失效时，受影响证据标
   `STALE` 并重跑。
5. 外部工具/ Skill 的许可证、来源和安全审查仍按 `ux-and-prototype.md` 与
   `tooling-portfolio.md` 记录。

## 3. 设计修订（design revision）

设计稿、页面分区、组合页、路由或 Token 变化时，不能手改生成的索引或截图冒充新基线：

```json
{
  "id": "DR-001",
  "base_design_revision": "<64 hex>",
  "new_design_revision": "<64 hex>",
  "scope": "PAGE|SURFACE|ZONE|COMPOSITE",
  "page_ids": ["C18A"],
  "zone_changes": [
    {"page_id": "C18A", "before": ["品牌区", "手机号", "验证码"],
     "after": ["品牌区", "手机号", "验证码", "线下权益认领"],
     "reason": "PRD 新增线下权益认领"}
  ],
  "composite_pages": [
    {"page_id": "M03", "children": ["M03-A", "M03-B"],
     "mapping": {"M03-A": ["身份区"], "M03-B": ["操作区"]}}
  ],
  "affected_requirements": ["PAGE:MINI_CUSTOMER:C18A", "ACTION:.../phone/verify"],
  "apply_path": ["scripts/design_apply.py", "--proposal", "<file>", "--review", "<file>"],
  "review": {"decision": "APPROVE", "review_mode": "INDEPENDENT_AGENT",
             "reviewer": "<真实评审身份>", "finding": "<实质发现>"},
  "evidence_refs": ["<设计源 digest、评审、预览>"],
  "status": "APPLIED"
}
```

规则：

1. `base_design_revision` 必须等于当前设计 revision；`new_design_revision` 必须由
   `apply_path` 实际生成，不能手填。
2. `zone_changes` 的 `before` 必须与当前分区一致；删除分区必须有 `reason` 和受影响
   验收；不能静默删除。
3. `scope=COMPOSITE` 必须有 `composite_pages`，并把子页面的分区映射到组合页；组合页
   不能把多个页面的责任合并成一个模糊页面。
4. `affected_requirements` 必须重跑设计观察；旧 revision 的截图/观察全部 `STALE`。
5. 设计修订不是视觉回归基线更新；基线仍按 `DESIGN_BASELINE.md` 的规则批准。

## 4. 竣工符合性（design conformance）

设计基线是“要求”，不是“已实现”。每个页面/分区必须记录实际竣工状态，区分真缺口与
映射问题：

```json
{
  "page_id": "C18A",
  "surface": "MINI_CUSTOMER",
  "design_revision": "<64 hex>",
  "zones": [
    {"zone": "品牌区", "status": "IMPLEMENTED", "as_built_ref": "apps/miniapp/pages/auth/index.wxml#brand",
     "evidence_refs": ["RUN:.../design-main.png"]},
    {"zone": "线下权益认领", "status": "MAPPED_EQUIVALENT",
     "as_built_ref": "apps/miniapp/pages/benefit/index.wxml#claim",
     "mapping_reason": "独立权益页承接，返回 C18A 后刷新",
     "evidence_refs": ["RUN:.../claim.png"]},
    {"zone": "帮助入口", "status": "DEFERRED", "owner_task": "T09",
     "acceptance_ref": "ACCEPTANCE:HELP-01", "reason": "后续 START 交付"},
    {"zone": "推荐位", "status": "GAP", "owner_task": "T04",
     "decision_ref": "DECISIONS:D-12", "reason": "本版不实现，已记录业务裁决"}
  ],
  "composite": false,
  "review": {"decision": "APPROVE", "review_mode": "INDEPENDENT_AGENT",
             "reviewer": "<真实评审身份>", "finding": "<实质发现>"}
}
```

状态语义：

| 状态 | 含义 | 必需证据 |
|---|---|---|
| `IMPLEMENTED` | 当前页面/组件真实实现该分区 | 实际定位器 + 观察证据 |
| `MAPPED_EQUIVALENT` | 由另一个页面/组件等价承接 | `mapping_reason` + 实际定位器 + 证据 |
| `DEFERRED` | 明确交给后续 Task/START | `owner_task` + `acceptance_ref` + 理由 |
| `GAP` | 当前版本不实现 | `decision_ref` + `owner_task` + 理由 |

规则：

1. 每个 PAGE 的全部要求分区都必须有状态；缺一行即失败，不能靠“没看到”通过。
2. `MAPPED_EQUIVALENT` 必须有真实映射，不是“差不多”；映射后动作的入口、返回和读回
   必须可验收。
3. `DEFERRED` 必须落到真实 Task/START，不能用“后续再说”占位。
4. `GAP` 必须有业务裁决，不能由施工 Agent 自行宣布不做。
5. 有 `GAP` 的页面不能标记为设计符合；但可以带着已批准的缺口进入下一阶段，状态必须
   诚实。
6. 组合页按 `composite=true` + `children` 记录；每个子页面仍要有自己的分区状态。

## 5. 控制面扩展（control-plane extension）

需要新增命令、检查、账本或 apply path 时，先登记再实现：

```json
{
  "id": "CPE-001",
  "kind": "COMMAND|CHECK|LEDGER|APPLY_PATH",
  "purpose": "为既有 canonical 测试提供受控修订入口",
  "base_commit": "<sha>",
  "files": ["engineering/test_revision.py", "tests/gate/test_test_revision.py"],
  "contract": "输入/输出/失败语义/权限边界",
  "self_test": "python3 -I tests/gate/test_test_revision.py",
  "weakens_gate": false,
  "replaces_gate": null,
  "review": {"decision": "APPROVE", "review_mode": "INDEPENDENT_AGENT",
             "reviewer": "<真实评审身份>", "finding": "<实质发现>"},
  "rollback": "回退文件与登记行",
  "status": "APPLIED"
}
```

规则：

1. `weakens_gate=true` 一律拒绝；扩展只能增加合法入口，不能绕过既有门禁。
2. `replaces_gate` 必须指向真实存在的门禁，并有独立评审和等价性说明。
3. `self_test` 必须真实可运行，覆盖 malformed input、stale review、路径穿越和 fail-closed。
4. 扩展文件必须在包内；新增写文件必须使用受控路径，不接受符号链接/越界父目录。
5. 扩展后要重跑受影响门禁；不能以“新命令通过”替代原门禁。

## 5.1 修复范围（repair scope）

`reopen`/修复不能只是“把任务状态改回 TODO”。任何重新打开既有任务、重跑受影响
历史或改写测试的动作，必须先在 `repair_scopes` 建一条：

```json
{
  "id": "RS-001",
  "reason": "<审计确认的缺陷与影响>",
  "base_commit": "<sha>",
  "tasks": ["T04"],
  "preserve_history": true,
  "rebaseline_required": true,
  "affected_artifacts": ["tests/unit/test_order.py"],
  "review": {"decision": "APPROVE", "review_mode": "INDEPENDENT_AGENT",
             "reviewer": "<真实评审身份>", "finding": "<实质发现>"},
  "evidence_refs": ["<缺陷复现、影响分析、旧基线>"],
  "status": "APPLIED"
}
```

规则：

1. `tasks` 只列审计确认的受影响任务，不能借 `reopen --also` 清掉无关阻塞。
2. `preserve_history=true` 是 DELIVERY/REGULATED 的硬要求；旧测试仍受历史保护，
   要改旧断言必须另走 `test_revisions`，不能借 reopen 绕过。
3. `rebaseline_required=true`：修复后重跑受影响历史，旧 PASS 不自动沿用。
4. `APPROVED/APPLIED` 必须有独立 review 和证据；`SELF_REVIEW` 只允许 DEMO。
5. `test_revisions`/`control_plane_extensions` 可以引用 `repair_scope`，但引用必须
   存在；不能只写一个自由文本“已审计”。

### 控制面自测的最低要求

- 每个 apply/amend/revision 命令都要有负例：缺字段、类型错误、过期 review、重复 ID、
  路径穿越、未授权写。
- fixture 只捕获预期业务异常，并断言错误码/消息；禁止 `except Exception: pass` 或
  “捕获后返回 False”掩盖宿主缺陷。
- 失败必须 fail-closed：非零退出、结构化错误、保留现场；不能静默跳过。
- 独立评审要实际运行负例，不是只读代码。

## 6. 降本规则（不降门禁）

### 6.1 基线批处理

同一 Unit 内多个“已有正确行为”可以共用一次基线运行，前提是：

- 它们在同一 commit、同一测试文件/同一 runner；
- 每个行为的选择器都在同一次运行中真实执行并记录（JUnit/native report 可逐项定位）；
- 批记录绑定每个行为 ID 与选择器，不能只写“整文件通过”；
- 独立评审覆盖整批和每个行为；任一选择器失败，整批不通过。

这样六个 auth 行为如果共用测试文件，可以从六次 baseline 降为一到两次，而不是降低
断言强度。

### 6.2 设计观察复用

同一页面、同一角色、同一视口、同一状态的一次真实观察，可以支撑该页面上多个 ACTION
的 claim，前提是：

- ACTION 要求的分区是页面观察分区的非空子集；
- 观察里记录了 ACTION 的主控件定位器、状态文本和恢复入口；
- binding 写 `observation_id` 和 `covered_action_ids`；
- 不同角色/状态/视口不得复用同一截图；同一角色/状态/视口的截图只算一次证据。

这样 U01-auth 的 34 个 PAGE/ACTION 不需要 400+ 次独立观察；页面级观察 + 动作映射即可，
但仍要求每个 ACTION 有真实控件和断言。

### 6.3 严格度 profile

`rigor_profile.profile` 取值：

| profile | 用途 | 最低要求 |
|---|---|---|
| `DEMO` | 演示/原型 | 核心行为 TDD、真实断言、基本证据；可 `CONDITIONAL` 延期部署/Provider/原生；不得声称交付/发布 |
| `DELIVERY` | 默认交付 | 全部核心门禁；设计符合性、真实运行、独立评审 |
| `REGULATED` | 受监管/高后果 | 在 DELIVERY 上增加外部评审、留存、审计与更严的 Provider/恢复证据 |

profile 只能调整“可选证据”的适用性，不能删除核心验收、授权、权限、数据或真实运行
要求。`DEMO` 的包必须在 `PACKAGE_STATUS`/交付说明中明确标注，不能复用交付结论。

## 7. 边界

- 本账本是执行期变更记录，不是第二套 START/Task/acceptance。
- 账本通过不等于实现正确；真实测试、真实运行、独立评审仍必须执行。
- 测试修订、工具登记、设计修订、控制面扩展都不能改变 PRD 业务语义；业务变化仍走
  规格/变更生命周期。
- 历史已接受证据只读；变更后旧证据标 `STALE`，不能就地覆盖。
