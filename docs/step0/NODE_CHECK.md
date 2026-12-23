# 旧工具在 Node 项目上能不能用（第 0 步 A 部分）

2026-12-23。除标“只读代码”的以外，下面每一条都真跑过。

**试验项目**：Next 15.5.9，一个接口（`POST/GET /api/rooms`，存到文件），一个带对话框的页面，另有一个故意有问题的 `/bad` 页面；Vitest 3.2.4 测接口，Playwright 1.55.0 测页面；Node 22.18，pnpm，Linux 容器。只试了 Next，**Fastify NOT_RUN**，PostgreSQL NOT_RUN。

**怎么跑到的**：`onepack.py evidence …` 离开一个完整的旧式包就拒绝执行。所以用旧验证器自己的夹具函数（`verify_skill.write_v6_chain_package`）造出包，再把 Node 项目放进去，然后走真命令行。这本身是一条发现：新项目没法单独用证据运行器。工具都是原样，只带本次两处修复。

## 结论表

| 工具 | 试的情况 | 应该 | 实际 | 判定 |
|---|---|---|---|---|
| 证据运行器 TDD + Vitest | 按常规命令、Vitest 默认报告走 RED | 接受 | 拒绝，`TDD_SELECTOR_NOT_EXACT`；绕过这条后又 `matched 0 testcases` | **要改** ①② |
| 同上 | 开 `addFileAttribute`，并把用例名写进命令末尾的 shell 注释 | RED、GREEN、REFACTOR 都过 | 都过 | 只有这样绕才能用 |
| 同上 `tdd-suite` | 常规命令，开 `addFileAttribute` | RED、GREEN 过 | 都过，不用注释 | 能用（须开该选项） |
| 同上 | 用例放在 `describe` 里 | 接受 | 两种写法都拒绝 | **要改** ③ |
| 同上 RED 理由不对 | 语法错误；静态引入不存在的模块或包；没有匹配的用例或文件；`TypeError`；先写了源码 | 拒绝 | 全部拒绝（多数只报“matched 0 testcases”，看不出真原因） | 能用，提示要改 |
| 同上 | 用例里动态 `import()` 一个不存在的本地模块 | 拒绝 | **接受**，`RED_VERIFIED MISSING_MODULE` | **要改** ④ |
| 同上 | 目标用例被跳过，别的用例失败或通过 | 拒绝 | RED、GREEN 都拒绝 | 能用 |
| 同上 | 只在重试时才通过 | 拒绝或注明 | **`GREEN_VERIFIED`**，没有痕迹 | **要改** ⑤ |
| 证据运行器 TDD + Playwright | 正确的 RED | 接受 | 拒绝；`npx playwright` 报 `TDD_TEST_RUNNER_MISSING` | **不能用** ⑥ |
| 正式验收 `evidence run` + Playwright | 通过 / 失败 | PASS / FAIL | PASS / FAIL | 能用 |
| 同上 | 目标用例跳过 | 不算通过 | **PASS，验收门也变 PASS** | **要改** ⑤ |
| 同上 | 重试才通过 | 注明 | **PASS**，没有痕迹 | **要改** ⑤ |
| 同上（Vitest） | 先 PASS，后 FAIL | 验收门退回 | 门仍写 PASS；但 `onepack verify` 会报 `ACCEPTANCE_EVIDENCE_MISSING` | **要改** ⑦ |
| `native_inventory.py`（列出的都跑了吗） | Vitest：全跑 / 有跳过 / 少跑一个文件 | 过 / 拒 / 拒 | 一致 | 能用 |
| 同上 | Vitest 重试才通过 | 拒绝或注明 | **PASS** | 要改 ⑧ |
| 同上 | Playwright `--list` 的 JSON 当清单 | 接受 | 拒绝：`unsupported playwright collection format`；手写清单可用，此时重试通过会被拒 | **要改** ⑧ |
| `a11y_scan.mjs` | 干净页 / 有问题的页 / 打开的对话框 | 0 / 有 / 有 | 0；`image-alt`；另多出 `label`、`target-size` | 能用（须给 `--browser`） |
| 同上 | 没有浏览器；网站没开；对话框没打开 | 退出码非 0 | 2；4；4 | 能用 |
| 同上 | 浏览器由 Playwright 装好，不给 `--browser` | 找到它 | 退出码 2，说没装 | **要改** ⑨ |
| 同上 | 页面是 404 | 拒绝 | **0 个问题，门判断函数也放行** | **要改** ⑨ |
| 测试历史守卫 | 后来的任务削弱断言 | 拒绝 | 拒绝 | 能用 |
| 同上 | 削弱后再登记一次 | 拒绝 | **PASS** | **要改** ⑩ |
| 同上 | 追加 `test.only`；或改 Vitest 配置让旧测试不跑 | 拒绝 | **PASS** | **要改** ⑩ |
| 导出和查密钥 | 假密钥在普通文件 / 测试夹具 | 拒绝导出 | 拒绝 | 能用 |
| 同上 | 假密钥只在 git 历史里 | 至少报出来 | **导出成功，不提**（zip 里没有该密钥） | **要改** ⑪ |
| 同上 | 项目用 pnpm 装过依赖 | 照常导出 | **拒绝**，`SYMLINK_IN_PACKAGE` | **要改** ⑪ |
| 流水日志 | 改旧行 / 删中间行 / 砍掉末行 | 报错 | 都报错；改过之后也不许再追加 | 能用 |
| 同上 | 改旧行，重算后面所有摘要，并改 `state/RUN.json` 里的头 | 报错 | **PASS** | 要改 ⑫ |

