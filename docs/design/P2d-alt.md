# P2d-alt: Linux 容器 L2 验证者（替代方案，v1 草案）

状态：v1 已实现（验证者侧 + CLI，`ordexa-l2-alt`；builder 侧接入 `ordexa-l2-builder`），作为 `docs/design/P2d.md`（macOS 本机验证者，冻结）的 Linux 替代。
基线：`ordexa-p2d1` @ `a55fad2`（含 P2d-1c）。目标：在 Linux 主机上提供可用的 L2 独立重跑与签名结论，并复用 P2d 的协议、判定规则与任务逻辑。

## 1. 目标与边界

**保证**：验证者用自己的副本（代码/镜像/密钥），仅从 `git bundle` 取一个提交（校验对象、ref、内容键），在一次性 Docker 容器内以固定工具链（可选项目依赖镜像层）重跑测试，输出与 P2d 同形的 `ordexa/l2@1` 签名结论；审计任务只读验证者自己的已签结果与日志，不运行仓库代码。

**如实标注的限制（必须写进 help/README/DELIVERY）**：
- **单用户免密 sudo 沙箱不是密码学强 L2。** 本机容器验证者防的是“构建者通常的路径/环境/工具篡改”；在只有一个拥有免密 `sudo` 的 `user` 的沙箱里，构建者可获得 root，因此不是密码学意义上的强 L2。强外部锚由另一台主机或 CI（GitHub Actions 等，后续）提供。
- 运行项目代码的容器没有网络（`--network none`）、只读验证者代码、独立 `/tmp` 与工作目录；项目依赖通过镜像层在构建期安装（需要网络，构建在宿主机由 root/验证者执行，缓存按 requirements 摘要）。
- 测试代码本身仍在 pytest 进程内（与 P2d 相同限制）；验证者不依赖仓库的 `.ordexa` 记录来判定结论，只读自己的签名结果/日志。

## 2. 目录与文件（base，默认 `/var/lib/ordexa-verifier`，`--base` 可移动）

```
<base>/
  queue/                 所有构建者可写（1777/在 harness 中普通目录）：<id>.json + <id>.bundle（协议同 P2d §3.1）
  results/               仅验证者写：<id>.json + <id>.json.sig（ssh-keygen -Y sign -n ordexa-l2@1）
  log/results.log        追加式日志（一行一结论的摘要）
  log/serve.out          后台 serve 的 stdout/stderr 追加日志（`start` 以 O_APPEND 打开，不触碰 results.log）
  serve.pid              后台服务 PID 文件（`start` 原子写入 JSON：schema/pid/started_at/base，0644；`stop` 清理）
  keys/id_ed25519        ed25519 私钥（root/验证者所有）
  verifier.pub           公钥
  allowed_signers        `ordexa-verifier namespaces="ordexa-l2@1" <pub>`
  code/                  验证者自己的 ordexa 代码副本（`ordexa/`、`ordexa_runtime/`、`bin/`）
  work/                  每次任务的临时目录（bundle 校验、container 输入/输出）
  tools.json             运行所需工具路径与构建参数
  COMMIT                 验证者代码副本来历（版本/提交标记）
  heartbeat              serve 写入的心跳 JSON（schema/pid/state/updated/processed/last_id；0644，原子写入）
```

`ORDEXA_VERIFIER_DIR` 指向 `<base>`（与现有 `protocol.drop_folder()` 兼容；`protocol.request` 写入 `<base>/queue`）。
builder 侧只读 `<base>/results/<id>.json(+.sig)`、`allowed_signers`、`verifier.pub`；不读 `queue/` 以外的写权限；`results/` 对 builder 只读。

## 3. 组件

