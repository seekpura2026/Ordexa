# 适配器脚本模板：`junit_check.py`

`junit_check.py` 是给 `runner: junit` 项目的**零依赖适配器模板**（仅 Python 标准库，Python 3.9+）：
把构建（`build`）、冒烟（`smoke`）和 P95 延迟（`p95`）三类非单元测试检查变成合法的 JUnit XML 报告，
由 Ordexa 的通用 JUnit 适配器直接判读。模板放在 `templates/adapters/` 中，**不计入核心代码预算**；
脚本本身也不实现任何规则，只在被复制的项目里产生 `<testcase>`。

限制先说清楚：模板不会自动安装依赖、不会启动服务、不做重试；`smoke` 只发 GET 请求；`p95` 只测
命令在干净检出里顺序运行的墙钟时间；脚本必须在执行前已经提交进 Git（尤其 L2 只解出提交内容）。

## 1. 复制并提交

1. 把 `templates/adapters/junit_check.py` 复制到项目，例如：

   ```sh
   mkdir -p scripts
   cp <ordexa-skill>/templates/adapters/junit_check.py scripts/ordexa_junit_check.py
   ```

   保留脚本只读/可执行均可；命令里用 `python3` 调用。不要改成 import 某个外部包，也不要依赖
   当前工作目录（JUnit 适配器在干净检出根目录执行，且 `init`/L1/L2 使用不同检出）。
2. 把 `scripts/ordexa_junit_check.py` **提交进 Git**。L2 验证者只读取提交的树；未提交的脚本在
   干净检出和容器里不存在，会表现为 canary/D02 错误。脚本改动属于配置/命令输入，修改后需要重新
   运行、评审并提交。
3. 选择下面 `build` / `smoke` / `p95` 之一（或按需拆成多个项目/里程碑使用），把示例 JSON
   保存为例如 `scripts/junit-build.json`。该文件只包含 `junit` 对象（不是整个 `.ordexa/config.json`），
   然后执行（已有项目也适用）：

   ```sh
   python3 -I bin/ordexa init --runner junit --junit-config scripts/junit-build.json
   python3 -I bin/ordexa doctor
   ```

   `init` 会把该对象写入 `.ordexa/config.json` 的 `"junit"` 键；之后提交脚本与 `.ordexa/config.json`。
   三种检查可以在不同分支/提交里切换，也可以各用一个 `SC_xxxx` 令牌，按项目流程在台账里为对应
   场景登记令牌。

## 2. 三个完整 `--junit-config` 示例

下面是 `junit` 对象原文（`init --junit-config` 的输入）。`{report}` 由 Ordexa 替换为每轮新建的
临时报告路径；示例同时显式传 `--report {report}`。也可以省略 `--report`，脚本会读取 Ordexa 始终
导出的 `ORDEXA_REPORT`（`--report` 优先于环境变量）。

### 2.1 `build`：构建命令

```json
{
  "command": [
    "python3", "scripts/ordexa_junit_check.py", "build",
    "--token", "SC_0001", "--report", "{report}",
    "--timeout", "1700",
    "--", "python3", "-m", "build"
  ],
  "timeout": 1800
}
```

- `--timeout` 是脚本内部给构建命令的超时（默认 1800 秒）；外层 `junit.timeout` 必须比它大并留
  余量（示例 1700 / 1800），否则 Ordexa 会先杀掉脚本并报 D02，而不是得到可判定的失败报告。
- `--` 之后是构建命令 argv（原样传给 `subprocess.run`，不经过 shell）；必须是已提交的、在干净
  检出和 L2 容器里可用的命令。构建命令退出 0 → passed；非 0 或超时 → `<failure>`。
- 退出码、合并后的 stdout/stderr 尾部（约 500 字符，先做密钥样式脱敏再截断）写入失败详情。

### 2.2 `smoke`：HTTP 冒烟

```json
{
  "command": [
    "python3", "scripts/ordexa_junit_check.py", "smoke",
    "--token", "SC_0002", "--report", "{report}",
    "--url", "http://127.0.0.1:8000/health",
    "--url", "http://127.0.0.1:8000/ready",
    "--expect-status", "2xx",
    "--timeout", "10"
  ],
  "timeout": 60
}
```

- `--url` 可重复且至少一个，只接受绝对 `http://`/`https://` URL；`--expect-status` 默认 `200`，
  支持 `200`、`201`、`2xx`、`3xx` 等（`[1-5]` + 两位数字或 `xx`），对每个 URL 相同。
- 使用 `urllib.request` 的 GET，**默认跟随重定向**（301/302/303/307/308 且带 `Location`），
  匹配的是最终响应状态；因此 `--expect-status 3xx` 只对最终没有被跟随的 3xx 生效（例如没有
  `Location`）。需要保留原始 3xx 时请先在服务端关闭跳转或改用探测最终地址。
- 4xx/5xx 按实际状态码比对（不会当成连接异常）；连接失败、DNS 错误、TLS 错误或超时记为失败。
  任一 URL 不符合即整项 failure，详情列出 URL（脱敏）、实际/期望状态或错误。
- `--timeout` 是**单个请求**超时（默认 10 秒）；外层 `junit.timeout` 应大于
  URL 数 × `--timeout` 加余量。服务必须在命令运行前就可达（脚本不启动服务）。

### 2.3 `p95`：命令延迟

```json
{
  "command": [
    "python3", "scripts/ordexa_junit_check.py", "p95",
    "--token", "SC_0003", "--report", "{report}",
    "--max-ms", "500", "--samples", "20", "--timeout", "30",
    "--", "python3", "-m", "mycli", "run"
  ],
  "timeout": 660
}
```