## 要改的细节

行号指本次提交后的 `templates/package/checks/`。命令原文见文末，完整输出见 `raw/`。

**① 用例选择写法是 pytest 的。** `onepack.py:9878` 要求命令里原样出现 `文件::用例名`。Vitest 不认 `::`，照写就找不到测试。改：按运行器分别核对，Vitest 用文件加 `-t`，Playwright 用文件加 `-g`。

**② 认不出默认的 JUnit。** `host_evidence.py:254`（`node_matches`）没有 `file` 属性时，把 `classname` 当 Python 的点号模块名比。Vitest 默认写的是 `classname="tests/t00.spec.ts"`，对不上。改：`classname` 等于文件路径也算。

**③ `describe` 里的用例没法登记。** Vitest 报告的名字是 `rooms > stores a room`。登记短名，报告对不上；登记全名，`host_evidence.py:248` 在源码里找不到，断言数算成 0，报 `TDD_ASSERTION_FLOOR`。实际项目几乎都用 `describe`。

**④ 缺模块被当成合格的 RED。** `onepack.py:10021` 逐用例模式只挡 `NOT_IMPLEMENTED`，没挡 `MISSING_MODULE`。

**⑤ 跳过和重试看不见。** `evidence run` 只看退出码和文件在不在（`host_evidence.py:447`、`onepack.py:15702`），不在报告里找目标用例。`artifact_check.py` 的 `_junit_xml` 只在全部跳过时报错。重试更麻烦：Vitest 和 Playwright 的 JUnit 对“重试才通过”都不留记号，只能读 Playwright 的 JSON 报告，或由运行器强制不重试。

**⑥ Playwright 走不了 TDD。** 三层都不通：
- `onepack.py:10276` 的运行器名单没有 `playwright`，`npx playwright test` 直接被拒；`pnpm exec` 能过只是因为名单里有 pnpm。
- 报告的 `classname` 是相对 `testDir` 的文件名，没有 `file` 属性，`node_matches` 永远对不上。
- 就算对上，断言失败的 `message` 只有位置和标题，`host_evidence.py:200` 判不出是断言失败。实测该行 `failure_type` 为空。

**⑦ 验收门不会退回。** 后一次 FAIL 不改 `ACCEPTANCE.json` 里已有的 PASS（`onepack.py:9726` 只在 PASS 时调用）。单看这个文件会被误导，要靠 `onepack verify`。

**⑧ 清单比对。** `native_inventory.py:27`（`collection_rows`）不认 Playwright 的 `suites`；Vitest 的 JSON 报告不带重试信息。

**⑨ axe。**
- `a11y_scan.mjs:17` 只找 `/usr/bin` 下的 4 个路径，应先用 `playwright.chromium.executablePath()`。
- `a11y_scan.mjs:129` 引入的是 `playwright`；pnpm 项目只装 `@playwright/test` 时找不到，报没装（实测）。
- `a11y_scan.mjs:148` 不看 HTTP 状态，404 页会得到“0 个问题”。
- 用 Playwright 的浏览器时，报告里 `browser` 是 `chrome`；计划写 `chromium` 就被判 `E2E_MATRIX_UNCOVERED`（实测门判断函数）。
- `.mjs` 接受 `--state-probe-js true` 和 `--ready-selector body`，对话框没开也标成 `dialog-open`；`.py` 版会拒绝（`.py` 只读代码）。门上另有一层检查，只在计划写了选择器或探针时起作用（只读代码）。
- 有问题时退出码仍是 0，这是设计，由门判断；实测门判断函数能拦住。