- 复用：`protocol.py`（请求/内容键/幂等/`drop_folder`）、`status.py`（task/delivery/audit 判定纯函数）、`job.py`（Bundle 校验、台账/配置读取、`live`、ini 检查、`job()` 运行消息构造）、`runner.py`/`build.exercise`（干净检出测试路径）、`sign.py`（token_results/decide/write，改由 alt places 适配）。
- 新增：`ordexa/verifier/container_entry.py`（容器内入口：调用 `job.job(None, folder, request, tools)` 并把 message JSON 写到 `/work/message.json`）、`ordexa/verifier/container.py`（安装、队列服务、Docker 运行、宿主机审计、签名写入）、`bin/ordexa-verifier-linux`（CLI：`install`、`serve [--once]`、`status`）。
- 宿主机 `serve`：
  1. 扫描 `<base>/queue`：对每个合法 `<id>.json`（`read_plain` 防链接/超大/FIFO；`check_request` 校验）且存在 `<id>.bundle`；已处理/已记录（按 (kind,name,commit) 去重，同 P2d 规则，不按 key）则跳过并清理。
  2. 复制/校验 bundle 到 `<base>/work/<id>/`；`bundle_ref` 校验；解析请求。
  3. `kind == audit`：不启动容器，宿主机用自身 git 构造 clone 并执行 `job.job` 的 audit 路径（只读 bundle 与 `<base>/log/results.log`、`queue/`），产生 facts/queued/live 的 message。
  4. `kind == task|suite`：
     - 从 bundle 内取项目 `requirements.txt`（若有）：按其 sha256 + 基础镜像名构建/复用项目镜像 `ordexa-verifier-proj-<sha12>`（Dockerfile: `FROM <base-image>; COPY requirements.txt /tmp/requirements.txt; RUN pip install --no-cache-dir -r ...`；带 DNS 构建参数，同本机 Docker 问题）。无 `requirements.txt` 用基础镜像。
     - `docker run --rm --network none --pids-limit 256 --memory 2g --read-only --tmpfs /tmp:rw,exec,nosuid,nodev -v <base>/code:/opt/ordexa:ro -v <work>:/work:rw -e PYTHONPATH=/opt/ordexa -e TMPDIR=/tmp <image> python -m ordexa.verifier.container_entry /work/request.json /work/message.json`（超时：task 15m、suite 60m；超时写 timed_out envelope）。
     - 容器内：`job.job(None, folder, request, tools)`，其中 `tools` 为容器内 `git`（`/usr/bin/git`）、`python`（`/usr/local/bin/python`/`sys.executable`）与 `shadow` 列表（按 `install.SHADOW` 片段计算）；产物 message 与 P2d §3.2 step 6 同结构。任何异常 → `{"request":..., "error": ...}`。
  5. 宿主机将 message 包装成现有 `sign.decide` 所需 envelope（`id`、`request`、`message` 字符串、`exit`/`timed_out`），用 `AltPlaces` 适配（`results`、`logfile`、`key`、`pub`、`verifier/COMMIT`、`tools`）调用 `sign.decide` → `sign.write`，写 `results/<id>.json` + `.sig` 与 `results.log`。
  6. 结果/失败处理：任何拒绝（坏请求/坏 bundle/内容键不符/超时/崩溃）都写成 `error` 语句并记日志；不删除/不修改已写结论。
- 基础镜像：`<base>/code/Dockerfile.verifier`（`python:3.12-slim` + `git` + `ca-certificates` + `chromium` + `fonts-liberation` + `pytest==8.4.2` + `tomli==2.5.0` + `iniconfig==2.1.0`；构建参数 `BUILD_DNS` 默认 `1.1.1.1 8.8.8.8`，与 community-repair Dockerfile 相同的 resolv.conf bind-mount 技巧）。浏览器 E2E 由项目在自己的 `requirements.txt` 声明 `playwright`（项目镜像层安装），测试用 `PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium` 或 `executable_path="/usr/bin/chromium"` 启动 `chromium`（配合 `--no-sandbox --disable-dev-shm-usage`）；Playwright 自带浏览器下载路径不在镜像内，离线容器不能下载。
- CLI `ordexa-verifier-linux`:
  - `install --base <dir> --source <repo> --commit <id> [--base-image python:3.12-slim] [--docker <cmd>] [--dry-run]`：创建目录、复制代码、生成密钥、写 `allowed_signers`/`verifier.pub`/`tools.json`/`COMMIT`、构建基础镜像（非 dry-run）。
  - `serve [--base <dir>] [--once]`：drain 队列（`--once` 处理到空并退出；否则循环）；在 `<base>/heartbeat` 写心跳（见 §9）；SIGTERM/SIGINT 写 `stopped` 并退出 0。
  - `start [--base <dir>]` / `stop [--base <dir>]`：后台启动/停止 `serve`（见 §10）；已有存活服务时 `start` 报告 already running 并退出 0。
  - `status [--base <dir>]`：打印目录/镜像/队列/最近结论/心跳摘要与 `service:` 行（只读）。
  - 环境变量：`ORDEXA_VERIFIER_DIR`（默认 base）、`ORDEXA_DOCKER`（默认 `docker`，本沙箱可用 `sudo -n docker`）、`ORDEXA_DOCKER_DNS`。
