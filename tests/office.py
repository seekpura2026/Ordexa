"""一份写成人话的包：办公用品申领，17 张卡、15 块业务。排班和派工单给人看的样子从它来，也拿它测。"""
from big import page_text
from support import behavior, face, nodded, package_files

COLUMNS = {  # 表：(怎么说, {列: (类型, 样例)})
    "request": ("申请", {"item_name": ("text", "A4 纸"), "quantity": ("integer", 5), "status": ("text", "待发货")}),
    "stock": ("库存", {"item_name": ("text", "A4 纸"), "on_hand": ("integer", 40), "reserved": ("integer", 5)}),
    "stock_move": ("库存流水", {"item_name": ("text", "A4 纸"), "delta": ("integer", -5), "reason": ("text", "发货")}),
    "shipment": ("发货单", {"item_name": ("text", "A4 纸"), "quantity": ("integer", 5), "receiver": ("text", "李雷")}),
    "return_note": ("退回单", {"item_name": ("text", "订书机"), "quantity": ("integer", 1), "reason": ("text", "买多了")}),
    "stocktake": ("盘点单", {"item_name": ("text", "A4 纸"), "counted": ("integer", 38), "note": ("text", "少了两包")}),
    "item": ("物品", {"name": ("text", "A4 纸"), "unit": ("text", "包"), "last_price": ("integer", 2350)}),
    "supplier": ("供应商", {"name": ("text", "晨光文具批发部"), "phone": ("text", "021-5555 0101"), "status": ("text", "合作中")}),
    "purchase": ("采购单", {"item_name": ("text", "A4 纸"), "quantity": ("integer", 100), "status": ("text", "等到货")}),
    "receipt": ("入库单", {"item_name": ("text", "A4 纸"), "quantity": ("integer", 60), "price": ("integer", 2350)}),
    "quota": ("部门额度", {"department": ("text", "市场部"), "monthly": ("integer", 50000), "used": ("integer", 11750)}),
    "staff": ("员工", {"name": ("text", "王敏"), "role": ("text", "主管"), "department": ("text", "市场部")}),
    "notice": ("提醒", {"title": ("text", "你有一张申请等着批"), "status": ("text", "已发出"), "receiver": ("text", "王敏")}),
    "audit_log": ("操作记录", {"actor": ("text", "赵强"), "action": ("text", "发货"), "target": ("text", "申请 1024")}),
}
ROLES = ("员工", "主管", "仓库", "行政")


def job(unit, name, task, title, wants, does, **more):
    """一张卡。wants：资料里的原话；does：[(接口, 说法, 谁能做, 读哪些表, 写哪些表)]，头一个是列表，数字从它的头一张表来。"""
    return {"unit": unit, "name": name, "task": task, "title": title, "wants": wants, "does": does, "depends": [], "files": [], "risk": "none", "guard": [], "read": [], "skip": [], "page": None, "extra": 0, **more}