**⑩ 测试历史守卫。**
- `test_history_check.py:136`（`write`）不和上一条比，`:178`（`latest`）只取最后一条，所以重新登记就能洗掉削弱。
- `:118` 对非 Python 文件只比“开头字节没变”，拦不住追加的 `test.only`；配置文件不在保护范围。
- 默认 `EXACT` 模式下，正常追加新测试也会被拒。
- 正式验收时的自动登记没有成功：新测试还没提交，报 `test path not git-tracked`，只写进 `test_history_error`，不影响 PASS（`onepack.py:15726`）。

**⑪ 导出和查密钥。**
- `export_package.py:170` 跳过 `.git`，历史里的密钥不查也不说。
- `:475` 见到任何符号链接就拒绝；pnpm 的 `node_modules` 全是链接，尽管它本来就不进 zip。
- `secret_scan` 也扫 `node_modules`：本项目误报 20 处，用 11.8 秒。
- `:210` 没排除 `.next`、`test-results`，它们会进 zip。
- 误报：`const secret = generateSessionSecret();` 和文档里的 `postgres://user:password@localhost`。

**⑫ 日志。** 摘要没有密钥也没有外部锚点，能改文件的人就能整条重算；没有状态文件时，连头都不用改。防手误够用，防不了有意改。可把头写进 git 提交。

**另外发现**：`capture` 超时后只杀外层 shell，留下的子进程还活着（实测 2 个）。Node 的开发服务器会这样留在端口上（这一句是推断，没用真服务器试）。

## 缓存会不会给出旧代码

把源码改成同样长度后立刻重跑；再试一轮，把修改时间也固定成一样。

| 工具 | 立刻改 | 修改时间也相同 |
|---|---|---|
| Vitest 3.2.4 | 新代码 | 新代码 |
| Playwright 1.55.0 | 新代码 | 新代码 |
| `next build`（webpack、Turbopack） | 新代码 | 新代码 |
| `next dev` 重启后（webpack、Turbopack） | 新代码 | 新代码 |

只有 Python 有这个问题，所以只修 Python。`next dev` 不重启的热更新 NOT_RUN。Vitest 4 NOT_RUN。

## 关键命令

```bash
CH=templates/package/checks
# TDD；--phase 换成 red、green、refactor
python3 -I $CH/onepack.py evidence tdd --task T00 --case A-T00-1 --phase red \
  --command "pnpm exec vitest run tests/t00.spec.ts # tests/t00.spec.ts::stores a room" \
  --test-file tests/t00.spec.ts --test-node "tests/t00.spec.ts::stores a room" \
  --junit evidence/T00/A-T00-1/junit.xml --assertion "POST then GET returns the room" --root . --write
# 正式验收
python3 -I $CH/onepack.py evidence run --task T00 --case A-T00-1 \
  --command "pnpm exec playwright test tests/t00.spec.ts # tests/t00.spec.ts::stores a room" \
  --artifact evidence/T00/A-T00-1/junit.xml --candidate <冻结摘要> --root . --write
# axe，打开的对话框
node scripts/a11y_scan.mjs --browser <chrome> --out o/dlg.json --url http://127.0.0.1:3100/bad \
  --setup-js "document.querySelector('#open').click()" --ready-selector "[role=dialog]" --state dialog-open
python3 -I $CH/test_history_check.py verify --root .
python3 -I $CH/export_package.py --root . --out ../o.zip --allow-warn
python3 -I $CH/execution_journal.py verify --root .
python3 -I $CH/native_inventory.py compare --collection c.json --report r.json --runner vitest
```

密钥检查的单项结果来自直接调用 `export_package.secret_scan`；导出那几行走的是真命令行，用的是夹具包，不是 Node 项目。

## 原始记录

`raw/node/`：每个情况一份输出；`raw/scripts/`：全部脚本、Dockerfile 和试验项目；`raw/repair/`：两处修复的先失败、后通过；`raw/verify/`：Linux 和 Mac 的完整回归。