- 测试：`tests/test_l2_container.py`（需 Docker 时跑真实容器用例，其余 Unit/service 用例始终跑；无 Docker 时 Docker 用例按 NOT_RUN 跳过）。
  - 用现有测试夹具风格创建小型 Ordexa 项目（例如复用 `install.sample(repo, browser=False)` 或临时项目），走完整链路：`protocol.request(repo, "task", "T-0001", commit, queue=<base>/queue)` → `container.serve(base, once=True)` → 读 `results/<id>.json`（+`.sig`）→ 断言 pass/fail/错误分类、返回字段与 P2d 协议一致；再发 `suite`/`audit` 请求，断言 `audit` 结论（task/delivery verdict）。
  - 安全负例：bundle 错误、内容键不符、请求乱码、重复请求同 (kind,name,commit) 不再产生第二份结果、symlink 队列文件被拒绝、容器无网络（可在测试内用容器内尝试连接失败或从 message 检查）。
  - `sign.write` 生成的签名必须可用 `allowed_signers` 验证（`ssh-keygen -Y verify` 或 `sign`/`status` 辅助）。
  - 与既有 `test_p2d*.py` 不冲突（不修改其预期；alt 代码独立）。

## 4. 验证边界与后续

- **预算**：原 P2 核心上限 11,000（失败 11,200）未计 builder 接入；本次 P2d-alt builder 侧把核心累计上限调到
  13,000（失败 13,200，`tools/check_budgets.py`），范围仅本次接入的 builder 代码与接线。

- v1 验证者侧 + CLI 可手工通过 `protocol.request`/`ordexa-verifier request` 投递请求并读结论；builder 侧已接入（见 §5）。
- **builder 侧（P2d-2 等价）已接入**：`ordexa/verifier/builder.py` 与 `init/doctor/next/verify/close/handoff` 的接线，
  含 `verify --audit`（见 §5）。未接入项见 §5 末尾（L2 fail 自动 reopen）；心跳 v1 见 §9。本设计中的 CLI 仍是其调用对象。
- 强外部锚：GitHub Actions 等价流程后续接入（L2-CI）。
- 完成后更新 `README.md`/`SKILL.md` 中 L2 相关限制说明（仅本分支，范围为 P2d-alt 文档/测试；避免破坏 P2d macOS 语义）。

## 5. v1 实现记录与偏差

- **builder 侧（`ordexa-l2-builder`）**：新增 `ordexa/verifier/builder.py`（配置检查、`results/*.json` 经
  `log/results.log` 的 sha256 与 `allowed_signers` + `ssh-keygen -Y verify -n ordexa-l2@1` 验签、队列读取、
  `status.py` 的 task/delivery 判定、请求去重、doctor/next/verify/DELIVERY/HANDOFF 文案）。
  `init --verifier <dir>`（或 `ORDEXA_VERIFIER_DIR` 下存在 `verifier.pub` 时自动采用）写
  `config["verifier"] = {"key", "dir"}`；`close T` 成功后请求 `task`、`close M` 成功后请求 `suite`（DEMO/未配置
  保持旧行为；同 (kind,name,commit) 未出错结论或队列中已存在则不重复；第二个 error 后停止）；`close`/`next`/
  `handoff`/`verify` 显示请求、pending（队列位置）、error、failed、no L2 needed；`DELIVERY.md`/`HANDOFF.md`
  的等级列只在验签通过的 DONE@L2 显示 L2；验签不可用（缺 ssh-keygen/allowed_signers）时只读未验签并在输出标注
  advisory，不按 L2 计入。DONE 任务按各自最新通过 close 的内容键判定（P2d §6.2），交付按 HEAD 的内容键。
  `next` 在交付只差 L2（任务/里程碑与文档已齐）时自动请求 suite（`handoff` 也会），`verify`/`next` 的 L2 摘要
  为 advisory，不改变退出码（`E18`/`E21` 除外）。
