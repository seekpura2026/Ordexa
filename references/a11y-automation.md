# 自动无障碍扫描（A11Y_AUTOMATED）执行与验收

本页说明新包里 `A11Y_AUTOMATED` 这项质量族的正确做法。包阶段只记录选择、案例归属和证据槽；施工期由真实浏览器执行引擎，执行门读取引擎原件。

## 1. 谁负责扫描

- `quality_selection` 里 `A11Y_AUTOMATED: REQUIRED` 的 `case_ids` 指向**实际渲染目标页面与状态**的验收用例。
- 组包器按 `case_ids` 把 `axe_report` 只挂到这些用例；同一 Task 的纯权限/API 用例不产出占位扫描报告。
- 没有 `case_ids` 时，只有具备页面或浏览器事实的验收用例会获得该技术；若没有任何用例能承接，`onepack verify` 报 `QUALITY_CASE_OWNER_MISSING` / `QUALITY_CASE_UNKNOWN`，Task 关闭门也会指出无人负责。
- `A11Y_AUTOMATED: N/A` 只用于任务确实没有 Web 界面，必须有理由和评审；它不能替代一个必测扫描。

## 2. 受控适配器

新包自带两个入口，使用包内锁定的引擎 `vendor/axe-core/axe.min.js`：

```bash
# Python + Playwright
python3 scripts/a11y_scan.py \
  --out evidence/T01/A-T01-A11Y/axe_report.json \
  --page docs/a11y/checkout.html \
  --state checkout-ready \
  --tags wcag2a,wcag2aa,wcag21a,wcag21aa,wcag22aa \
  --viewport 1024x768 \
  --case-id A-T01-A11Y

# Node + Playwright
node scripts/a11y_scan.mjs --out ... --url http://127.0.0.1:4173/checkout \
  --state dialog-open --setup-js "document.querySelector('#open').click()" \
  --ready-selector "[role=dialog]" --case-id A-T01-DIALOG
```

- 引擎按同目录 `SHA256SUMS` 校验；版本从 `VERSION` 读取，并与运行时 `axe.version` 对照。校验失败退出 3（`ENGINE_INTEGRITY_ERROR`）。
- 原件带 `candidate`：适配器默认从 `state/STATE.json` 的当前 Task 读取 `state/TASK_RUNS/<task>.json` 的冻结候选，也可显式传 `--candidate sha256:...`；执行门按 evidence 候选核对，缺绑定或错候选即失败。
- 页面先进入目标状态（`--setup-js`、`--ready-selector` 或 `--state-probe-js`），再执行 `axe.run`；非 `default` 状态必须通过可见选择器或状态探针实际观测，否则适配器退出 4，不能只给 `--state` 贴标签。
- 原件带 `adapter`（路径/sha256）与 `engine`（名称/版本/路径/sha256） provenance；宿主命令必须**实际执行**包内适配器（解释器后的脚本或测试 runner 的目标脚本），把适配器路径当参数传给一个只写 JSON 的包装脚本不算引擎运行。声明 `axe_adapter` 时，该文件必须是被执行的脚本（按包根解析后精确相等，同 basename 的影子脚本不算），原件 provenance 必须指向同一文件；默认引擎必须是包内 `vendor/axe-core/axe.min.js`，其他引擎（含等效引擎）必须显式声明 `axe_engine_sha256` 并与实际字节一致，`axe_equivalent_scope` 不能单独放行。
- 对 wrapper 的 spawn 检查是**静态代码检查**：它证明被执行的 wrapper 源码里存在调用适配器的路径，不证明该分支在运行期一定执行。威胁模型包含“作者可改写/伪造运行代码”时，宿主必须使用独立 runner 回执、受保护 Git ref 或外部信任根；静态门禁不替代运行证明。
- 适配器直接把引擎返回值写入 `--out`，并补 `viewport`、`state`、`runTags`、`engine`（名称/版本/路径/sha256）、`caseId`、`capturedAt`。不写 `status: PASS` 摘要。
- Playwright 或浏览器缺失时退出 2（`ENVIRONMENT_MISSING`），证据保持未验证；不得用占位 JSON 补位。

项目也可以使用锁定版本的 `@axe-core/playwright`：`new AxeBuilder({ page }).withTags(tags).analyze()` 的结果具有相同的原生字段。若使用其他等效引擎，验收门的 gate 需声明 `axe_engine` 与 `axe_equivalent_scope`；原件仍须包含 `testEngine`、`url`、`violations`、`passes`、`incomplete`、`inapplicable`。

## 3. 验收门看什么

`execution_gate` 用同一次宿主运行（`started_at`/`finished_at`）、case、候选与环境核对原件：

