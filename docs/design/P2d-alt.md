# P2d-alt: Linux 容器 L2 验证者（替代方案，v1 草案）

状态：v1 已实现（验证者侧 + CLI，`ordexa-l2-alt`），作为 `docs/design/P2d.md`（macOS 本机验证者，冻结）的 Linux 替代；builder 侧（P2d-2 等价）未接入。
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
  keys/id_ed25519        ed25519 私钥（root/验证者所有）
  verifier.pub           公钥
  allowed_signers        `ordexa-verifier namespaces="ordexa-l2@1" <pub>`
  code/                  验证者自己的 ordexa 代码副本（`ordexa/`、`ordexa_runtime/`、`bin/`）
  work/                  每次任务的临时目录（bundle 校验、container 输入/输出）
  tools.json             运行所需工具路径与构建参数
  COMMIT                 验证者代码副本来历（版本/提交标记）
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
- 基础镜像：`<base>/code/Dockerfile.verifier`（`python:3.12-slim` + `git` + `pytest==8.4.2` + `tomli==2.5.0` + `iniconfig==2.1.0`；构建参数 `BUILD_DNS` 默认 `1.1.1.1 8.8.8.8`，与 community-repair Dockerfile 相同的 resolv.conf bind-mount 技巧）。Playwright/Chromium 不进基础镜像（后续配置项目 requirements/扩展）；v1 采用项目镜像按 requirements 安装，若需要浏览器由项目 requirements/后续增量提供。
- CLI `ordexa-verifier-linux`:
  - `install --base <dir> --source <repo> --commit <id> [--base-image python:3.12-slim] [--docker <cmd>] [--dry-run]`：创建目录、复制代码、生成密钥、写 `allowed_signers`/`verifier.pub`/`tools.json`/`COMMIT`、构建基础镜像（非 dry-run）。
  - `serve [--base <dir>] [--once]`：drain 队列（`--once` 处理到空并退出；否则循环）。
  - `status [--base <dir>]`：打印目录/镜像/队列/最近结论摘要（只读）。
  - 环境变量：`ORDEXA_VERIFIER_DIR`（默认 base）、`ORDEXA_DOCKER`（默认 `docker`，本沙箱可用 `sudo -n docker`）、`ORDEXA_DOCKER_DNS`。
- 测试：`tests/test_l2_container.py`（需 Docker；无 Docker 时相关用例按 NOT_RUN 跳过，纯函数/路径用例始终跑）。
  - 用现有测试夹具风格创建小型 Ordexa 项目（例如复用 `install.sample(repo, browser=False)` 或临时项目），走完整链路：`protocol.request(repo, "task", "T-0001", commit, queue=<base>/queue)` → `container.serve(base, once=True)` → 读 `results/<id>.json`（+`.sig`）→ 断言 pass/fail/错误分类、返回字段与 P2d 协议一致；再发 `suite`/`audit` 请求，断言 `audit` 结论（task/delivery verdict）。
  - 安全负例：bundle 错误、内容键不符、请求乱码、重复请求同 (kind,name,commit) 不再产生第二份结果、symlink 队列文件被拒绝、容器无网络（可在测试内用容器内尝试连接失败或从 message 检查）。
  - `sign.write` 生成的签名必须可用 `allowed_signers` 验证（`ssh-keygen -Y verify` 或 `sign`/`status` 辅助）。
  - 与既有 `test_p2d*.py` 不冲突（不修改其预期；alt 代码独立）。

## 4. 验证边界与后续

- v1 只做验证者侧 + CLI（可手工通过 `protocol.request`/`ordexa-verifier request` 投递请求并读结论）。
- **builder 侧（P2d-2 等价）留待下一步**：`init/doctor/next/verify/close/handoff` 读写 `verifier` 配置、请求任务/suite、`DONE@L2`/`DELIVERY` 等级、E18/E21、结果文件与 `diagnose`。本设计中的 CLI 是它未来的调用对象。
- 强外部锚：GitHub Actions 等价流程后续接入（L2-CI）。
- 完成后更新 `README.md`/`SKILL.md` 中 L2 相关限制说明（仅本分支，范围为 P2d-alt 文档/测试；避免破坏 P2d macOS 语义）。

## 5. v1 实现记录与偏差

- 代码：`ordexa/verifier/container.py`（安装、队列服务、Docker 运行、宿主机审计、签名）、
  `ordexa/verifier/container_entry.py`（容器内入口）、`bin/ordexa-verifier-linux`（`install`/`serve`/`status`）。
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
  （`--network none` + 容器内连接外部地址得到 `ENETUNREACH`）、`requirements.txt` 项目镜像（`six`）、超时清理、
  签名 `ssh-keygen -Y verify` 与 CLI `install`/`serve --once`/`status`。
- 已知限制：基础镜像不含 Playwright/Chromium（后续由项目 requirements 或扩展基础镜像提供）；单用户拥有免密
  `sudo` 的沙箱不是密码学强 L2（构建者可取得 root）；`serve` 假定单进程顺序运行，无跨进程锁；无 launchd
  风格的守护/心跳/重启恢复（崩溃遗留的 `work/<id>` 由下次同 ID 处理时清理或手工清理，不补签未完成请求）；
  builder 侧未接线。
