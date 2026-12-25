"""生成一份大 PRD 和照它写的包：办公用品申领那家公司，分申领、库存、采购三块。可以调大小，量速度也用它。"""
import copy
import json
import re

from support import behavior, card, face, nodded, package_files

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
            act(f"{name} {cover}", covers=[cover] + ([f"{v}{code}:roles" for v in ("list", "get", "create", "pass")] if number == 7 else []), requirements=[needs[number % 6]])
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
        files[f"tasks/{ident}.md"] = card(ident, ", ".join(mine), "T-01", ", ".join(needs), ", ".join(v + code for v in ("list", "create", "get", "pass")), table, ", ".join(pages), files=f"src/{table}/**, tests/{table}/**")
        units.append({"id": f"U-{at + 2:02}", "title": name, "journeys": [], "tasks": [ident]})
    behaviors.append(behavior("B-002", layer="e2e", journey="J-01"))
    files["tasks/T-01.md"] = card("T-01", "B-001, B-002")
    files["plan.json"]["starts"] = [files["plan.json"]["starts"][0], {"id": "S-1", "title": "全部单子", "goal": "g", "units": units}]
    files["commands.json"]["test"]["e2e"] = {"run": "x", "kind": "playwright", "files": ["tests/e2e/*.spec.ts"]}
    files["commands.json"]["open"] = "x"
    files["surfaces.json"] = [face()]
    nodded(files)
    files["commands.json"]["test"]["unit"]["exam"] = "tests/four.exam"
    files.update({"requirements.json": rows, "acceptance.json": behaviors, "explore/background.json": back, "design/data.sql": "\n".join(sql),
                  "design/system.md": "白底\n\n## 2. 招牌\n样品：货架", "design/tokens.css": ":root{}", "design/rules.json": {"words": [], "formats": {"date": ["YYYY-MM-DD"], "money": []}, "rules": [], "except": []}, "demo/index.html": "<h1>x</h1>"})
    files["design/api.json"]["paths"] = paths
    files["DECISIONS.md"] = "没有要定的\n\n## 做法说明\n样品：不做性能评审，也不做安全评审。\n"
    return {"PRD.md": "\n".join(lines) + "\n"}, files


def page_text(ident, route, title, needs, operations, states, fields, actions, form):
    return (f"---\nid: {ident}\nroute: {route}\ntitle: {title}\nroles: 员工, 主管\nrequirements: {needs}\noperations: {operations}\nstates: {states}\n---\n\n"
            f"## 字段\n| 显示 | 来自 | 格式和空值 |\n|---|---|---|\n{fields}\n## 动作\n| 按钮 | 谁看得见 | 点了之后 |\n|---|---|---|\n{actions}\n## 表单\n{form}")


# ---- 同一份包，改成按模块写 ----

MODULES = ("01", "02", "03")  # 申领、库存、采购


def renumber(text):
    """R 按章，别的按模块。第 n 样东西归模块 n % 3。"""
    def new(found):
        kind, digits = found.group(1), found.group(2)
        value = int(digits)
        if kind == "R":
            return f"R-{(value - 1) // 6 + 1:02}{(value - 1) % 6 + 1:03}"
        if kind == "J" or (kind in "TU" and value == 1) or (kind == "B" and len(digits) == 3):
            return f"{kind}-00{value:0{3 if kind == 'B' else 2}}"
        at = (value - 1) // 2 if kind == "P" else value - 2 if kind in "TU" else int(digits[:-2]) - 1
        rest = f"{at:03}{digits[-2:]}" if kind == "B" else f"{value:03}"
        return f"{kind}-{MODULES[at % 3]}{rest}"
    return re.sub(r"\b([RJPTUB])-(\d+)\b", new, text)