JOBS = [
    job("U-02", "样板块：申领和审批", "T-02", "员工提一张申请", ["员工能提申请，写清物品和数量", "数量要大于 0，库存不够也能提，但要说清还剩几件"],
        [("listRequests", "看自己的申请", "员工 主管", ["request"], []), ("createRequest", "提一张申请", "员工 主管", ["stock"], ["request", "audit_log"])],
        files=["src/requests/create.ts", "app/requests/new/**", "tests/requests/create/**"], page=("P-01", "/requests", "我的申请", "默认, 还没有申请"), extra=2),
    job("U-02", "样板块：申领和审批", "T-03", "主管批准或驳回", ["主管批准以后，这几件就给他留着，别人领不走", "主管不能批自己的申请"],
        [("listPending", "看等我批的", "主管", ["request"], []), ("approveRequest", "批准", "主管", ["request"], ["request", "stock", "stock_move", "audit_log"])],
        depends=["T-02"], files=["src/requests/approve.ts", "src/stock/adjust.ts", "app/approvals/**", "tests/requests/approve/**"], page=("P-02", "/approvals", "等我批的", "默认, 库存不够"), extra=3,
        risk="money, access", guard=["两位主管同时批最后 5 包：一张成功、一张说库存不够，留着的是 5 包，不是 10 包", "主管批自己提的：403，申请不变", "把网址里的编号换成别的部门的：403，看不到物品和事由"]),
    job("U-03", "发货", "T-04", "仓库照申请发货", ["仓库照批准的申请发货，发出去才减库存", "一张申请可以分几次发，没发完的留在待发货里"],
        [("listToShip", "看待发货的", "仓库", ["request", "shipment"], []), ("shipRequest", "发货", "仓库", ["request"], ["shipment", "stock", "stock_move", "audit_log"])],
        depends=["T-03"], files=["src/shipping/**", "app/shipping/**", "tests/shipping/**"], page=("P-03", "/shipping", "待发货", "默认, 没有要发的"), extra=6,
        risk="money", guard=["同一张连点两次发货：只减一次库存", "填的数比批准的多：不收，库存不变", "两个仓库员同时发同一张：只有一个成功"]),
    job("U-04", "退回", "T-05", "员工把用不上的退回仓库", ["领走 7 天内没用的可以退回，仓库点收以后加回库存", "退的件数不能比领的多"],
        [("listReturns", "看退回单", "员工 仓库", ["return_note", "shipment"], []), ("acceptReturn", "点收退回的", "仓库", ["shipment"], ["return_note", "stock", "stock_move", "audit_log"])],
        depends=["T-04"], files=["src/returns/**", "app/returns/**", "tests/returns/**"], page=("P-04", "/returns", "退回", "默认, 超过 7 天"), extra=3,
        risk="money", guard=["领 5 件，先退 3 件、再退 3 件：第二次不收", "同一张退回单点收两次：库存只加一次", "拿别人领的单子来退：403"]),
    job("U-05", "盘点", "T-06", "仓库盘点，改成真的数", ["仓库每月盘点一次，填点到的数，差几件要写原因", "盘下来比留着的还少，要先处理占着的申请"],
        [("listStocktakes", "看盘点单", "仓库 行政", ["stocktake", "stock"], []), ("saveStocktake", "交盘点单", "仓库", ["stock"], ["stocktake", "stock", "stock_move", "audit_log"])],
        depends=["T-03"], files=["src/stocktake/**", "app/stocktake/**", "tests/stocktake/**"], page=("P-05", "/stocktake", "盘点", "默认, 比留着的还少"), extra=4,
        risk="money", guard=["盘点时别人正在发货：两边都算进去，数对得上", "点到的数填负数、小数：不收", "同一张盘点单交两次：只改一次"]),
    job("U-06", "提醒", "T-07", "该谁办了，发一封邮件提醒", ["有申请等着批，给主管发一封邮件", "同一件事只提醒一次，邮件发不出去不影响申请"],
        [("listNotices", "看发过的提醒", "行政", ["notice", "request"], []), ("resendNotice", "重发一封", "行政", ["notice"], ["notice", "audit_log"])],
        files=["src/notices/**", "app/notices/**", "tests/notices/**"], page=("P-06", "/notices", "提醒", "默认, 没发出去"), extra=2, risk="outside", guard=["邮件服务半天不回话：申请照样提得上去", "同一件事触发两次：只发一封", "物品名里放一段脚本：邮件里只当文字显示"]),
    job("U-07", "物品目录", "T-08", "行政管物品：名字、单位、停用", ["行政能加物品、改单位，停用以后不能再申请", "停用的物品，以前的单子照样看得到"],
        [("listItems", "看物品", "员工 主管 仓库 行政", ["item"], []), ("saveItem", "加一种或改一种", "行政", ["item"], ["item", "audit_log"])],
        files=["src/items/**", "app/items/**", "tests/items/**"], page=("P-07", "/items", "物品目录", "默认, 名字重了"), extra=2),
    job("U-08", "供应商", "T-09", "行政管供应商", ["行政登记供应商的名字和电话，不合作了就停用", "停用的供应商不能再下采购单"],
        [("listSuppliers", "看供应商", "行政 仓库", ["supplier"], []), ("saveSupplier", "加一家或改一家", "行政", ["supplier"], ["supplier", "audit_log"])],
        files=["src/suppliers/**", "app/suppliers/**", "tests/suppliers/**"], page=("P-08", "/suppliers", "供应商", "默认, 名字重了"), extra=1),
    job("U-09", "采购单", "T-10", "行政下采购单", ["库存低了，行政下一张采购单，写清物品、数量和单价", "到货以前可以撤，撤了要写原因"],
        [("listPurchases", "看采购单", "行政 仓库", ["purchase", "stock"], []), ("createPurchase", "下采购单", "行政", ["item"], ["purchase", "audit_log"])],
        files=["src/purchases/**", "app/purchases/**", "tests/purchases/**"], page=("P-09", "/purchases", "采购单", "默认, 单价没填"), extra=3),
    job("U-10", "到货入库", "T-11", "仓库照采购单点收", ["货到了，仓库照采购单点数，点多少收多少", "一张采购单可以分几次到，收够了自动关上"],
        [("listArrivals", "看等到货的", "仓库", ["receipt", "purchase", "supplier"], []), ("receivePurchase", "点收入库", "仓库", ["purchase"], ["receipt", "stock", "stock_move", "item", "audit_log"])],
        depends=["T-03", "T-10"], files=["src/receiving/**", "app/receiving/**", "tests/receiving/receive/**"], page=("P-10", "/receiving", "到货入库", "默认, 比采购单多"), extra=3,
        risk="money, data", guard=["一张 100 包的采购单，两个仓库员同时各收 60 包：只有一个成功，库存加 60，不是 120", "点收的请求超时后重发：只入库一次", "点收的数填 0、负数、1.5：不收，采购单不变"],
        read=["`package/spec.md` 的“到货入库”", "`package/model.md` 的“采购单”，看它有哪几种状态", "`package/design/pages/P-10.md` 全文"], skip=["下采购单、撤采购单（T-10）", "给供应商付钱，这一版没有"]),
    job("U-10", "到货入库", "T-12", "收错了，当天能冲掉", ["收错了，当天可以冲掉重收，要写原因", "已经发出去的，冲不掉"],
        [("listReversals", "看冲掉过的", "仓库 行政", ["receipt"], []), ("reverseReceipt", "冲掉一次点收", "仓库", ["receipt"], ["receipt", "stock", "stock_move", "audit_log"])],
        depends=["T-11"], files=["src/receiving/**", "tests/receiving/reverse/**"], extra=1,
        risk="money, data", guard=["同一次点收冲两遍：库存只减一次", "收了 60 包、发走 50 包以后再冲：不让冲，说清还剩几包", "隔了一天再冲：不让冲"],
        read=["`package/spec.md` 的“到货入库”里讲冲掉的那一段"], skip=["改以前的库存流水：冲掉是另记一条，不删旧的"]),
    job("U-11", "部门额度", "T-13", "每个部门每月能领多少钱的", ["行政给每个部门定每月额度", "这个月批下来的超过额度，主管批的时候要看到超了多少"],
        [("listQuotas", "看额度", "主管 行政", ["quota", "request"], []), ("saveQuota", "定额度", "行政", ["quota"], ["quota", "audit_log"])],
        files=["src/quotas/**", "app/quotas/**", "tests/quotas/**"], page=("P-11", "/quotas", "部门额度", "默认, 超了"), extra=2),
    job("U-12", "月报", "T-14", "每月领了什么、花了多少", ["行政能看每月各部门领了什么、花了多少", "月报里的数和库存流水对得上"],
        [("monthlyReport", "看月报", "行政", ["stock_move", "shipment", "receipt"], []), ("exportReport", "导出月报", "行政", ["stock_move"], ["audit_log"])],
        files=["src/reports/**", "app/reports/**", "tests/reports/**"], page=("P-12", "/reports", "月报", "默认, 这个月还没有"), extra=3, risk="speed", guard=["灌 10 万条库存流水，打开一个月的月报：1 秒以内", "同样的数据，翻到最后一页：1 秒以内", "10 个人同时打开同一个月的：每个人 2 秒以内"]),
    job("U-13", "员工和角色", "T-15", "行政定谁是什么角色", ["行政能定每个人的部门和角色", "离职的人停用以后，马上进不来"],
        [("listStaff", "看员工", "行政", ["staff"], []), ("saveStaff", "改角色、停用", "行政", ["staff"], ["staff", "audit_log"])],
        files=["src/staff/**", "app/staff/**", "tests/staff/**"], page=("P-13", "/staff", "员工和角色", "默认, 最后一个行政"), extra=2,
        risk="access", guard=["停用以后拿旧的登录接着点：进不来", "员工在请求里多带一个“角色是行政”：不认", "把最后一个行政改成员工：不让改"]),
    job("U-14", "操作记录", "T-16", "查得到谁在什么时候做了什么", ["行政能查谁在什么时候做了什么", "记录只能看，不能改、不能删"],
        [("listAudit", "查记录", "行政", ["audit_log"], []), ("exportAudit", "导出记录", "行政", ["audit_log"], ["audit_log"])],
        files=["src/audit/**", "app/audit/**", "tests/audit/**"], page=("P-14", "/audit", "操作记录", "默认, 没有查到"), extra=1),
    job("U-15", "期初库存导入", "T-17", "上线那天，把旧表格里的库存搬进来", ["上线那天把旧表格里的库存一次搬进来", "有一行不对，整份都不收，说清是哪几行"],
        [("listImports", "看搬过的", "行政", ["stock_move"], []), ("importStock", "搬一份表格", "行政", ["item"], ["stock", "stock_move", "audit_log"])],
        depends=["T-03", "T-08"], files=["src/import/**", "app/import/**", "tests/import/**"], page=("P-15", "/import", "期初库存", "默认, 有几行不对"), extra=2,
        risk="data, outside", guard=["100 行里第 57 行的数量是“若干”：一行都不进", "同一份表格搬两遍：第二遍不收", "格子里以等号开头：当文字存，不当公式算"]),
]
ADJUST = "`adjustStock(tx, itemId, delta, reason)`：改库存只走它，它同时记一条库存流水；减到比留着的还少就抛 `BELOW_RESERVED`，什么都不变"
HANDOFFS = [("code", "T-03", t, ADJUST) for t in ("T-04", "T-05", "T-06", "T-11", "T-17")] + [
    ("code", "T-04", "T-05", "`shippedLines(tx, requestId)`：这张申请发过哪几样、各几件、哪天发的"),
    ("code", "T-10", "T-11", "`openPurchase(tx, purchaseId)`：锁住这张采购单，返回订了几件、收过几件；`closePurchase(tx, purchaseId)`：收够了关上它"),
    ("code", "T-08", "T-17", "`findItem(tx, name)`：照名字找物品，停用的也找得到；没有就是空的"),
    ("data", "T-09", "T-11", "`supplier` 里合作中的供应商：入库页上显示它的名字和电话，只读"),
    ("data", "T-04", "T-14", "`stock_move` 里原因是“发货”的行：发一次，每样一行，件数是负数"),
    ("data", "T-11", "T-14", "`receipt` 里每次点收的件数和单价，单价的单位是分")]