- `--max-ms` 必填且 > 0；`--samples` 默认 10（≥ 1）；`--timeout` 是单次运行超时（默认 300 秒）。
  外层 `junit.timeout` 应大于 `samples × 单次超时` 加余量（示例 20 × 30 = 600，外层 660）。
- 顺序运行命令 N 次，用 `time.monotonic()` 测每次墙钟毫秒；任一次非 0 退出、超时或无法启动即
  失败（失败详情给出样本序号、退出码/超时与输出尾部）。
- 全部成功时按**最近秩法**计算 P95：把 N 个耗时升序排序，取索引 `ceil(0.95 × N) - 1`
  （实现用整数 `(95*N + 99)//100 - 1`；N=1 → 第 1 个，N=10 → 第 10 个，N=20 → 第 19 个）。
  `p95 <= max_ms` → passed，否则 failure；失败详情写入 P95、阈值、样本数与每次耗时摘要。
- 计时只包含命令本身（含进程启动）；依赖安装、构建缓存预热等不属于该命令。L2 在纯净检出中运行
  同一提交的命令，因此应使用容器/项目镜像已有的依赖（`requirements.txt`、`package-lock.json`）。

## 3. 公共接口、令牌与报告约定

```text
python3 junit_check.py <build|smoke|p95> --token SC_0001 [--token ...] \
    [--report <path>] [选项] [-- <命令...>]
```

- **令牌**：至少一个 `--token`，格式 `^SC_[0-9]+$`（与默认 JUnit token 模式
  `\[\s*sc[-_](\d+)\s*\]` 一致，例如台账 `SC-0001` 的令牌是 `SC_0001`），不得重复。脚本为每个令牌
  生成一个 `<testcase classname="check" name="<kind> [SC_0001]">`；同一轮所有令牌共享同一结果
  （全部 passed 或全部带相同的 `<failure>`）。如果同一次运行有多个场景要由同一检查证明，就重复传
  `--token`；不同检查用不同令牌即可。
- **报告**：`--report <path>` 或 `ORDEXA_REPORT`（`--report` 优先）；两者都没有是坏参数。脚本用
  `xml.etree.ElementTree` 生成 UTF-8 的 `<testsuite>`，失败时使用
  `<failure message="..." type="AssertionError">详情</failure>`（不是 `<error>`；超时也是 failure，
  不是基础设施 error）。详情在写入前脱敏（Bearer/Basic、`api_key`/`token`/`secret`/`password` 等
  赋值、私钥块、常见云/GitHub/Slack/Stripe/JWT 样式及 ≥32 字符的含数字长串 → `[redacted]`），
  并只保留末尾约 500 字符；非 XML 控制字符会被去掉。
- **退出码**：
  - `0`：检查通过，报告已写入；
  - `1`：检查失败，报告已写入（JUnit 以报告为准，JUnitRunner 允许非零退出）；
  - `2`：坏参数、缺少必填项、缺少报告路径或报告写失败，**不写报告**（JUnitRunner 报 D02）。
- **stdout**：一行摘要，包含 kind、passed/failed、令牌数和报告路径；详细失败在报告中。
- **无 shell**：`--` 后的 argv 直接交给 `subprocess.run`，不解析引号、管道、`&&` 或变量。需要
  shell 语义时显式写成 `["sh", "-c", "..."]`（并自行承担转义风险），更推荐提交一个脚本。
- **超时**：`build` 超时、`p95` 单次超时都产生 failure 报告；`smoke` 单请求超时算该 URL 失败。
  脚本只杀死直接子进程（与 Ordexa 行为一致），自行派生的守护进程需命令自己清理。

## 4. L2 容器与构建者环境注意事项

- **脚本必须提交**：`.ordexa/config.json` 的 `junit.command` 只会看到提交树里的文件；把
  `scripts/ordexa_junit_check.py` 和构建/断言用的辅助脚本一起提交。L2 的 probe 从提交解出文件后
  以验证者工具链运行命令，不读取构建者工作区的未提交文件。
- **容器里有 Python 3**：L2 基础镜像基于 `python:3.12-slim`，提供 `python3`（以及 `git`、Node 等）。
  脚本仅用标准库，不需要 `pip install`；L2 运行期无网络，不要在命令里安装依赖。
- **smoke 与离线**：L2 容器以 `--network none` 运行，不能访问外部 URL；外部冒烟只能在构建者/L0/L1
  或宿主发布环境运行。若要把 smoke 用于 L2，被测 URL 必须是容器内可访问的（通常仍需要命令外已有
  的本地服务，而脚本不会启动服务），否则会按连接失败记录。
- **p95 只在纯净检出测命令耗时**：L2 中命令从提交树解出后运行，依赖来自基础镜像或项目镜像
  （安装到 `/app/node_modules` 并以符号链接暴露，或项目 `requirements.txt`）；不要用命令现场下载/
  编译依赖，否则既不稳定也会在离线容器失败。计时不包含依赖构建与镜像拉取。
- **时间预算**：外层 `junit.timeout` 必须覆盖脚本内部的重试/多 URL/多采样耗时（见各示例），
  否则适配器先超时会得到 D02 而不是 JUnit 失败。`p95` 失败会提前停止（不再跑剩余样本）。
- **canary**：不配置 `junit.canary` 时 `doctor` 显示 parser-only canary；计划配置命令 canary 时，
  必须让它在空临时目录产生带 `<failure>`/`<error>` 的报告。模板脚本本身不会在 canary 中被自动
  调用，除非你在 `canary.command` 里显式配置一个必定失败的检查命令。