| 字段 | 要求 |
|---|---|
| `testEngine.name/version` | 与计划声明的引擎/版本一致；默认引擎须为包内文件，等效引擎须同时声明 `axe_equivalent_scope` 与 `axe_engine_sha256` |
| `url` | 与 gate 的 `axe_url`/页面路由一致（本地文件按完整相对路径匹配，同名不同目录不合格；路由按整段匹配） |
| `state` | 与声明的扫描状态一致；弹窗未打开不能签收弹窗扫描 |
| `stateEvidence` | 非 `default` 状态必须有真实观测；声明 `axe_state_selector`/`axe_state_probe` 时证据必须与声明一致；`body`/`html`/`:root`/`*` 与 `true`/`1`/`1+1`/`document.body` 等泛化或恒真值无论是否声明都失败 |
| `viewport` | 与 `viewport` 声明一致 |
| `runTags` / `toolOptions.runOnly` | 覆盖声明的 `axe_tags` |
| `timestamp`/`capturedAt` | 落在本次证据运行窗口内；复制旧报告会被判为过期 |
| `violations`/`passes`/`incomplete`/`inapplicable` | 四个原生列表必须存在 |
| `engine.sha256` | 声明了 `axe_engine_sha256` 时必须一致 |
| `caseId` | 与证据 case 一致 |
| `stateObserved` | 非 `default` 状态必须为 `true`，并有选择器/探针证据 |
| `adapter` | 与命令**实际执行**的适配器（直接执行，或 wrapper 静态可见地 spawn）路径和字节一致 |
| `candidate` | 与本次 evidence 的冻结候选一致；适配器从当前 TASK_RUN 自动读取或 `--candidate` 显式传入 |
| `engine.sha256/path` | 与包内引擎或声明的等效引擎一致 |
| `applicable: false` | 必测扫描不接受 |

没有 `testEngine` 的 `{"status":"PASS","violations":[]}` 摘要、非空数组、`status` 与 `result` 互相冲突、`applicable`/`required` 为 `false` 或 `"false"`，在 TDD 开/关两种模式下都被拒绝。

## 4. 通过范围与可见性

- `impact` 只用于排序或项目明示的阻断策略：当前门阻断未解决的 `critical/serious/high/blocker`，较低影响违规仍保存在原件中，并在 `EXECUTION/VIEWS.json` 的 `a11y` 摘要与 `START_HERE.md` 的当前阶段块中显示。
- `incomplete` 不静默丢弃，计数进入同一摘要，供人工复核。
- 弹窗打开后的初始焦点、Tab 循环、关闭后焦点回位由 `KEYBOARD_FOCUS` 用例独立断言；axe 通过不等于键盘行为通过。`keyboard_trace` 必须有 `focus_return`/`focus_sequence` 等真实轨迹，`status` 非 PASS 或回位目标与 gate 的 `keyboard_return` 不符即失败。
- 一次自动扫描通过只证明：该页面、该状态、该规则标签集合下的自动结果。完整 WCAG 2.2 AA 声明仍需要覆盖适用准则、完整页面与流程，以及人工复核。

## 5. 页面合同字段（可选但推荐）

`MODEL/pages.json` 的 `page.gate` 可声明：

```json
{"axe": true,
 "axe_tags": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"],
 "axe_engine": "axe-core", "axe_engine_version": "4.10.3",
 "axe_engine_sha256": "sha256:...",
 "axe_url": "/checkout", "axe_state": "checkout-ready",
 "axe_state_selector": "[role=dialog]", "axe_state_probe": "document.querySelector('#ready')",
 "axe_engine_sha256": "sha256:...", "axe_adapter": "scripts/a11y_scan.py",
 "keyboard_return": "#open-dialog", "viewport": "desktop",
 "viewport_px": {"desktop": "1024x768", "mobile": "390x844"}}
```

这些字段会投影到 `PAGE-P-<page_id>` 门并由执行门核对；未声明时只核对原生结构的完整性，不推断页面范围。

每次宿主运行把声明产物复制到 `evidence/runs/<invocation>/…`，证据记录引用该次副本；后续回归可以重写命令输出路径，但不能改变已关闭 START 的原件与哈希。

## v6
- `a11y_scan.py` and `a11y_scan.mjs` accept `--actor` and write `actor` into the native report.
- The gate rejects `A11Y_ACTOR_MISMATCH`; each non-empty `incomplete` rule/node needs `manual_reviews` or fails `A11Y_INCOMPLETE_UNREVIEWED`.
- axe is Web-only: native/miniapp surfaces fail `A11Y_NATIVE_AXE_FORBIDDEN`.
- Report viewport must be in the planned 390/1280 matrix; otherwise `E2E_MATRIX_UNCOVERED`.