STARTS = [("S-1", "领到东西", "员工提申请，主管批，仓库发货；用不上的退得回来，库存一件不差", ("U-02", "U-03", "U-04", "U-05", "U-06")),
          ("S-2", "补得上货", "东西快没了，行政下采购单，货到了仓库点收，库存马上能用", ("U-07", "U-08", "U-09", "U-10", "U-11")),
          ("S-3", "管得住、能上线", "每月花了多少看得清，谁做了什么查得到，旧库存搬进来，正式用起来", ("U-12", "U-13", "U-14", "U-15"))]


def office():
    """返回 (原始资料, 包)。"""
    files, prd = package_files(), ["# 办公用品申领", ""]
    behaviors, rows, paths, schemas = [behavior("B-001", title="空系统打得开")], [], {}, {"Error": {"type": "object", "properties": {"code": {"type": "string"}, "message": {"type": "string"}}}}
    for table, (_, columns) in COLUMNS.items():
        kinds = {"text": "string", "integer": "integer"}
        schemas[table.title().replace("_", "")] = {"type": "object", "properties": {"id": {"type": "string"}, **{c: {"type": kinds[k]} for c, (k, _) in columns.items()}}}
        files[f"examples/{table}.json"] = [{"id": 1, **{c: v for c, (_, v) in columns.items()}}]
    files["design/data.sql"] = "\n".join(("-- append: 每个会改东西的操作\n" if t == "audit_log" else "") + f"create table {t} ( -- {said}\n  id bigint primary key,\n" + ",\n".join(f"  {c} {k} not null" for c, (k, _) in cs.items()) + "\n);\n"
                                         for t, (said, cs) in COLUMNS.items())
    for one in JOBS:
        prd += ["", f"## {one['title']}", ""]
        needs, mine = [], []
        for want in one["wants"]:
            prd.append(f"- {want}。")
            needs.append(f"R-{len(rows) + 1:03}")
            rows.append({"id": needs[-1], "text": want, "source": [f"PRD.md:{len(prd)}"], "origin": "written", "scope": "in"})

        def act(title, **extra):
            mine.append(f"B-{one['task'][2:]}{len(mine) + 1:02}")
            behaviors.append(behavior(mine[-1], title=title, **{"requirements": needs, "layer": "unit", **extra}))
        for number, (op, said, roles, reads, writes) in enumerate(one["does"]):
            body = {"$ref": "#/components/schemas/" + (writes or reads)[0].title().replace("_", "")}
            good, bad = ("201", "409") if number else ("200", "403")
            answer = body if number else {"type": "object", "properties": {"items": {"type": "array", "items": body}}}
            paths["/api/" + op] = {"post" if number else "get": {
                "operationId": op, "x-requirements": needs, "x-caller": "page" if one["page"] else "worker", "x-tables": {"read": reads, "write": writes}, "x-roles": dict.fromkeys(roles.split(), "全部"),
                "responses": {good: {"description": "成", "content": {"application/json": {"schema": answer}}}, bad: {"description": "不行", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}}}}}
            act(f"{said}：做成了，再查一遍是对的", covers=[f"{op}:{good}"])
            act(f"{said}：不该做的被拒，什么都不变", covers=[f"{op}:{bad}"])
        act("每个角色能不能进，和接口表一样", covers=[f"{d[0]}:roles" for d in one["does"]])
        for number in range(one["extra"]):
            act(f"“{one['title']}”的第 {number + 1} 种难办的情形")
        if one["page"]:
            page, route, title, states = one["page"]
            (first, *_), (second, *_) = one["does"]
            source = one["does"][0][3][0]
            fields = "".join(f"| {c} | `{first}.items[].{c}` | |\n" for c in COLUMNS[source][1])
            files[f"design/pages/{page}.md"] = page_text(page, route, title, ", ".join(needs), f"{first}, {second}", states, fields, f"| {one['does'][1][1]} | {one['does'][1][2].split()[0]} | `{second}` |\n", "没有要填的。\n").replace("roles: 员工, 主管", "roles: " + ", ".join(dict.fromkeys(" ".join(d[2] for d in one["does"]).split())))
            for state in states.split(", "):
                act(f"{title}：{state}，看得懂、用得了", layer="e2e", page=page, states=[state])
        tables = dict.fromkeys(t for d in one["does"] for t in d[3] + d[4])
        text = [f"---\nid: {one['task']}", f"title: {one['title']}", "depends: " + ", ".join(["T-01", *one["depends"]]), "requirements: " + ", ".join(dict.fromkeys(needs)), "pages: " + (one["page"] or ("",))[0],
                "operations: " + ", ".join(d[0] for d in one["does"]), "tables: " + ", ".join(tables), "behaviors: " + ", ".join(mine), "files: " + ", ".join(one["files"]), f"risk: {one['risk']}\n---\n", "## 结果", "。".join(one["wants"]) + "。"]
        for title, points in (("要读的", one["read"]), ("要防什么", one["guard"]), ("不做的", one["skip"])):
            text += ["", f"## {title}", *(f"- {p}" for p in points)] if points else []
        files[f"tasks/{one['task']}.md"] = "\n".join(text) + "\n"
        one["ids"] = mine
    behaviors.append(behavior("B-002", title="从提申请到领到手", layer="e2e", journey="J-01"))
    files["tasks/T-02.md"] = files["tasks/T-02.md"].replace("behaviors: ", "behaviors: B-002, ")
    files["tasks/T-01.md"] = files["tasks/T-01.md"].replace("title: 卡 T-01", "title: 空系统能装、能测、能打开")
    by, names = {one["task"]: one for one in JOBS}, {one["unit"]: one["name"] for one in JOBS}
    files["plan.json"] = {
        "starts": [{**files["plan.json"]["starts"][0], "goal": "空系统能装、能测、能打开"}]
        + [{"id": s, "title": title, "goal": goal, "units": [{"id": u, "title": names[u], "journeys": ["J-01"] if u == "U-02" else [], "tasks": [j["task"] for j in JOBS if j["unit"] == u]} for u in us]} for s, title, goal, us in STARTS],
        "handoffs": [{"id": f"H-{n:02}", "kind": kind, "from": a, "to": b, "what": what, "behaviors": [by[b]["ids"][2 if kind == "code" else 0]]} for n, (kind, a, b, what) in enumerate(HANDOFFS, 1)],
        "needs": [{"id": "N-01", "what": "现在用的供应商名单", "who": "行政", "before": "T-11", "until": "用 `package/examples/supplier.json` 里的顶着"}]}
    files["spec.md"] = "# 规格\n\n## 到货入库\n点多少收多少，收够了自动关上。\n\n收错了，当天能冲掉，另记一条。\n"
    files["model.md"] = "# 模型\n\n### J-01 从提申请到领到手\n\n## 采购单\n等到货 → 到了一部分 → 收够了；到货以前可以撤。\n"
    files["DECISIONS.md"] = "# 给负责人\n## 要您给的\n- 现在用的供应商名单\n"
    files["commands.json"]["test"]["e2e"] = {"run": "x", "kind": "playwright", "files": ["tests/**/*.spec.ts"]}
    files["surfaces.json"] = [face()]
    nodded(files)
    files["commands.json"]["test"]["unit"]["exam"] = "tests/four.exam"
    files["commands.json"].update(open="x", code=["src/**", "app/**"])
    files.update({"requirements.json": rows, "acceptance.json": behaviors, "design/system.md": "白底\n\n## 2. 招牌\n样品：货架", "design/tokens.css": ":root{}", "design/api.json": {"openapi": "3.1.0", "paths": paths, "components": {"schemas": schemas}},
                  "design/rules.json": {"words": [], "formats": {"date": ["YYYY-MM-DD"], "money": ["¥0.00"]}, "rules": [], "except": []}, "demo/index.html": "<h1>x</h1>"})
    return {"PRD.md": "\n".join(prd) + "\n"}, files
