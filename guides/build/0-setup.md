# 施工 0：搭环境

目标：装得上、测得出、打得开。先证明测试工具会报失败，再写第一条测试。

## 搭骨架

在项目根目录做，跟第一张卡 `T-01` 一起。

1. 不是 git 仓库就 `git init`，把包先提交一次。`.gitignore` 里要有 `node_modules`、构建产物、测试报告、`.env`。不要忽略 `construction/`。
2. 已有代码的项目：先按它原来的方法装好、跑一遍原有测试，记下现状。骨架只补缺的测试层，不重排目录。原有测试本来就红的，写进 `README.md` 的“已知问题”。
3. 照 `package/design/architecture.md` 建目录，照 `package/commands.json` 让每条命令都能运行。版本锁死，提交锁文件。
4. **这时只放空壳**：框架能启动、测试能跑、数据库能连。健康检查和首页属于行为，等测试先失败再写。
5. 逐条试 `commands.json`：`install`、`services`（连跑两次都要成功）、`check`、`build`、`start`。命令本身写错了，走“改包”（`6-change.md`）。

测试配置必须做到这几件：

- **每次运行用自己的库。** 工具每次给一个新的 `ORDEXA_RUN`。测试启动时建库 `app_<ORDEXA_RUN>`，跑迁移，结束时删掉；网站和测试连同一个库。每条测试自己造数据，名字带随机后缀，不依赖别的测试先跑。
- **端口用 `E2E_PORT`**，不写死。Playwright 的 `webServer` 用 `start` 命令起网站，`reuseExistingServer: false`，不然会连到旧的那个。
- 不设重试。测试进程结束时退出码要对，端口要放掉。
- 时间可以由测试指定（例如环境变量里给“现在”），不要在测试里真的等。
- 一个空的迁移也要能跑，生产和测试用同一套迁移。

axe 助手，放 `tests/a11y/axe.ts`。结果必须附上原始内容，工具要核对：

```ts
import AxeBuilder from '@axe-core/playwright';
import { expect, type Page, type TestInfo } from '@playwright/test';

export async function expectNoAxeViolations(page: Page, testInfo: TestInfo) {
  const results = await new AxeBuilder({ page }).analyze();
  await testInfo.attach('axe', { body: JSON.stringify(results), contentType: 'application/json' });
  expect(results.violations.map(v => `${v.id}: ${v.nodes.map(n => n.target).join(' | ')}`)).toEqual([]);
}
```

不关规则，不排除元素。违规就改页面。

做完提交一次，工作区要干净：`git add -A && git commit -m "T-01 setup"`。

## 考测试工具

```bash
python3 package/tool/ordexa.py exam
```

它往每一层放四个小测试：会过的、会失败的、跳过的、重试才过的，看读出来对不对。读不对就不能开工。常见原因：

| 看到 | 多半是 |
|---|---|
| 一条测试都没找到 | `commands.json` 的 `files` 和测试配置里的目录不一致 |
| 失败的那条读成通过 | 命令后面接了 `|| true`，或脚本吃掉了退出码 |
| 浏览器层全部出错 | 浏览器没装，或网站没起来；先手动运行 `build`、`start` 看报错 |
| 重试的读不出来 | 配置里写了自己的 `retries` 或报告格式，去掉，由工具加 |

不要为了过考试去改工具。

## 第一张卡

`exam` 过了，照 `1-task.md` 做 `T-01`：先写健康检查和首页的测试，看到它们失败，再写代码。

做完应当是：空目录里装得上，`/api/health` 真的查了数据库（把库停掉会变成 503），首页在浏览器里看得到，每一层都跑过至少一条真测试。
