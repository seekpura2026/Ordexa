"""生成一份大 PRD 和照它写的包：办公用品申领那家公司，分申领、库存、采购三块。可以调大小，量速度也用它。"""
from support import behavior, card, package_files

BLOCKS = [("申领", ["申请单", "退回单", "常用清单", "借用单"]), ("库存", ["入库单", "盘点单", "报损单", "调拨单"]), ("采购", ["采购单", "供应商", "报价单", "验收单"])]


def names(at):
    """第 at 样东西：(哪一块, 中文名, 英文名)。"""
    block = at % len(BLOCKS)
    title, things = BLOCKS[block]
    turn = at // len(BLOCKS)
    return title, things[turn % len(things)] + (f"（{turn // len(things) + 1}）" if turn >= len(things) else ""), f"Form{at + 1:03}"


def big(things=12, more=0, padding=0):
    """返回 (原始资料, 包)。一样东西：六条需求、一张表、四个接口、两页、十二条行为和一张卡。more：每样另加几条行为；padding：每段多写几个字。"""
    lines, rows, back = ["# 办公用品管理", "", "这份文档写给开发和验收的人。", "", "- [1 总则](#总则)", "", "## 总则", "", "| 名词 | 意思 |", "|---|---|", "| 单子 | 一次办理留下的记录 |", ""], [], []
    back = [{"at": "PRD.md:3", "why": "说明文档给谁看"}, {"at": "PRD.md:11", "why": "名词解释"}]
    paths, sql, behaviors, files, units = {}, [], [behavior("B-001", requirements=["R-001"])], package_files(), []
    filler = "这里说明来由，方便以后的人看懂。" * (padding // 16)

    def need(line, text):
        ident = f"R-{len(rows) + 1:03}"
        lines.append(line + filler)
        rows.append({"id": ident, "text": text, "source": [f"PRD.md:{len(lines)}"], "origin": "written", "scope": "in"})
        return ident

    for at in range(things):
        block, name, code = names(at)
        most, days = 20 + at, 2 + at % 9
        lines += [f"## {at + 2}. {block}：{name}", ""]
        needs = [need(f"员工可以新建{name}，单次最多 {most} 件。", f"新建{name}，单次最多 {most} 件"), ""]
        lines += ["", "处理时要做到：", ""]
        needs = needs[:1] + [need(f"- 超过 {most} 件不收，说清上限。", f"{name}超过 {most} 件时拒绝并说清上限"), need(f"  - {days} 天没人处理就提醒主管<br>只提醒一次", f"{name} {days} 天没处理提醒主管，只提醒一次")]
        lines += ["", "| 序号 | 谁 | 能做什么 |", "|---|---|---|"]
        needs += [need(f"| 1 | 主管 | 通过{name} |", f"主管可以通过{name}"), need(f"| 2 | 员工 | 看自己的{name} |", f"员工能看自己的{name}")]
        lines += [""]
        needs += [need(f"{name}保留 {days} 年。", f"{name}保留 {days} 年")]
        lines += [""]
        table = f"form_{at + 1:03}"
        sql.append(f"create table {table} (\n  id bigint primary key,\n  owner_id bigint not null, -- 谁提的, 不能改\n  quantity integer not null check (quantity between 1 and {most}),\n  status text not null check (status in ('waiting', 'passed')),\n  note text\n);\n")
        files[f"examples/{table}.json"] = [{"id": 1, "owner_id": 7, "quantity": 3, "status": "waiting"}, {"id": 2, "owner_id": 8, "quantity": most, "status": "passed", "note": "急"}]
        one = {"$ref": "#/components/schemas/" + code}
        files["design/api.json"].setdefault("components", {"schemas": {"Error": {"type": "object", "properties": {"code": {"type": "string"}, "message": {"type": "string"}}}}})["schemas"][code] = {
            "type": "object", "properties": {"id": {"type": "string"}, "quantity": {"type": "integer"}, "status": {"type": "string"}, "note": {"type": ["string", "null"]},
                                             "owner": {"type": "object", "properties": {"name": {"type": "string"}}}}}

        def op(verb, code_, good, write, refused, roles, needs_, **extra):
            return {"operationId": verb + code, "x-requirements": needs_, "x-caller": "page", "x-tables": {"read": [table], "write": [table] if write else []}, "x-roles": dict(roles), **extra,
                    "responses": {code_: {"description": "成", "content": {"application/json": {"schema": good}}}, refused: {"description": "不行", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}}}}
        both, body = {"员工": "自己的", "主管": "本部门的"}, {"content": {"application/json": {"schema": {"type": "object", "properties": {"quantity": {"type": "integer"}, "note": {"type": "string"}}}}}}
        paths[f"/api/{table}"] = {"get": op("list", "200", {"type": "object", "properties": {"items": {"type": "array", "items": one}, "total": {"type": "integer"}}}, False, "401", both, needs[4:]),
                                  "post": op("create", "201", one, True, "409", both, needs[:2], requestBody=body)}
        paths[f"/api/{table}/{{id}}"] = {"get": op("get", "200", one, False, "404", both, needs[4:5]), "post": op("pass", "200", one, True, "403", {"主管": "本部门的"}, needs[2:4])}
        mine, pages = [], [f"P-{2 * at + 1:02}", f"P-{2 * at + 2:02}"]

        def act(title, **extra):
            mine.append(f"B-{at + 1:03}{len(mine) + 1:02}")
            behaviors.append(behavior(mine[-1], title=title, **extra))
        for number, cover in enumerate((f"list{code}:200", f"list{code}:401", f"get{code}:200", f"get{code}:404", f"create{code}:201", f"create{code}:409", f"pass{code}:200", f"pass{code}:403")):
            act(f"{name} {cover}", covers=[cover], requirements=[needs[number % 6]])
        for page, states in zip(pages, (["默认", "没有单子"], ["默认", "件数超了"])):
            for state in states:
                act(f"{name}：{state}", layer="e2e", page=page, states=[state], requirements=[needs[0]])
        for extra in range(more):
            act(f"{name}的第 {extra} 种情形", requirements=[needs[extra % 6]])
        files[f"design/pages/{pages[0]}.md"] = page_text(pages[0], f"/{table}", f"{name}列表", needs[4], f"list{code}, create{code}", "默认, 没有单子",
                                                        f"| 件数 | `list{code}.items[].quantity` | |\n| 谁提的 | `items[].owner.name`、`items[].status` | |\n",
                                                        f"| 新建 | 所有人 | 填好提交 `create{code}` |\n", f"- 件数：`create{code}.quantity`\n- 备注：`create{code}.note`\n")
        files[f"design/pages/{pages[1]}.md"] = page_text(pages[1], f"/{table}/:id", name, needs[3], f"get{code}, pass{code}", "默认, 件数超了",
                                                        f"| 件数 | `get{code}.quantity` | |\n| 备注 | `get{code}.note` | 空时写“没有填” |\n", f"| 通过 | 主管 | `pass{code}` |\n", "没有要填的。\n")
        ident = f"T-{at + 2:02}"
        files[f"tasks/{ident}.md"] = card(ident, ", ".join(mine), "T-01", ", ".join(needs), ", ".join(v + code for v in ("list", "create", "get", "pass")), table, ", ".join(pages))
        units.append({"id": f"U-{at + 2:02}", "title": name, "journeys": [], "tasks": [ident]})
    behaviors.append(behavior("B-002", layer="e2e", journey="J-01"))
    files["tasks/T-01.md"] = card("T-01", "B-001, B-002")
    files["plan.json"]["starts"] = [files["plan.json"]["starts"][0], {"id": "S-1", "title": "全部单子", "goal": "g", "units": units}]
    files["commands.json"]["test"]["e2e"] = {"run": "x", "kind": "playwright", "files": ["tests/e2e/*.spec.ts"]}
    files["commands.json"]["open"] = "x"
    files.update({"requirements.json": rows, "acceptance.json": behaviors, "explore/background.json": back, "design/data.sql": "\n".join(sql),
                  "design/system.md": "白底", "design/tokens.css": ":root{}", "design/rules.json": {"words": [], "formats": {"date": ["YYYY-MM-DD"], "money": []}, "rules": [], "except": []}, "demo/index.html": "<h1>x</h1>"})
    files["design/api.json"]["paths"] = paths
    return {"PRD.md": "\n".join(lines) + "\n"}, files


def page_text(ident, route, title, needs, operations, states, fields, actions, form):
    return (f"---\nid: {ident}\nroute: {route}\ntitle: {title}\nroles: 员工, 主管\nrequirements: {needs}\noperations: {operations}\nstates: {states}\n---\n\n"
            f"## 字段\n| 显示 | 来自 | 格式和空值 |\n|---|---|---|\n{fields}\n## 动作\n| 按钮 | 谁看得见 | 点了之后 |\n|---|---|---|\n{actions}\n## 表单\n{form}")