def by_module(files):
    """big() 的包拆成目录：公共部分加三个模块。模块 01 的新建接口还要写模块 02 的表，有一条交接。"""
    files = {renumber(name): json.loads(renumber(json.dumps(content, ensure_ascii=False))) for name, content in copy.deepcopy(files).items()}
    out = {k: v for k, v in files.items() if k not in ("decisions.json", "requirements.json", "acceptance.json", "spec.md", "model.md", "design/api.json", "design/data.sql")}

    def owner(at):
        return MODULES[at % 3]
    for row in files["requirements.json"]:
        at = int(row["id"][2:4]) - 1
        out.setdefault(f"requirements/{at + 1:02}.json", []).append({**row, "module": owner(at)})
    for row in files["acceptance.json"]:
        out.setdefault(f"acceptance/{row['id'][2:4]}.json", []).append(row)
    schemas = files["design/api.json"]["components"]["schemas"]
    out["design/api/00.json"] = {"openapi": "3.1.0", "info": {"title": "用品", "version": "1"}, "paths": {}, "components": {"schemas": {"Error": schemas.pop("Error")}}}
    out["design/data/00.sql"] = "-- 公共部分没有表\n"
    tables, sql = {m: [] for m in MODULES}, {m: [] for m in MODULES}
    for at, text in enumerate(re.split(r"\n(?=create table)", files["design/data.sql"])):
        sql[owner(at)].append(text)
        tables[owner(at)].append(f"form_{at + 1:03}")
    for m in MODULES:
        api = out[f"design/api/{m}.json"] = {"openapi": "3.1.0", "paths": {}, "components": {"schemas": {}}}
        for at, (code, schema) in enumerate(schemas.items()):
            if owner(at) == m:
                api["components"]["schemas"][code] = schema
        for route, item in files["design/api.json"]["paths"].items():
            if owner(int(route[10:13]) - 1) == m:
                api["paths"][route] = item
        text = json.dumps(api, ensure_ascii=False).replace('"#/components/schemas/Error"', '"00.json#/components/schemas/Error"')
        out[f"design/api/{m}.json"] = json.loads(text)
        out[f"design/data/{m}.sql"] = "\n".join(sql[m])
        out[f"spec/{m}.md"], out[f"model/{m}.md"] = f"# 模块 {m} 的规格", f"# 模块 {m} 的对象"
        out[f"decisions/{m}.json"] = [{"id": f"D-{m}01", "topic": "默认排序", "status": "code", "choice": "新的在前", "source": [], "reason": "好找", "alternative": "", "ask": False}]
    out["spec/00.md"], out["model/00.md"], out["decisions/00.json"] = files["spec.md"], files["model.md"], files["decisions.json"]
    out["design/api/01.json"]["paths"]["/api/form_001"]["post"]["x-tables"]["write"].append("form_002")
    card_one = out["tasks/T-01002.md"].replace("depends: T-0001", "depends: T-0001, T-02003").replace("tables: form_001", "tables: form_001, form_002")
    out["tasks/T-01002.md"] = card_one
    out["plan.json"]["handoffs"] = [{"id": "H-01", "from": "T-02003", "to": "T-01002", "what": "reserve(tx, lines)：占用；不够就抛 OUT", "behaviors": ["B-0100005"]}]
    out["plan.json"]["starts"][1]["units"].sort(key=lambda u: ("02", "01", "03").index(u["id"][2:4]))
    out["modules.json"] = [{"id": m, "title": title, "does": "管自己的单子", "not": "别人的单子", "tables": tables[m], "uses": uses}
                           for m, title, uses in zip(MODULES, ("申领", "库存", "采购"), (["02"], [], ["02"]))]
    return out


def scheduled(files):
    """by_module() 的包，几块之间有了各种关系：等代码、先用样例、撞文件、撞表、一张谁都往里加的表。"""
    files = copy.deepcopy(files)

    def head(task, **change):
        name = f"tasks/{task}.md"
        for field, more in change.items():
            files[name] = re.sub(rf"(?m)^{field}: (.*)$", lambda m: f"{field}: " + ", ".join(x for x in (m.group(1), more) if x), files[name])
    head("T-01005", depends="T-01002")
    head("T-01008", tables="form_005", files="src/menu/index.ts")
    head("T-03004", depends="T-02009")
    head("T-03007", files="src/menu/**")
    for module, route in (("02", "/api/form_011"), ("03", "/api/form_009")):  # 都往记录里加一条；调拨还改报损的表
        files[f"design/api/{module}.json"]["paths"][route]["post"]["x-tables"]["write"].append("form_log")
    files["design/api/02.json"]["paths"]["/api/form_011"]["post"]["x-tables"]["write"].append("form_008")
    head("T-02012", tables="form_log, form_008")
    head("T-03010", tables="form_log")
    files["design/data/00.sql"] = "-- append: 每个写操作\ncreate table form_log (id bigint primary key, what text not null);\n"
    files["plan.json"]["handoffs"] += [
        {"id": "H-02", "kind": "code", "from": "T-01002", "to": "T-01005", "what": "releaseForm(tx, id)：放回占用；已经放过的再调一次，什么都不变", "behaviors": ["B-0100305"]},
        {"id": "H-03", "kind": "data", "from": "T-02006", "to": "T-01008", "what": "盘点单存进 form_005 的数量，常用清单按它排先后，只读", "behaviors": ["B-0100601"]},
        {"id": "H-04", "from": "T-02009", "to": "T-03004", "what": "listLosses(tx, from, to)：这段时间报损了哪些、各多少", "behaviors": ["B-0300201"]}]
    files["plan.json"]["needs"] = [{"id": "N-01", "what": "常用清单的真实样例", "who": "行政", "before": "T-01008", "until": "用 examples 里的顶着"}]
    files["DECISIONS.md"] = "# 给负责人\n## 要您给的\n- 常用清单的真实样例\n"
    files["tasks/T-01008.md"] += ("\n## 要读的\n- `package/spec/01.md` 全文\n- `package/design/pages/P-01013.md` 的“字段”\n\n## 容易错的规则\n- 一次最多 26 件\n\n"
                                  "## 不做的\n- 改盘点单的数（T-02006）\n- 导出成表格\n")
    return files
