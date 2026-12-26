# 怎么跑测试

| 命令 | 测什么 | 要什么 | 用时 |
|---|---|---|---|
| `python3 tests/run.py unit` | 查漏、每一种拦人、施工的顺序、并发、超时、密钥 | Python 3.9、git | 约 200 到 320 秒；和走一遍同时跑时约 11 分 |
| `python3 tests/run.py tools` | 真的 Vitest、Playwright、axe，每种容易读错的情况 | 加上 node、pnpm、Chromium、Docker | 约 6 分（和走一遍同时跑时量的） |
| `python3 tests/run.py` | 上面两样 | 同上 | 两样的用时加起来 |
| `python3 tests/walk/walk.py --work <还不存在的目录>` | 从 `init` 走到“全部完成” | 加上 Docker | 约 6 分 |
| 同上，加 `--starter node-fastify-next` | 用另一套起步模板再走一遍 | 同上 | 约 6 分 |
| `python3 tests/walk/two.py --work <还不存在的目录>` | 两路同时写：样板块之后两块一起做，接头测试先等着，合进来，到“全部完成” | 同上 | 约 6 分 |
| `python3 tests/walk/samples.py --work <还不存在的目录> [--only cli\|weapp\|works]` | 三个不是“一个网站加一个库”的小样品，各从 `init` 走到“全部完成” | 命令行、小程序只要 Python 和 git；作品展示加上 node、pnpm、Chromium | 命令行约 30 秒，小程序约 20 秒，作品展示约 90 秒 |
| `sh tests/walk/linux/run.sh [起步模板]` | 在 Linux 容器里走到 `verify` | Docker | 约 2 分，另加第一次建镜像 |

单元测试在 Linux 容器里也能跑（约 40 秒）：`docker run --rm --init -v "$PWD:/repo:ro" ordexa-dev-linux python3 tests/run.py unit`，镜像由 `linux/run.sh` 建。

时间是在 10 核、16 GB 的 Mac 上量的。最多四份同时跑。单独跑一类：`python3 tests/unit/test_refusals.py Review`。

第一次要装浏览器：在 `starters/node-next/` 的一份拷贝里 `pnpm install`，再 `pnpm exec playwright install chromium-headless-shell`。

## 环境变量

- `ORDEXA_PORTS=4200-4229`：测试用的端口范围；`DEV_DB_PORTS=4230-4239`：开发数据库的端口范围。都不设就由系统挑。
- `ORDEXA_SIZES=390,768,1280`：页面助手看哪几种尺寸，工具按 `surfaces.json` 给。直接跑测试时不设：助手自己去读 `package/surfaces.json` 里这一层的面；没有这个文件，用 `playwright.config.ts` 的 `metadata.sizes`；再没有，就是 390、768、1280。一种可以是 `900`、`900x640`、`900x640@2`（放大到 200%）。
- `TMPDIR`：干净克隆和临时文件放哪。`PLAYWRIGHT_BROWSERS_PATH`：浏览器装在哪。
- 走一遍的目录放在别的 git 仓库里面时，设 `GIT_CEILING_DIRECTORIES`。

## 走一遍（walk）

产品是“办公用品申领”，包写在 `walk/toy/package/`，每一步的代码和测试写在 `walk/toy/product/`（Fastify 不同的部分在 `product-node-fastify-next/`）。
脚本每一步先运行 `next`，核对它指到了该去的地方，再照它打印的命令运行；评审结果由脚本预先写好。
三个 START：S-0 搭环境，S-1 申领，S-2 记下申领人。申领页是核心页面，所以样板块的评审多一路 `look`。卡写了 `money, access`，所以又多一路 `security`。样板块一收口就送评审，接着不等结果先做第一次部署演练，再做 S-2 的卡；评审中途交回一条 must，手上的卡做完就回去改，第 2 轮只派那一路。终审四路一起，也放一条 must 走第 2 轮。后两次演练的上一版都是样板块（送评审时的，或它那个 START 收口时的），已经能写数据，升级和回滚前后真的比了数据。
S-2 的卡里还有一条上一张卡就做成了的行为：`red` 拦下来，用 `proof` 证明，真的把业务代码换回旧的、打上补丁各跑一次 Vitest。
最后打印 red、green、refactor、done 各平均几秒。

`two.py` 用同一个包，自己另摆一份再加一页“领用人”（代码和测试在 `walk/two/`），`plan.json` 写 `lines: 2`。两路各开一个线程照 `next` 走，做到页面那一组互相等一下再开浏览器，然后从 `record.json` 核对：两路的浏览器真的同时开着过，那时端口不同，库的名字没有撞，测试进程数平分了；要数据的那一路先合，它的接头测试等到另一路合进来才跑过。只走 Node + Next.js 那套起步模板。