- **`verify --audit`**：`ordexa verify --audit [--audit-timeout <秒>]`（默认 600 秒，1 秒轮询）读取 HEAD 内容键上
  已验签（`results.log` sha256 + `allowed_signers`/`ssh-keygen`）的 `audit` 语句（`kind=audit, outcome=audited`，
  commit 为 HEAD 或祖先；多份取最新）；已有则立即打印，没有则以 `request_job(..., "audit", "-", head)` 请求一次
  （按内容键 + 祖先去重，audit 不按 name，error 两次后停止），等待已验签结论出现；对应 error 或超时退出 1。
  输出 HEAD 短提交、完整内容键 `key SHA256:…`、audit statement id、签名/verifier 来源（key/signer/dir/commit）、
  delivery verdict 与 failed/missing tokens、每个任务的 verdict 与失败令牌、被拒绝语句。已验签的 audit 即使
  verdict 为 fail/pending 也打印并退出 0（明确显示失败，不冒充通过）；未配置/状态失败/DEMO/未验签/error/超时
  退出 1；未验签模式只列 advisory 且不请求 audit；未配置时输出 `L2 audit unavailable: …`，不崩溃。
  `verify --audit` 是独立模式，不运行常规 verify 规则；`--quick`/`--all` 仍只影响非 audit 模式。
- **E18**：新增规则与 `verify`/`next`/`close`/`handoff` 阻断（review/confirmation 带 `verified: true`）；
  **E21**：扩展为 `verifier` 配置也须匹配最新 amendment（无 amendment 时比对 git 历史中 config 首次加入的值；
  shallow/grafted 仓库要求 amendment）；amendment 接受 `verifier`（对象或 null），apply 写 config；`help/verifier.md`
  新增，`help/verify.md` 增 E18 并保持 ≤1,200 tokens。规则总数 23（cap 23）。
- **偏差/遗留**：`verify --audit` 已实现（见上），其 `audit` 需验证者 `serve` 在运行，由宿主机只读验证者自己的
  结果与日志（不进容器）；打印签名 audit 退出 0（verdict 为 fail/pending 也不冒充通过），不可用/未验签/error/
  超时退出 1。L2 fail
  不自动改写任务为 REOPENED（只在状态/next/verify 报 `L2 failed` 与 tokens；旧 close 的 L2 失败若被 HEAD 键的已验签
  suite 覆盖，按 §6 以 `DONE@L2 (superseded)` 展示，不重开任务、不改台账/历史）；Linux 心跳 v1 见 §9，doctor 的
  verifier 行显示 key/dir/commit/queued/results/最近结论/heartbeat；`init` 不自动探测 `/var/lib/ordexa-verifier`
  （用 `--verifier` 或 env）；`verify` 的 L2 失败是 advisory。
- 代码：`ordexa/verifier/container.py`（安装、队列服务、Docker 运行、宿主机审计、签名）、
  `ordexa/verifier/service.py`（后台服务 start/stop/status）、
  `ordexa/verifier/container_entry.py`（容器内入口）、`bin/ordexa-verifier-linux`（`install`/`serve`/`start`/`stop`/`status`）。
  复用 `protocol.py`、`job.py`、`sign.py`、`status.py`，未改动既有验证者模块（`job.job` 的 task/suite 路径原本就不读
  `places`，容器入口传 `None` 即可）。
- `tools.json`：`git`、`ssh_keygen`、`python`、`shadow`（宿主机审计静态结果文件列表用）、`docker`（命令字符串）、
  `base_image`（`ordexa-verifier-base:<sha12>`）、`base_image_source`（如 `python:3.12-slim`）、`base_image_id`、
  `dns`、`images`（已构建基础/项目镜像的 ID 映射；serve 构建/复用项目镜像时更新）。
- 基础镜像按 Dockerfile 内容 sha12 打标签，镜像已存在则跳过构建；项目镜像按 `base_image + requirements.txt`
  文本 sha12 打标签并缓存，项目镜像 ID 记入 `tools.json.images`。
