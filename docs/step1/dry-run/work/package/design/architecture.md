# 架构

## 1. 技术栈
| 用什么 | 版本 | 为什么 |
|---|---|---|
| Python | 3.13 | 官方 slim 镜像，Django 5.2 支持 |
| Django | 5.2.20 LTS | 登录、会话、迁移、防跨站提交都自带；支持到 2028 年 4 月 |
| PostgreSQL | 18 | 行锁和检查约束守住库存 |
| psycopg | 3.3.11 | Django 用的驱动 |
| gunicorn | 27.0.1 | 跑 Django，3 个进程 |
| openpyxl | 3.1.5 | 读名单、写月表 |
| Caddy | 2.10 | HTTPS 证书自动办、转发、发静态文件 |
| 前端 | 没有框架 | Django 模板加一个 `app.js`；没有构建步骤 |
| 测试 | pytest 9.2.0、pytest-django 4.14.0、@playwright/test、@axe-core/playwright | 都能出 JUnit 报告 |
| 检查 | ruff 0.17.8、mypy 2.5.0 | |

不用 Django 自带的管理后台：它能绕过流水直接改库存。不用 Django REST framework：39 个接口都很小，输入检查用一层自己的函数就够。

## 2. 目录
| 目录 | 管什么 | 不许放什么 |
|---|---|---|
| `config/` | settings、urls、wsgi | 业务规则 |
| `supplies/models.py` | 表，和 `design/data.sql` 一致 | 规则 |
| `supplies/services/` | 每个动作一个函数：`requests.py`（提交、批准、驳回、撤回、发货、取消、退回）、`stock.py`（进货、盘点、作废、物品）、`people.py`（导入、停用、身份、审批人、密码）、`reports.py`（流水公式、月表、xlsx） | HTTP、HTML |
| `supplies/queries.py` | 每个读接口一个函数，返回 api.json 里的结构；页面和接口都用它 | 改数据 |
| `supplies/access.py` | 谁能看、谁能做；`visible_requests(account)`、`need(account, 'warehouse')` | |
| `supplies/api.py` | `/api/` 下的入口：取输入、调 services 或 queries、把 `Refused` 变成状态码 | 规则、SQL |
| `supplies/pages.py` | 12 个页面的入口，调 `queries.py` 后渲染模板 | 规则 |
| `supplies/errors.py` | `Refused(code, message, details)` 和 api.json 里 `x-error-messages` 的原话 | |
| `supplies/management/commands/` | `create_admin`、`reset_admin`、`verify_stock`、`after_restore`、`cleanup` | |
| `supplies/templates/`、`supplies/static/` | 模板、`tokens.css`（照抄 `design/tokens.css`）、`app.css`、`app.js` | 外网地址 |
| `scripts/` | `smoke.py`、`mark.py`、`read.py`（部署演练用）、`backup.sh`、`restore.sh` | |
| `tests/` | `unit/`、`api/`、`e2e/`、`a11y/` | |

## 3. 一次请求怎么走
以批准为例：
1. `app.js` 的 `send('POST', '/api/requests/12/approve')` 带上 cookie 和 X-CSRFToken，按钮变成“正在提交……”。
2. Caddy → gunicorn → Django 中间件：会话 → 防跨站 → `supplies.middleware.Gate`（没登录 401，待改密码 403，给请求编号，记日志）。
3. `supplies/api.py: approve` 取出登录的人，调 `services/requests.py: approve(account, request_id)`。
4. `approve` 开一个事务：查能不能批 → 条件更新状态 → 按物品编号从小到大占用 → 写步骤 → 提交。任何一步不满足就抛 `Refused`，整个事务退回。
5. `api.py` 把结果用 `queries.get_request` 取成 JSON 返回；`Refused` 变成 api.json 里写的状态码和原话。
6. `app.js` 成功就跳到页面指定的地方，把提示放在 `sessionStorage`，新页面显示一次；失败把 `message` 或 `details.errors` 放进对话框。

打开页面是另一条路：`supplies/pages.py` 调同一个 `queries.py`，把结果直接渲染进 HTML，不再发接口请求。