`samples.py` 的三个样品在 `walk/samples/`：`cli` 是一个命令行，只用 Python 标准库，自己写了考工具的四个小测试，库存存在用户目录里，新旧两版的冒烟不一样；`weapp` 是一个后台加一个小程序，两个面、两组宽度、两个目录，浏览器用 `fake_playwright.py` 冒充；`works` 是一个作品展示，没有库、没有接口、不用登录，有一个真的返回 404 的页，内容滚到才浮现，用真的浏览器。哪个超过五分钟就算没过。`weapp` 这份要记住：axe 的结果、页面规则、截图、考工具的四个小测试都是替身编的，小程序在真浏览器里跑看 `tools/test_weapp.py`。每个样品都核对查到第 8 步列出来的“没做的检查”。`toy`、`weapp`、`works` 的 `design/look/` 和“招牌”、脚本写下的 `construction/style/review.md` 都是样品：图是空白的，只为走通工具。

容器名都以 `ordexa-dev-` 开头，走完或出错都会清掉。`--work` 目录留着给人看，自己删。

## 各种拒绝在哪

| 设计第 8 节的行 | 测试 |
|---|---|
| 缺文件、断链、没归属、没覆盖、出处不对、有密钥 | `unit/test_checks.py` |
| 给人看的面要有样板页的定稿图、能打开的网页和“招牌”；没参与的人用过一遍才成得了包；样板页要负责人一句话，没有就成不了包；`next` 第 5 步点哪份说明；上线之前才要的东西 | `unit/test_surfaces.py` 的 `Looks`，`unit/test_checks.py` |
| `DECISIONS.md` 把我们定的说成负责人说的；“您说一声就改”这类不误拦 | `unit/test_surfaces.py` 的 `Says`，名字里有 `owner` |
| skill 装成只读：`init`、`pack` 照样行，压缩包和可写时一字不差，解开能写、脚本能执行 | `unit/test_checks.py`，名字里有 `read_only` |
| 新电脑没设 git 身份，`init` 以后照样能提交 | `unit/test_checks.py` |
| 两个目录各跑各的宽度，真的 Playwright，从 `exam` 到 `verify` | `tools/test_real_tools.py` 的 `TwoPlaces` |
| 没去处，有文件没人读过（只有原型、只有表格也一样）；对着原文和字段查的五样（设计 3.7） | `unit/test_trace.py`，每条规则都有过的和不过的 |
| 大样品从第 1 步到成包，再逐样弄坏；三十万字、三百个接口查一遍的用时 | `unit/test_big.py`，样品由 `big.py` 生成 |
| 大包：同名目录、模块表、`next` 说轮到谁、整包评审三份、成包时合成一份（设计 3.6）；同样大小的包按模块分开再量一次 | `unit/test_modules.py`，样品由 `big.py` 的 `by_module` 拆出来 |
| 卡、页面、规格、模型里写着 `package/…` 的文件，成包以后要真有 | `unit/test_modules.py` 的 `Named`；`Whole` 核对算出来的名单和真的 zip 一样 |
| 说明和话术：点名的文件、小节、命令都真有，JSON 例子读得进，一份不超过 7500 字，第 1 步的“面”只写该写的几项 | `unit/test_words.py` |
| 排班：两个通配撞不撞、谁等谁、开几路、现在能开哪几块、派工单写得全不全；第 7 步跟它有关的拦和提醒（设计 5.1）；大包算一次的用时 | `unit/test_lines.py`，样品由 `big.py` 的 `scheduled` 加上各种关系；写成人话的那份在 `office.py` |
| 包被改了、没先失败、测试变了、没通过、没提交、复验不一致、演练失败 | `unit/test_refusals.py` |
| `proof` 跑到一半真的 `kill -9`，下一条命令把业务代码放回原样 | `unit/test_refusals.py` 的 `Red`，名字里有 `killed`、`after_the_kill` |
| 几路同时写：真的 worktree、真的同时跑，合日志、冲突、解冲突改松了当场拦、合到一半 `kill -9`、合之前对事实；接头测试两种先后、接得上和接不上；借来的红灯；进度页的总数；手工解冲突时改的、丢的，评审请求里看得到 | `unit/test_parallel.py` |
| 几条骗得过去的路，和 `next` 原地打转的地方：等着的接头当红灯、两边都重开、手工合了没登记、旧测试少一行、重开的块再收口、开路时手上有卡做到一半 | `unit/test_loopholes.py`，一条路一个测试 |
| 评审没过，和评审、终审、收口的顺序 | `unit/test_order.py`；评审结果的格式在 `unit/test_refusals.py` 的 `Review` |
| 有哪几个面、尺寸只写一处、几个目录各跑各的、没跑的一路带到最后一句话；哪几步能写不需要；没有页面也派产品审；JUnit 层考工具；没有接口、没有表、没有要定的；部署演练的次序，写不进、清不掉、停不掉、旧版还不会写各怎么说；退回旧版跑旧版的冒烟；量快慢的层单独跑；旧包照旧（设计 3.9） | `unit/test_surfaces.py`；合并时不跑量快慢的层在 `unit/test_parallel.py` 的 `SlowLayer` |
| 报告怎么读：JUnit 哪些算断言失败、哪些算出错、认不准的也收，读不进来的真原因，`#` 后面的网址，本来就该 404 的页，替手机答的，量到的数 | `unit/test_reading.py` |
| `exam` 考 axe 助手和 `checkState`，十四种坏助手 | `tools/test_real_tools.py` 的 `AxeHelper` |
| 考过以后把助手改松：跑测试的命令都拦，`next` 指到 `exam`，再考就行 | `tools/test_real_tools.py` 的 `AxeFlow`：`test_rules` 改 `page.ts`，`test_loose_axe` 改 `axe.ts` |
| 哪块业务派哪几路评审、收口就评还是阶段末评；一定要试的少一条、没试成却写 `pass`；评过的块又改了；最后一个 START 归终审；终审 security 的单子只列没攻过的、攻过又改了的、几块都写的表 | `unit/test_reviewers.py` |
| `risk`、“要防什么”、`core` 写得不对 | `unit/test_checks.py` |
| 页面打分：少一页、少一项、写了 6 分、两份取低的、核心页面不够分、普通页面三轮以后记账 | `unit/test_score.py` |
| 页面没过：少状态、少宽度、别的页、有要改的却过了；截图挪到 `construction/shots/` | `tools/test_real_tools.py` 的 `AxeFlow.test_rules` |
| 页面规则自己准不准，滚在里面那个框外面的错字也拦；`checkState`：滚到才浮现的、每换一种宽度都从头滚、没查到的说一句、弹层合上了又打开、误拦过的正当页面（`cases/pages/good/`）一条不拦、只看不动手、查不完时说是自己没查完、正当的 404 和写明的 500、`#` 后面换页、几种尺寸从哪来；四套起步模板用的是同一份助手 | `tools/test_page_rules.py` |
| 起步模板：两个分支各加一块，合起来不冲突、构建和测试都过；重名说清是哪两个文件；后台任务不占光网站的连接、几个实例只有一个在做；`tryEveryRole`、比迁移、量快慢，好的过、坏的因为断言失败 | `tools/test_blocks.py`，两块业务在 `tools/cases/blocks/` |
| 两套网页模板的 `deploy.json`：健康检查没建表就回 503，部署演练照样从 `up` 走到 `restore`，再升级、退回；登录要短信验证码的，演练自己带上假服务，正式那份 compose 起来的没有它 | `tools/test_deploy.py`，小项目在 `tools/cases/deploy/`，要 Docker |
| 两套网页模板：`scripts/fakes/` 里的假服务跟着网站和接口测试起停，几路各看各的，`open` 打印在哪看，演示数据读得到验证码；`pnpm types` 生成的类型过得了模板的检查，用错字段就不过 | `tools/test_fakes.py`，小例子在 `tools/cases/fakes/`，要 Docker 和网络 |
| 两套网页模板装组件库：照 `starters/README.md`“装组件库”的代码块装 Ant Design 和 shadcn/ui，正式构建，没有 CSP 报错、不闪、三种宽度过 axe 和页面规则、英文浏览器里日期还是中文、改一个变量颜色一起变；样式的随机数去掉、脚本放开都红；骨架放上标题就过 | `tools/test_uilibs.py`，要网络（`shadcn add` 现拿组件），一个个跑共约 2 分 |
| 看样板页的 `tool/look.cjs`：好页面五样都不报、不到一分钟、不写页面的文件夹；死按钮、压在底栏下的弹层、图上的浅字、只在手机上撑破的一行、缺文件，各改坏一处就正好报那一处；用错了返回 2 | `tools/test_look.py`，小页面在 `tools/cases/look/`。设了 `NODE_PATH` 就用那里的 playwright，没设就在临时目录里装一份 |
| 小程序起步模板：从空目录装、官方编译、页面三种宽度；坏样都红；有设计的首屏；测试替手机答；只有小程序时的部署演练；接两套真后端；走一张卡 | `tools/test_weapp.py`，`Backend` 那一类还要 Docker。都没有在微信里看过 |
| 桌面起步模板：从空目录装，源码和打好的包各跑一遍，弄坏的每样都红；`exam` 真的在 Electron 里考 | `tools/test_electron.py`，要 macOS，会真的开程序，窗口不露面，约 6 分 |
| 每个接口有没有拿每个角色试过（`covers` 写 `…:roles`） | 有没有写：`unit/test_big.py` 的 `Spoiled`；测试里是不是真的试了：`unit/test_refusals.py` 的 `Gate`，名字里有 `role`、`helper` |
| 每张卡 `done` 先跑一次 `commands.json` 的 `check` | `unit/test_refusals.py` 的 `Gate.test_type_errors_stop_at_the_first_card` |
| 没人看的安全和快慢、没告诉负责人的 `added`、`show roles` | `unit/test_surfaces.py` 的 `Says` |
| 页面“状态”一节里写全了的 `操作名.路径`；报错的 `details` 没写字段 | `unit/test_big.py` 的 `Spoiled` |
| 无障碍；`done` 引用 `refactor` 的浏览器结果 | `tools/test_real_tools.py` 的 `AxeFlow` |

`unit/test_checks.py` 的 `Shapes` 把包里每个 JSON 的每个位置换成 8 种别的类型，工具都要说“不行”，不许抛错。

`tools/cases/` 是故意写坏的测试文件，不要单独去跑。
说明和话术（`guides/`、`roles/`）还没有时，测试放占位文件代替，见 `support.py` 的 `make_skill`。