- `requirements.txt` 仅接受普通 PEP 508 行（名称、可选 extras、版本比较符、`--hash=sha256:`）；空文件/仅注释用
  基础镜像；含 `-e`、URL、pip 选项等行按错误处理（写 `error` statement，不执行 pip）。构建期需要网络与
  `BUILD_DNS` 的 resolv.conf bind-mount 技巧（默认 `1.1.1.1 8.8.8.8`，`ORDEXA_DOCKER_DNS` 可覆盖）。
- 容器 `docker run` 参数同 §3；另在服务进程非 root（测试 harness）时加 `--user <uid>:<gid>`，并把 tmpfs 的
  `mode=1777`、`HOME=/tmp` 显式给出，使挂载目录中容器写出的文件可由 harness 清理；生产 root 运行与 §3 相同。
  超时后杀 docker 客户端进程组并 `docker rm -f ordexaL2-<id>`，签名器得到 `timed_out` 写 `error`（`timeout`）。
- `container_entry.py`：调用 `job.limits(True)`（容器由 `--pids-limit 256` 限进程数，`RLIMIT_FSIZE` 仍设为 2 GB），
  以容器内 `git`/`python` 与 `install.SHADOW` 计算 `shadow`，调用 `job.job(None, /work, request, tools)`；
  任何 `Invalid`/异常写成 `{"request": ..., "error": ...}` 并退出 0（仅写 message 失败时退出 1）。
- 队列与错误：`read_plain` / 不跟随链接的 bundle 拷贝拒绝 symlink、hardlink、FIFO、超限文件；坏请求→签名
  `error`（`invalid request: ...`）；坏 bundle/内容键不符/运行错误由 job message 或 signer 写成签名 `error`；
  ID 已在 log 或结果文件已存在则跳过不覆盖；task/suite 的 (kind,name,commit) 已有非 error statement 则丢弃
  （audit 不丢弃）；丢弃与异常记在 `<base>/work/serve.log`，队列文件处理后清除，`work/<id>` 结束即删除。
- 宿主机 audit 不启容器：用 `tools.json` 的宿主机 git 执行 `job.job(AltPlaces(base), work/<id>, request, tools)`；
  静态 `result_files` 的 shadow 列表来自安装时宿主机 python（与容器内 python 的 shadow 列表可能略有差异，
  仅影响 review 辅助列表）。
- `install` 不做 `--source` 干净/HEAD 校验（按 `--commit` 写 `COMMIT`，复制当前工作树）以便非 root harness 测试；
  基础目录默认 `/var/lib/ordexa-verifier`，显式 `--base` 可在非 root 下使用。
- 测试：`tests/test_l2_container.py`（Unit 无 Docker 始终跑；`DockerTests` 用真实 Docker，缺 Docker/ssh-keygen
  时以 `NOT_RUN` 跳过）；覆盖 task/suite/audit、失败与脱敏、各类 error、重复/并发同批请求、无网络
  （`--network none` + 容器内连接外部地址得到 `ENETUNREACH`）、`requirements.txt` 项目镜像（`six`）、
  Playwright + `/usr/bin/chromium` 浏览器 E2E（`playwright==1.66.1`）、超时清理、
  签名 `ssh-keygen -Y verify` 与 CLI `install`/`serve --once`/`status`；心跳单测覆盖 `--once` 最终状态、
  `status` 心跳行/坏文件、写失败不阻断 serve、空闲刷新与 SIGINT 后的 `stopped`。
- 已知限制：基础镜像含 `chromium` + `fonts-liberation`，但不含 Playwright 及其下载的浏览器——项目须在
  `requirements.txt` 声明 `playwright`，测试启动 `/usr/bin/chromium`（或设
  `PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium`），离线容器不能下载浏览器；容器无外网、无宿主机 Docker
  daemon（依赖宿主 Docker/外网的部署测试不能作为 L2 场景测试）；单用户拥有免密 `sudo` 的沙箱不是密码学强 L2
  （构建者可取得 root）；`serve` 假定单进程顺序运行，无跨进程锁；无 launchd/systemd 风格的守护/自动重启/崩溃恢复
  （`serve` 只写 `<base>/heartbeat` 供检查，见 §9；`start`/`stop` 只做单机后台进程管理，见 §10；崩溃遗留的
  `work/<id>` 由下次同 ID 处理时清理或手工清理，不补签未完成请求）；builder 侧 `verify --audit` 依赖 `serve`
  运行，宿主机 audit 只读验证者自己的结果。

