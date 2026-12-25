"""show：把一张卡或一块业务要用的行为、接口、库表打印在一起，不用去翻大 JSON。"""
from __future__ import annotations

import json
import re

import lines
import match
from base import Refusals, Refuse
from plan import Package
from state import handoff_line, need_line


def references(value):
    """里面提到的 #/components/…。"""
    if isinstance(value, str):
        return [value] if value.startswith("#/components/") else []
    inner = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return [r for v in inner for r in references(v)]


def look_up(api, pointer):
    for key in pointer[2:].split("/"):
        api = api.get(key.replace("~1", "/").replace("~0", "~")) if isinstance(api, dict) else None
    return api


def dump(value, margin=""):
    """短的写在一行里，长的才展开。"""
    line = json.dumps(value, ensure_ascii=False)
    if len(line) <= 110 or not isinstance(value, (dict, list)):
        return line
    inner = margin + "  "
    rows = [f"{json.dumps(k, ensure_ascii=False)}: {dump(v, inner)}" for k, v in value.items()] if isinstance(value, dict) else [dump(v, inner) for v in value]
    left, right = "{}" if isinstance(value, dict) else "[]"
    return left + "\n" + ",\n".join(inner + r for r in rows) + "\n" + margin + right


def show_lines(project):
    """排班，出包、施工随时能看。"""
    pack = Package(project)
    if not pack.plan() or not pack.tasks():
        raise Refuse("缺文件", "还没有计划或任务卡，排不了班", "package/plan.json、package/tasks/", "写到第 7 步再看")
    schedule = lines.of(pack)
    pack.handoffs(), pack.pages()
    if pack.shapes:
        raise Refusals(pack.shapes)
    if lines.planned(schedule):
        lines.advise(pack, schedule)
    return schedule.page().rstrip()


MANY = 20  # 接口多过这么些，就按模块分


def module_of(op):
    """接口算哪个模块：写了 x-module 的照它；没写的，用路径里第一段有意思的字。"""
    return op["module"] or next((s for s in op["route"].split("/") if s and s != "api" and not re.match(r"\{|v\d+$", s)), "/")


def show_roles(project):
    """每个角色能调哪几个接口、不能调哪几个，照 api.json 的 x-roles。"""
    pack = Package(project)
    ops, (table, asked) = pack.operations(), match.who_may(pack)
    if pack.shapes:
        raise Refusals(pack.shapes)
    if not table:
        raise Refuse("缺文件", "没有哪个接口写了 x-roles 里的角色，打不出这张表", "package/design/api.json", '在接口上写 x-roles：{"主管": "本部门的"}')
    modules = {}
    for name in asked:
        modules.setdefault(module_of(ops[name]), []).append(name)
    split = len(asked) > MANY and 1 < len(modules) <= len(asked) / 2  # 一个模块才一个接口的，分了更难看

    def told(names):
        if len(names) == len(asked):
            return f"全部 {len(names)} 个"
        if not split:
            return f"{len(names)} 个" + ("：" if names else "") + "、".join(names)
        held = {m: [n for n in every if n in names] for m, every in modules.items()}
        return f"{len(names)} 个" + ("：" if names else "") + "；".join(f"{m} " + (f"全部 {len(mine)} 个" if len(mine) == len(modules[m]) else "、".join(mine)) for m, mine in held.items() if mine)
    rows = [("没登录的", [n for n, allow in asked.items() if "公开" in allow]), *table.items()]
    out = ["照 design/api.json 的 x-roles。只说能不能调；能调的只看得到自己的还是全部，看接口里那个角色后面的话。", "", "| 角色 | 能调 | 不能调 |", "|---|---|---|"]
    for who, may in rows:
        out.append(f"| {who} | {told(may)} | {told([n for n in asked if n not in may])} |")
    if split:
        out += ["", "各模块的接口：", *(f"- {m}：{'、'.join(names)}" for m, names in modules.items())]
    bare = [n for n, op in ops.items() if not op["roles"] and op["caller"] != "worker"]
    return "\n".join(out + (["", f"没写 x-roles 的，不在表里：{'、'.join(bare)}"] if bare else []))


def show(project, ident):
    if ident in ("lines", "roles"):
        return show_lines(project) if ident == "lines" else show_roles(project)
    pack = Package(project)
    cards, behaviors, operations, tables, api = pack.tasks(), pack.behaviors(), pack.operations(), pack.tables(), pack.json("design/api.json", need=False)
    unit = next((u for _, u in pack.units() if u["id"] == ident), None)
    chosen = [t for t in (unit["tasks"] if unit else [ident]) if t in cards]
    if pack.shapes:
        raise Refusals(pack.shapes)
    if not chosen:
        raise Refuse("断链", f"没有 {ident}", "package/tasks/、package/plan.json", "写 T-…、U-…、lines 或 roles；有这些：" + "、".join([*cards, *(u["id"] for _, u in pack.units())]))

    def used(field):
        return list(dict.fromkeys(x for t in chosen for x in cards[t][field]))
    out = [f"{unit['id']} {unit.get('title', '')}，旅程 {'、'.join(unit.get('journeys', [])) or '没有'}"] if unit else []
    for t in chosen:
        out += ["", f"==== {t} {cards[t]['title']}（package/tasks/{t}.md，risk: {cards[t]['risk']}）"]
        if cards[t]["files"]:
            out.append("会动的文件：" + "、".join(cards[t]["files"]))
        out += ["交接：" + handoff_line(h) for h in pack.handoffs() if t in (h["from"], h["to"])]
        out += ["这张卡之前要拿到：" + need_line(n) for n in pack.needs() if n["before"] == t]
        for b in (behaviors[b] for b in cards[t]["behaviors"] if b in behaviors):
            out += ["", f"{b['id']} {b.get('title', '')}"]
            out += [f"  {k}: {'、'.join(v) if isinstance(v, list) else v}" for k, v in b.items() if k not in ("id", "title")]
    todo = []
    for name in used("operations"):
        if name in operations:
            method, route = operations[name]["method"], operations[name]["route"]
            item = api["paths"][route]
            out += ["", f"==== 接口 {name}：{method.upper()} {route}", dump(item[method])]
            if item.get("parameters"):
                out += ["这个地址下共用的参数：", dump(item["parameters"])]
            rules = item[method].get("security", api.get("security"))
            todo += references(item[method]) + references(item.get("parameters")) + [f"#/components/securitySchemes/{k}" for r in rules or [] for k in r]
    seen = set()
    while todo:
        pointer = todo.pop(0)
        if pointer not in seen:
            seen.add(pointer)
            value = look_up(api, pointer)
            out += ["", f"==== {pointer[2:]}", "没有这一条" if value is None else dump(value)]
            todo += references(value)
    for name in used("tables"):
        if name in tables:
            out += ["", f"==== 表 {name}", tables[name]["text"]]
    return "\n".join(out).strip()