## 4. 登录和权限
- 账号表是 Django 的自定义用户（`AbstractBaseUser`，登录名是 `employee_no`）。密码用 Django 默认的 PBKDF2。
- 会话存数据库，12 小时没有操作过期（`SESSION_SAVE_EVERY_REQUEST = True`，`SESSION_COOKIE_AGE = 43200`）。cookie 只走 HTTPS、HttpOnly、SameSite=Lax。
- 每次请求都重新读账号，停用、改身份、改审批人从下一次请求生效。改密码、重置密码会让会话里的密码指纹对不上，别处的登录失效。停用时另外删掉他的会话。
- 权限只在 `access.py` 判断，`services` 和 `queries` 的第一行都调它。看不到的单和做不了的动作都抛 `NOT_FOUND`（404）。
- 登录限制用 `login_attempt` 表：事务里锁住工号那一行，先看 `locked_until`，再验密码；错一次加 1，到 5 就写 `locked_until = 现在 + 15 分钟` 并把次数清零；对了就删掉这一行。工号不存在也照样计数，并照样算一次哈希。

## 5. 规则由谁守住
编号是 `model.md` 第 3 节的。
| 模型里的规则 | 靠什么 | 在哪 |
|---|---|---|
| 1 在库 ≥ 已占用 ≥ 0 | 检查约束，加带条件的更新 | `item` 表；`services/requests.py: approve` |
| 2 已占用 = 待发货的合计 | 事务：改状态和改占用在一起；`verify_stock` 核对 | `services/requests.py` |
| 3 在库 = 流水合计 | 事务：只有 `services/stock.py: move()` 能改在库，它同时写流水；`verify_stock` 核对 | 同左 |
| 4 总值 ≥ 0，等于流水金额合计，在库 0 时为 0 | 检查约束；`move()` | `item` 表 |
| 5 总件数 1 到 50，等于明细合计，同物品一行 | 检查约束和唯一约束；合计由 `submit` 算 | `request`、`request_line` |
| 6 每行一条发货流水 | 部分唯一索引 `stock_entry_ship_once` | `stock_entry` |
| 7 0 ≤ 累计退回 ≤ 数量，等于没作废的退回合计 | 检查约束；事务 | `request_line` |
| 8 驳回、取消要有原因 | 检查约束 | `request_step` |
| 9 批准人不是申请人 | 检查约束 `decided_by IS DISTINCT FROM applicant_id` | `request` |
| 10 提交时不超限额 | 事务里锁住申请人那一行再合计 | `services/requests.py: submit` |
| 11 待批准的都有人能批 | 人员锁（第 6 节）加检查 | `services/people.py: ensure_everyone_can_be_approved()` |
| 12 汇总 = 流水合计 | 汇总和明细从同一条查询来，汇总在程序里由明细加出 | `services/reports.py` |
| 13 至少一位在用的管理员 | 人员锁加检查 | `services/people.py` |
| 14 停用的人没有待批准的申请 | 人员锁；停用时撤回 | `services/people.py: deactivate` |
| 流水、步骤、改动记录不能改 | 触发器 `refuse_change` | 三张表 |

## 6. 事务、并发、重复请求
**人员锁**：`pg_advisory_xact_lock(7001)`。提交申请取共享的（`pg_advisory_xact_lock_shared(7001)`），互不阻挡；导入确认、停用、启用、改身份、加和去掉审批人取独占的。取到之后重新读操作人自己，已停用当没登录，已不是管理员回 404。
**锁的顺序**固定：人员锁 → 申请行 → 物品行（按 id 从小到大）。都按这个顺序，不会死锁。