## 6. 历史任务级 L2 失败：superseded 展示

当任务在旧 close 内容键上的 L2 请求失败（例如断言绑定单机环境），随后 HEAD 的内容/测试已修复并由已验签 suite
覆盖时，builder 在状态展示层把旧失败标为被取代，而不是重开任务或篡改历史。

- **触发条件（全部满足）**：`mode == "verified"`（语句经 `ssh-keygen -Y verify` 验签，未验签 advisory 不处理）；
  任务在 close 键上的状态为 `L2 failed`（`verdict == "fail"`；`L2 unverified` 的未验签失败不处理）；close 内容键
  `key != head_key`（HEAD 已有内容变更；同键不处理）；用
  `status.task_verdict(tid, live_tokens, statements, facts_head, head_key, queue)` 在 HEAD 键重算得到
  `verdict == "pass"`（HEAD 键上已验签的 suite 语句覆盖并通过该任务全部 live 令牌）。HEAD 无通过 suite、suite 缺
  令牌或某令牌失败时保持原 `L2 failed` 行为；只对失败任务做这一次额外判定。
- **结果**：任务项 `status` 为 `DONE@L2`（`PASS`）、`level == "L2"`、`verdict == "pass"`、
  `label = "DONE@L2 (via signed suite at HEAD; earlier L2 failure at <close-short> superseded)"`；`doc_level_cell`
  返回 `"L2"`（DELIVERY.md/HANDOFF.md 等级列显示 L2），`lowest_level` 在交付也 `pass` 且其余任务无非 pass 时为
  `"L2"`（不再出现“最低等级 L1 + delivery L2 pass”的矛盾）。`report_lines` 不再输出未解决的 `L2 failed` 行，只保留
  一行 `superseded earlier close failure at <short>` note；`summary_line`/`doc_lines` 展示新 label 与 superseded。
- **历史字段**：任务项保留 `superseded_fail = {"close", "key", "verdict", "failed", "reasons", "label",
  "statements"}`，记录旧 close 提交/内容键、失败令牌与原因、原标签与原语句；旧失败仍是历史事实，只是不再算作当前
  未解决状态。builder 只读状态展示，不修改台账、run 记录或 `history.derive` 的任务状态（任务仍为 DONE，不自动
  REOPENED）。
- **不处理**：未验签/伪造签名（被拒绝的语句不进入判定）、close 键以外键上的失败（本来就不影响 close 键判定）、
  HEAD 键与 close 键相同（同一内容）、HEAD 键 suite 未覆盖任务令牌或令牌失败。

## 7. 请求去重（内容键 + 祖先关系）

builder 的 `request_job`（`close`、自动 suite、`handoff`）在解析出请求提交并算出内容键 `key` 后，按保守规则
去重，避免仅改变不计入内容键的文件（`HANDOFF.md`、`plan/DELIVERY.md`、`.ordexa/...`）的相邻提交重复投递同一
内容键的 suite：

- **队列中已有**：同 `kind`/`name`、同 `key`，且队列项的 `commit` 是当前请求 `commit` 的祖先（含相等）时，
  不调用 `protocol.request`/不新增队列文件；返回 `status: "queued"`，引用原队列项的 `id`/`position`/`commit`。
- **已有非 error 结论**：同 `kind`/`name`、同 `key`、`outcome != "error"`，且语句的 `commit` 是当前请求
  `commit` 的祖先（含相等）时，不再请求；返回 `status: "concluded"`，引用原语句的 `id`/`outcome`/`commit`。
- **错误计数**：`outcome == "error"` 的语句也按同 `key` 且其 `commit` 是当前 `commit` 的祖先统计，达到 2 次
  后不再请求（返回 `status: "error"`），避免同 key 新提交上无限重试。
- 祖先关系用 `git merge-base --is-ancestor`（`hardened=False` 的 `protocol.Git`）判断；提交非 40 位格式或
  git 无法判断时保守视为不匹配。
