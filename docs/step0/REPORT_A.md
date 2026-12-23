# 第 0 步 A 部分：结果

## 做了什么

1. **Mac 崩溃，已修**（`path_safety.py`）。包的根目录经过符号链接也能用了。包内的链接、`..`、包外的绝对路径照旧拒绝，每种都有测试。
2. **误报 `TDD_GREEN_DID_NOT_PASS`，已修**（`host_evidence.py`）。每次运行给 Python 一个全新的缓存目录，并把项目里的 `.pyc` 先拿开、跑完放回。
3. `verify_skill.py` 加了两步：`step0:symlinked-package-root`、`step0:stale-bytecode-not-evidence`。旧代码上两步都因正确的原因失败，修后都通过（`raw/repair/`）。
4. 验证器在没有浏览器的机器上原来会中途崩掉，改成记 SKIP 并写明原因；只要有 SKIP，总结果仍是 FAIL。
5. 在真的 Node 项目上试了旧工具，见 `NODE_CHECK.md`。

第 2 处改了三次才对：只设环境变量，挡不住 `python3 -I`；直接删 `.pyc`，会弄脏提交过缓存的项目，让 `compiler:e2e-two-starts` 失败；苹果自带的 Python 又把缓存放在项目外。三种情况现在都有测试。

## 结果

| 环境 | 命令 | 结果 |
|---|---|---|
| Linux 容器 | `verify_skill.py`，连续两遍 | 两遍都是 535 步全过（160 秒、149 秒） |
| Linux 容器 | `run_fixtures.py`；`verify_spec_coverage.py --strict` | 都过 |
| Mac，修之前 | `verify_skill.py` | 约 5 秒崩溃 |
| Mac，修之后 | `verify_skill.py` | 跑到底，575 秒：528 过，3 跳过，4 失败；退出码 1 |

**Mac 上跳过的 3 步**，都因为扫描器只在 `/usr/bin` 找浏览器，而 macOS 不让往那里放：
`compiler:e2e-two-starts`、`v5266:a11y-contract`、`a11y:real-engine-scan`。

**Mac 上失败的 4 步**，都不是这两处修复引起的，按“只修两处”的要求没动：
- `audit-v5262:f5-report-observations`、`f5b-report-bypasses`：系统 Python 是 3.9，读不了 `…00.5Z` 这种时间（`artifact_check.py:789`）。
- `source:intake-v6-tests`：代码认定临时目录在 `/tmp/` 下（`host_evidence.py:61`），Mac 上不是。
- `remediation:v6-tests`：测试自己拿 `/var` 和 `/private/var` 两种写法比。

## Node 项目：主要结论

- **Playwright 不能走 TDD 流程。** 正式验收能跑，但用例被跳过、或重试才通过，都记成 PASS。
- **Vitest 默认配置走不通 TDD。** 开 `addFileAttribute` 并在命令里写注释才能走完，`describe` 里的用例怎样都不行。
- **axe 能用。** 但要手动指定浏览器，而且 404 页会得到“0 个问题”。
- **测试历史守卫可以绕过**：重新登记一次，或追加 `test.only`。
- **导出能拦住文件里的假密钥**，不提 git 历史里的；用 pnpm 装过依赖的包会被拒绝导出。
- **日志能发现改旧行**；有人重算全部摘要就发现不了。
- Vitest、Playwright、Next 的缓存没有给出旧代码，所以没改。

## 没做的

- NOT_RUN：Fastify、PostgreSQL、`next dev` 不重启的热更新、Vitest 4、Mac 上那 3 个要浏览器的步骤。
- 没推送，没加远端，没装 git 钩子。版本号和 `CHANGELOG.md` 没改。

## 需要知道

我重跑 Mac 回归时，用 `pkill -f 'checks/verify_skill.py'` 停过自己的进程，范围写宽了。15:11 到 15:17 之间，如果别的会话也在本机直接跑 `verify_skill.py`，可能被我一起停掉，请重跑那一次。