| 动作 | 一起成功的几步 | 锁什么 | 怎么认出重复 |
|---|---|---|---|
| 提交 | 检查、取单号、写申请、明细、步骤 | 人员锁（共享）；`SELECT … FROM account WHERE id = 本人 FOR UPDATE`；单号用 `INSERT INTO request_counter … ON CONFLICT (month) DO UPDATE SET last_no = request_counter.last_no + 1 RETURNING last_no` | `UNIQUE (applicant_id, submit_token)`；锁住本人后先查有没有，有就返回那张 |
| 批准 | 改状态、占用、写步骤 | 人员锁（共享）；`UPDATE request SET status='approved', decided_by=$me, approved_at=now() WHERE id=$1 AND status='pending'`，0 行就看现在的状态；再逐种 `UPDATE item SET reserved = reserved + $q WHERE id = $i AND on_hand - reserved >= $q`，0 行就记下这种，全部试完后有不够的就整个退回，再读一次可领数写进提示 | 状态已是 approved、步骤里批准的人就是我：返回 200 |
| 驳回、撤回 | 改状态、写步骤 | 同样的条件更新 `WHERE status='pending'` | 同上，看最后一步是不是我做的同一个动作 |
| 发货 | 改状态、扣在库和已占用、写金额、流水、步骤 | `UPDATE request … WHERE status='approved'`；`SELECT … FROM item WHERE id = ANY(…) ORDER BY id FOR UPDATE`；算金额后更新 | 同上；另有 `stock_entry_ship_once` |
| 取消 | 改状态、减已占用、步骤 | 同发货，`WHERE status='approved'` | 同上 |
| 退回 | 改累计退回、加在库、流水、步骤 | `SELECT … FROM request WHERE id … FOR UPDATE`；物品行 `FOR UPDATE` | `UNIQUE (action_token, item_id)`；锁住后先查 |
| 进货、盘点、作废 | 改在库和总值、流水；作废退回还改明细 | 物品行 `FOR UPDATE`（作废退回先锁申请行）；盘点比对 `expectedOnHand`；作废比对“最大的流水 id 就是它” | 同退回；作废另有 `voids_entry_id` 唯一 |
| 停用、改身份、审批人、导入确认 | 改人、撤回申请、改动记录、删会话 | 人员锁（独占）；全部改完之后检查规则 11、13，不满足就整个退回 | 见 api.json 的 `x-idempotency`；导入看 `confirmed_at` |

退回的金额、发货金额、盘点总值都用整数“分”算，四舍五入写成 `(2 * a * b + c) // (2 * c)`，不用浮点。
事务隔离级别用默认的读已提交。碰到死锁或锁超时（`lock_timeout = 5s`）返回 503，提示“刚才太忙，没有做成，请再点一次。”

## 7. 后台任务和事件
没有队列。`backup` 容器里的 cron 跑三件事，都可以重复跑：
- 02:30 `backup.sh`：`pg_dump -Fc` 到 `BACKUP_DIR`，先写临时名，成功后改名，用 `pg_restore -l` 看一遍，再写 `backup_run`，删掉第 31 份以后的。失败写 `ok = false` 和错误，不重试，下一天照跑。
- 03:00 `cleanup`：删过期的会话、1 天前的名单预览、90 天前的 `backup_run`。
- 03:10 `verify_stock`：核对规则 1 到 4 和 7，不对就写错误日志并列出物品。
谁看得到：备份停了由 `getNav.backupLateHours` 显示红条；其他看日志。

## 8. 配置和密钥
| 环境变量 | 用途 | 是不是密钥 | 缺了会怎样 |
|---|---|---|---|
| `SECRET_KEY` | 会话和防跨站签名 | 是 | 不启动 |
| `DATABASE_URL` | 连数据库 | 是 | 不启动 |
| `POSTGRES_PASSWORD` | 数据库容器的密码 | 是 | 数据库不启动 |
| `SITE_HOST` | 公司给的域名，用于证书和 `ALLOWED_HOSTS` | 否 | 不启动；演练用 `localhost` 和 Caddy 自签证书 |
| `BACKUP_DIR` | 备份放哪，最好挂另一台机器的目录 | 否 | 用 `/backups`，日志里写一行提醒 |
| `PORT` | 对外的 HTTPS 端口 | 否 | 443 |
| `DRILL_PASSWORD` | 只在部署演练里建第一个管理员用 | 是 | 演练停下 |
| `APP_VERSION` | 提交号，健康检查里返回 | 否 | 返回 `unknown` |
| `DEBUG` | 只在开发和测试里开，由 Django 发静态文件 | 否 | 关 |
| `TEST_NOW` | 测试里指定现在的时间；`DEBUG` 关闭时不认 | 否 | 用真实时间 |