- **限制**：同 `key` 但无祖先关系（平行分支，或已有队列项/语句在当前提交的后代）不合并，仍会请求；不同
  `key`（真实计入内容键的变更）始终按正常流程请求，同一 commit 重复调用幂等。验证者侧 `serve` 仍按
  `(kind, name, commit)` 精确去重/跳过而不按内容键，因此整套去重依赖 builder 侧：建议在 HEAD（或其后仅有
  非计数提交时）请求；本规则生效前已投递的同 key 不同 commit 请求不会被 builder 追加，但既有请求仍各自重跑。

## 8. 无 live 场景令牌时的交付状态

已配置验证者的项目在 INTAKE 等尚无需求/场景的阶段没有 live 场景令牌（`every` 为空）。此时 builder 的
`status()` 不采用 `status.delivery_verdict` 对空 `live` 返回的 `fail`（`nothing to deliver: no live scenario
tokens`；纯函数本身行为不变），而是把 `delivery` 记为 `pending`（`failed`/`missing`/`details`/`reasons` 为空，
`queue`/`queue_id`/`error` 为空，`error_count` 为 0，附 `empty: true`）。因此 `next`/`verify`/`DELIVERY.md`/
`HANDOFF.md` 显示 `L2 pending` 而非 `L2 delivery failed`，`lowest_level` 保持 `L1`；`maybe_request_suite` 不对
这种空交付请求 suite。有 live 场景令牌时行为不变。

## 9. Linux 心跳（v1）

`serve` 在 `<base>/heartbeat` 写一个普通 JSON 文件（0644，临时文件 + `os.replace` 原子替换，临时文件 `O_NOFOLLOW`；
`install` 不删除已有 heartbeat；heartbeat 在 base 根目录，不参与队列/结果扫描）：

```json
{"schema":"ordexa-verifier-heartbeat@1","pid":123,"state":"idle","updated":1766440000.5,
 "processed":2,"last_id":"0123456789abcdef0123456789abcdef"}
```

- 字段：`schema` 固定 `ordexa-verifier-heartbeat@1`；`pid` 为 `serve` 进程；`state` 为 `serving`（处理请求中）、
  `idle`（等待/空闲）、`once_done`（`--once` 队列已空退出）、`stopped`（KeyboardInterrupt 或异常退出）；
  `updated` 为 Unix 秒（浮点）；`processed` 为本次 `serve` 启动后已处理的请求数（每次启动从 0 计，含被丢弃的
  重复/坏请求）；`last_id` 为本次最近处理的请求 ID 或 `null`。
- 更新时机：启动写 `idle`（0/null）；取到请求写 `serving`，处理完计数并写 `idle`（`last_id` 更新）；空闲循环
  每约 2 秒重写 `idle`；`--once` 队列空写 `once_done` 并保留文件；KeyboardInterrupt（含 SIGINT/SIGTERM）/异常退出写 `stopped`。
  写心跳失败只记入 `<base>/work/serve.log`（同一错误去重），不影响 serve 主流程。
- 可见性：`ordexa-verifier-linux status` 增加 `heartbeat: none` / `heartbeat: malformed (...)` /
  `heartbeat: <state> <age> (pid N, processed N, last_id <id|->)` 行（只读、坏文件不崩）；builder 的
  `info()`/`status()` 携带解析后的 `heartbeat`（`state`/`age`/`pid`/`processed`/`last_id`，坏文件为 `error`），
  `doctor` 的 `verifier ok` 行追加 `; heartbeat ...`。年龄由读取时的本地时钟与 `updated` 计算（超时为负时记 0）；
  只表示“最近一次心跳”，**不证明进程当前存活**，也不判断 `pid` 是否仍存在。
- 限制（v1 不做）：无守护/自动重启/崩溃恢复（由外部 systemd/CI/cron 负责拉起）；无跨主机/远程心跳、无认证
  （与 base 目录权限同一信任边界）；不替代已签 audit/status 判定；不做跨进程锁或并发 `serve` 仲裁。

## 10. 后台服务管理 `start`/`stop`/`status`（v1）

单机、单用户的轻量后台 `serve` 管理（不要求 root/systemd，可在沙箱/普通 Linux 用户下工作）；目标是免去手工
`nohup`/前台运行，让 `verify --audit` 所需的 `serve` 由一条命令拉起与停止。**不做**：systemd/launchd 单元、
自动重启/崩溃恢复、跨主机或远程管理、Windows、多用户隔离、跨进程锁（`serve` 仍假定单进程顺序运行）。

