# 有服务、有登录的

有一直开着的服务（网站的后端、给别人调的接口），才读这份。第 6 步写 `api.json` 和 `deploy.json` 之前读，第 7 步写行为时用最后一节。

## 接口

- `x-roles` 写能做这件事的全部角色、各看得到哪几条，照模型的权限表抄：`{"员工":"自己的","主管":"本部门的"}`。写完运行 `show roles`，它一行列一个角色能调哪些、不能调哪些；和权限表、和资料里“谁能看到什么”那几句逐行对：资料说主管都能看月报，主管那行就要有它。一个人有两种身份的，两种都写。不登录也能调的写 `{"公开":"登录之前要用"}`，后半句照实写。页面 `roles` 里的人，他用到的接口都要允许他。
- 测试会拿每个角色和没登录的调一遍（`tryEveryRole`），发的是空内容、不存在的编号，没登录要 401，不该进的要 403。所以**身份和角色先查，参数和记录后查**，写进 `architecture.md` 的“一次请求怎么走”。
- 不登录也能调的，逐个列在 `architecture.md`，一般只有登录和健康检查；其余一律 401，退出也算在内。
- 要有 `getHealth`：`GET /api/health`；有库的查一次库，连不上、没建表都返回 503。

库表和接口写成这样：

```sql
CREATE TABLE stock (
  item_id  bigint PRIMARY KEY REFERENCES item(id),
  on_hand  integer NOT NULL DEFAULT 0 CHECK (on_hand >= 0),
  reserved integer NOT NULL DEFAULT 0 CHECK (reserved >= 0),
  CHECK (reserved <= on_hand)
);
-- append: 发货、盘点、入库各记一笔
CREATE TABLE stock_move ( … );
```

```json
"/api/requests/{id}/approve": {"post": {
  "operationId": "approveRequest", "x-requirements": ["R-004","R-005"],
  "x-tables": {"read": ["request","request_line"], "write": ["request","stock","stock_move"]},
  "x-roles": {"主管": "本部门的，自己提的除外"}, "x-caller": "page",
  "responses": {"200": {…}, "401": {…}, "403": {"description": "NOT_YOUR_DEPARTMENT"},
                "404": {…}, "409": {"description": "OUT_OF_STOCK 或 ALREADY_HANDLED"}}}}
```

## 部署

照 `<skill>/starters/node-next/deploy.json` 改；要补的是 `mark` 和 `read` 两个脚本。`mark` 把对象编号存进 `{dir}`，`read` 从那里取；`read` 只打印各版本都有、不会自己变的几个字段（编号、名称），不整条打印：新版多一列，升级后就读得不一样；还没写过时返回非 0。两个脚本里的 `curl` 都加 `-f`，被拒了就返回非 0。

- 起步模板的镜像和 `deploy/compose.yml` 只给了最少的。产品还要的写进样板块的卡，`files` 带上 `Dockerfile` 和 `deploy/**`：密钥的变量、建第一个账号的脚本、备份恢复用的工具。第一次演练时就要有。
- `up`、`wipe` 只起数据库，`migrate` 建好表、`restore` 恢复完再起应用，所以 `wipe` 以后 `read` 读不出来是对的。没有数据库的项目，应用在 `up` 里起。
- 退回旧版后数据还要读得出来，迁移只加不删：删字段放到下一版。

## 第 7 步的行为

- **每个接口，每个角色**：有登录的，每块业务一条，`tryEveryRole(['approveRequest', …])` 照 `x-roles` 拿每个角色和没登录的各调一次。`covers` 写 `approveRequest:roles`，一个接口都不能漏；只写了“公开”的和 `worker` 的不用。
- **“只看自己的”“只看本部门的”** 上一条试不出来，另写：换成别人的那一条，看、改、导出，有哪样写哪样。有人身兼两职的，给他一个两种身份的账号，另写“批自己的”那一条。
- **资料要求备份的**，写一条，放有真库的那一层，直接跑备份和恢复的脚本：恢复到一个新库，逐行一样。要求“每天”的，照“定时的事”那行另算。部署演练照做，两样不互相顶替。
- **演示账号**：做登录的卡先写每个角色一个；有“只看本部门”“只看自己的”这类规则的角色至少两个人，按部门分的再分两个部门。