## 9. 日志和报警
- 每个请求一行 JSON，写到标准输出：编号（8 位十六进制，出错页上就是它）、工号、方法、网址、状态码、毫秒数；被拒绝的加 `code` 和 `details`；出错的加调用栈。
- 不记：密码、初始密码、cookie、请求的正文、事由。
- 容器日志 `max-size: 10m`、`max-file: 5`。
- 要有人知道的情况只有两种：备份停了（红条）；`verify_stock` 不平（错误日志，维护的人看）。

## 10. 部署、备份、恢复、升级
- `compose.prod.yml` 四个容器：`caddy`（只有它对外）、`web`、`db`（不发布端口，数据卷挂 `/var/lib/postgresql`）、`backup`（同 `web` 镜像，另装 PostgreSQL 18 客户端）。都设 `restart: unless-stopped`。
- `web` 的健康检查是 `GET /api/health`，只跑 `SELECT 1`，所以没有表时也能起来；表由 `migrate` 建。
- 恢复：`scripts/restore.sh <文件>`，要求输入 YES（演练传 `--yes`）→ 写维护标记（`web` 见到就只返回 503“正在恢复数据，请稍候 10 分钟。”；不去停容器，因为 `backup` 容器管不了别的容器）→ 清空库 → `pg_restore --exit-on-error` → `manage.py after_restore`（当月 `request_counter.last_no` 加 500，演练传 `--keep-numbers` 时不加；打印申请数、流水数；跑 `verify_stock`）→ 去掉标记。中途失败标记还在，可以重跑。标记是共享卷 `/run/supplies/restoring` 这个文件，`web` 每次请求看它在不在。目标 4 小时，时间主要花在装机器。
- 演练脚本：`smoke.py` 登录、打开申领页、查到页面上真有“申领”和当前版本号，并确认没登录访问 `/api/people` 是 401。`mark.py` 用接口建一种物品、录进货、导入一个审批人、提交并批准一张申请，把单号和物品名存进 `{dir}/mark.json`。`read.py` 读回那张申请的单号、状态、物品、数量和物品的在库、已占用，按固定顺序打印，不打印时间。三个脚本只用 Python 标准库，只对 localhost 接受自签证书。
- 迁移只加不删：要删的字段先在代码里不用，下一版再删，所以退回上一版不用动数据库。升级前先跑一次备份。

## 11. 性能
| 目标 | 靠什么做到 | 怎么测 |
|---|---|---|
| 95% 的页面 1 秒内 | 列表分页 50 条；`data.sql` 里的索引；每个列表页最多 10 条查询 | `tests/api/test_speed.py`：灌 2 万张申请、6 万行明细，每个读接口断言查询数 ≤ 10、耗时 < 300 毫秒 |
| 导出 5 秒内 | 一条查询取明细，openpyxl 只写模式 | 同上，灌一个月 540 张 |
| 每秒 10 次 | gunicorn 3 个进程、每个 4 线程；数据库连接复用 60 秒 | 同一个文件里用 10 个线程打 30 秒，断言没有 5xx、95% < 1 秒 |

## 12. 测试怎么搭
- `unit`：金额舍入、天数、月份、名单解析。不连数据库。
- `api`：真 PostgreSQL 18，用 Django 测试客户端走真的网址，断言时再用接口或 SQL 读回来。并发测试用 `transaction=True`、每个线程一个连接，用 `threading.Barrier` 同时放行。
- `e2e`：Node 的 `@playwright/test`，`playwright.config.ts` 的 `webServer` 运行 `scripts/e2e-server.sh`：建库 `<ORDEXA_RUN>_e2e`、迁移、用 `start` 起网站，端口 `E2E_PORT`；`tests/support/e2e-teardown.ts` 删库。造数据调 `manage.py test_data <场景>`，只在测试库里能用。三种窗口：1280×900、1024×768、375×760。
- `a11y`：同上，用 `@axe-core/playwright`，结果附进报告，每页的每个状态 0 条违反。
- 测试库由 pytest-django 建和删；每个测试自己建数据，不靠先后顺序。造数据用 `tests/factory.py`，它调 `services/`；某个动作还没做时先直接写表，做好的那张卡把它换成调 `services/`。
- 时间：`supplies/clock.py: now()` 是唯一取时间的地方，测试里用 `clock.freeze('2026-12-23T10:00:00+08:00')`；e2e 用 `TEST_NOW`。
- 没有外部服务，不用模拟。