- **PID 文件** `<base>/serve.pid`（0644，临时文件 `O_NOFOLLOW` + `os.replace` 原子写）：
  `{"schema":"ordexa-verifier-service@1","pid":123,"started_at":1766440000.5,"base":"<resolved base>"}`。
  读取用 `O_NOFOLLOW` + `fstat` 校验普通文件/单链接/≤4096 字节，并校验 schema、`pid` 为 `2..2^22` 的整数、
  `started_at` 有限数值、`base` 与解析后的 base 完全一致；损坏、越界、非数字、符号链接、base 不符均按 stale
  处理（`start`/`stop` 清理，`status` 标 stale 不崩溃）。
- **`start [--base <dir>]`**：先按 `serve` 相同规则拒绝未安装 base（无 `tools.json`）；若已有存活服务（pid 文件
  有效、`kill(pid,0)` 存活、`/proc/<pid>/cmdline` 含解析后的 base）则打印
  `already running (pid N, base <dir>)` 并**退出 0**（幂等），不启动第二个；陈旧/损坏 pid 文件先清理。随后用
  `subprocess.Popen([sys.executable, <bin>/ordexa-verifier-linux, "serve", "--base", <dir>], stdin=DEVNULL,
  stdout/stderr 追加 <base>/log/serve.out, start_new_session=True)` 启动；`<base>/log` 缺失时建 0755、拒绝
  符号链接；`start` 自身退出不影响子进程（新会话、无控制终端）。写 pid 文件后最多等 5 秒轮询子进程存活与
  heartbeat 的 `pid` 匹配；子进程提前退出则清理 pid 文件并退出 1（日志见 `log/serve.out`）；成功打印
  `started (pid N, base <dir>, log <base>/log/serve.out)` 并退出 0。
- **`stop [--base <dir>]`**：读 pid 文件；缺失或进程已退出/为僵尸或 cmdline 不匹配该 base
  （`/proc/<pid>/cmdline` 可读时不含该 base）→ 清理陈旧 pid 文件，打印
  `not running (removed stale pid file: ...)`（缺失时 `not running (no pid file)`），退出 0，**绝不向不相关进程
  发信号**。存活则发送 SIGTERM，每 0.05 秒轮询最多 10 秒；仍存活则 SIGKILL 并最多再等 2 秒；清理 pid 文件，
  打印 `stopped (pid N[, after SIGKILL], base <dir>)` 退出 0。`/proc` 不可用或 cmdline 不可读（非权限/存在性
  错误）时保守降级为 pid + `kill(pid,0)` 存活判断；僵尸视为已退出（`/proc/<pid>/stat` 状态 `Z`）。
- **`serve` 信号**：`SIGTERM` 与 `SIGINT` 一样触发 `<base>/heartbeat` 写 `stopped` 并以 0 退出（非主线程安装
  失败时忽略）；`--once` 仍写 `once_done`。`start` 启动的后台 serve 被 `stop` 后 heartbeat 为 `stopped`。
- **`status [--base <dir>]`**：保留原有目录/队列/镜像/最近结论/心跳行，追加只读一行：
  `service: running (pid N, started <age>, pid file <base>/serve.pid)` /
  `service: stale pid file (<path>: <reason>)` / `service: not running (no pid file)`；`heartbeat:` 行照旧显示
  `idle`/`serving`/`stopped`/`once_done` 或 `none`/`malformed`。不修改任何文件。
- **日志与竞争**：`log/serve.out` 以 `O_APPEND|O_NOFOLLOW` 打开追加 `serve` 的 stdout/stderr，不触碰
  `results.log`；`start` 先检查已有服务再启动，`stop` 等待（必要时 SIGKILL）进程退出后才删 pid 文件，避免留下
  孤儿或在旧进程存活时再启动。审计/结论文件与 §3/§5 相同，不由服务管理改动。
- **限制（v1 不做）**：无 systemd/launchd、自动重启、崩溃恢复或开机自启；无跨主机/远程与 Windows 支持；无跨进程
  锁（并发 `start` 极小窗口仍可能竞争）；`start` 只跟踪自己写下的 pid 文件，不接管手工启动的无 pid 文件 `serve`。
