"""大包：模块表查得通不通，下一步该谁写。没有 modules.json 就是小包，这里什么都不做。"""
from __future__ import annotations

import re

from base import TOOL
from trace import listed, tell

MANY, LONG = 100, 30_000
GUIDE = TOOL.parent / "guides/plan/0-modules.md"
IDS = {2: "D", 4: "J", 5: "P", 7: "BTU"}
WHAT = {"D": "决定", "J": "旅程", "P": "页面", "B": "行为", "T": "卡", "U": "块"}
FILES = {"B": "acceptance.json", "D": "decisions.json", "J": "model.md", "U": "plan.json"}


def big(pack):
    return (pack.dir / "modules.json").is_file()


def number(ident):
    """B-03045 → "03"。切模块之前编的 D-01、P-01、R-001 没有模块号，算公共的。"""
    digits = ident.partition("-")[2]
    return "00" if ident[:1] in "DPR" and len(digits) < 4 else digits[:2]


def table(pack):
    """{编号: 那一行}。写得不对的报一次。"""
    if ("modules",) not in pack._read:
        good, spot, before = {}, "package/modules.json", len(pack.problems)
        for at, row in enumerate(pack.json("modules.json"), 1):
            ident = row.get("id", "")
            if not re.fullmatch(r"\d\d", ident) or ident in good or not row.get("title"):
                pack.bad("格式不对", f"第 {at} 个模块（{ident or '没有编号'}）" + ("的编号用了两次" if ident in good else "的编号要写两位数字，还要有 title"), spot, '写成 {"id":"03","title":"采购","does":"…","not":"…","tables":[],"uses":["01"]}')
            else:
                good[ident] = row
        if not good and not pack.shapes:
            pack.bad("格式不对", "modules.json 里一个模块都没有", spot, f"{pack.example('modules.json')}，写出模块；小包不用它，删掉")
        pack._read["modules",], pack._read["modules", "sound"] = good, len(pack.problems) == before and bool(good)
    return pack._read["modules",]


def name(pack, ident):
    return f"{ident} {table(pack)[ident]['title']}" if ident in table(pack) else ident


def spot(pack, kind, ident):
    if kind in "PT":
        return f"package/{'design/pages' if kind == 'P' else 'tasks'}/{ident}.md"
    return pack.where(FILES[kind], ident)


# ---- 查漏 ----

def check(pack, step, upto):
    """每一步查完以后来一次。"""
    if not big(pack):
        if step == upto == 2 and not pack.project.building and (why := too_big(pack)):
            pack.project.remind(f"{why}，一个会话写不下来：先切模块，写出 package/modules.json。读 {GUIDE} 的“第 2 步：对账，切模块”")
        return
    known = {"00", *table(pack)}
    if not pack._read["modules", "sound"]:
        return  # 模块表自己没写对，别的都是它带出来的
    if step in IDS:
        check_ids(pack, IDS[step], known)
    if step in (3, 4) and not pack.project.building:
        lost = [f"package/{('spec', 'model')[step - 3]}/{i}.md" for i in table(pack) if i != "00"]
        lost = [f for f in lost if not (pack.project.root / f).is_file()]
        if lost:
            pack.bad("缺文件", f"modules.json 里列了的模块，还缺 {'、'.join(lost)}", "、".join(lost), "发回写这个模块的会话补上；没有这个模块，就从 modules.json 去掉")
    if step == 2:
        check_uses(pack, known)
        check_needs(pack, known)
    elif step == 6:
        check_tables(pack, known)
        check_calls(pack)
    elif step == 7:
        check_writes(pack)


def too_big(pack):
    """为什么该按模块写；不用就返回空。"""
    count = len(pack.in_scope())
    return f"范围内的需求有 {count} 条" if count > MANY else too_long(pack)


def too_long(pack):
    size = pack.sources().size()
    return f"资料有 {size:,} 字" if size > LONG else ""


def hint(pack, step):
    """还没有模块表的包，第 1、2 步的 next 多说的一句。"""
    if step == 1 and not pack.split("requirements.json") and (why := too_long(pack)):
        return [f"{why}，按章分给几个会话同时登记：读 {GUIDE} 的“第 1 步：分章登记”"]
    if step == 2 and not big(pack) and (why := too_big(pack)):
        return [f"{why}，对完账接着切模块，写出 package/modules.json：读 {GUIDE} 的“第 2 步：对账，切模块”"]
    return []


def check_ids(pack, kinds, known):
    rows = {"D": lambda: [r["id"] for r in pack.decisions(need=False)], "J": pack.journeys, "P": pack.pages, "B": pack.behaviors, "T": pack.tasks, "U": lambda: [u["id"] for _, u in pack.units()]}
    lost, moved = [], []
    for kind in kinds:
        for ident in rows[kind]():
            mine = number(ident)
            if mine not in known:
                lost.append((f"{WHAT[kind]} {ident} 的前两位 {mine} 不是哪个模块的编号", spot(pack, kind, ident)))
            elif kind in "BDJ" and pack.split(FILES[kind]):
                part = pack.find(FILES[kind], ident)[0].rsplit("/", 1)[-1]
                if re.match(r"\d\d(?!\d)", part) and part[:2] != mine:
                    moved.append(f"{ident} 写在 {FILES[kind].rsplit('.', 1)[0]}/{part}")
    tell(pack, "断链", lost, f"编号前两位写模块号（{'、'.join(sorted(known))}），00 是公共部分；真有这个模块就写进 modules.json")
    if moved:
        pack.project.remind(f"编号是一个模块的，却写在另一个模块的文件里：{listed(moved)}")


def check_uses(pack, known):
    rows, where = table(pack), "package/modules.json"
    for ident, row in rows.items():
        for used in row.get("uses", []):
            if used == ident or used not in known:
                pack.bad("断链", f"模块 {ident} 的 uses 写了 {used}，" + ("那是它自己" if used == ident else "没有这个模块"), pack.where("modules.json", ident), "写别的模块的编号；没有要用的写 []")
    left = {i: {u for u in r.get("uses", []) if u in rows and u != i} for i, r in rows.items()}
    while left:
        free = [i for i, uses in left.items() if not uses & set(left)]
        if not free:
            at, seen = min(left), []
            while at not in seen:
                seen.append(at)
                at = min(left[at] & set(left))
            pack.bad("断链", "模块的 uses 绕成了圈：" + " → ".join([*seen[seen.index(at):], at]), where, "多半是有一样东西该搬到另一个模块；搬过去，去掉其中一个 uses")
            return
        for i in free:
            del left[i]


def check_needs(pack, known):
    bare, lost = [], []
    for row in pack.in_scope():
        mine = row.get("module", "")
        if not mine:
            bare.append((f"需求 {row['id']} 没有写归哪个模块", pack.where("requirements.json", row["id"])))
        elif mine not in known:
            lost.append((f"需求 {row['id']} 归的模块 {mine} 不存在", pack.where("requirements.json", row["id"])))
    tell(pack, "没归属", bare, '加上 "module":"03"；一条管两个模块的，归改数据的那个；管所有模块的写 "00"')
    tell(pack, "断链", lost, f"写 modules.json 里有的：{'、'.join(sorted(known))}")


def low(table_name):
    return table_name.rsplit(".", 1)[-1].lower()


def owners(pack):
    """{表: 模块}。modules.json 点了名的看它；没点名的看写在哪个文件里。"""
    said = {}
    for i, row in table(pack).items():
        for t in row.get("tables", []):
            said.setdefault(low(t), set()).add(i)
    # 归了两个模块的已经报过，这里不再连带着报谁写了它
    return {t: "00" if len(said.get(low(t), ())) > 1 else next(iter(said.get(low(t), ())), "") or row["module"] or "00" for t, row in pack.tables().items()}


def check_tables(pack, known):
    said, real = {}, {low(t): t for t in pack.tables()}
    for ident, row in table(pack).items():
        for t in row.get("tables", []):
            said.setdefault(low(t), []).append(ident)
            if low(t) not in real:
                pack.bad("断链", f"模块 {name(pack, ident)} 的表 {t} 不存在", pack.where("modules.json", ident), f"在 design/data/{ident}.sql 里建它，或者从 modules.json 去掉")
    for key, idents in said.items():
        if len(set(idents)) > 1:
            pack.bad("没归属", f"表 {key} 归了两个模块：{'、'.join(name(pack, i) for i in idents)}", "，".join(pack.where("modules.json", i) for i in idents), "只留给改它的那个；别的模块要写它，走接口或对方的函数，再写一条交接")
    bare = []
    for key, t in real.items():
        home, at = pack.tables()[t]["module"], pack.where("design/data.sql", t)
        if key not in said and home != "00":
            bare.append((f"表 {t} 没有归哪个模块", at))
        elif key in said and home and home not in said[key]:
            pack.bad("没归属", f"表 {t} 在 modules.json 里归 {name(pack, said[key][0])}，却写在 {home} 的文件里", f"{at}，{pack.where('modules.json', said[key][0])}", "挪到它自己模块的文件里，或者改 modules.json")
    tell(pack, "没归属", bare, "写进 modules.json 里它那个模块的 tables；几个模块公用的，建在 design/data/00.sql")


def home_of(pack, op_name, op, cards):
    """接口归哪几个模块：看它写在哪个文件；一个文件写的，看哪几张卡做它。"""
    return {op["module"]} if op["module"] else {number(t) for t in cards.get(op_name, ())}


def check_calls(pack):
    """一个模块的页面调了另一个模块的接口，uses 里要写。"""
    rows, ops, lost = table(pack), pack.operations(), {}
    for ident, page in pack.pages().items():
        mine = number(ident)
        for op in page["operations"]:
            to = ops[op]["module"] if op in ops else ""
            if mine in rows and to not in ("", "00", mine) and to not in rows[mine].get("uses", []):
                lost.setdefault((mine, to), []).append(f"{ident} 用 {op}")
    if lost:
        pack.project.remind("页面调了别的模块的接口，modules.json 的 uses 里没写：" + "；".join(f"{name(pack, a)} 要加 {b}（{listed(who)}）" for (a, b), who in lost.items()))


def check_writes(pack):
    """别的模块的接口写了这张表，要有一条交接写着这两个模块的卡。公共部分的表谁都能写。"""
    cards, met, wrong, owner = {}, set(), [], owners(pack)
    for ident, card in pack.tasks().items():
        for op in card["operations"]:
            cards.setdefault(op, []).append(ident)
    for h in pack.handoffs():
        met.add(frozenset((number(h["from"]), number(h["to"]))))
    for op_name, op in pack.operations().items():
        homes = home_of(pack, op_name, op, cards)
        for t in op["writes"]:
            to = owner.get(t, "00")
            if homes and to != "00" and to not in homes and not pack.tables().get(t, {}).get("append") and not any(frozenset((mine, to)) in met for mine in homes):
                wrong.append((f"{'、'.join(name(pack, m) for m in sorted(homes))} 的接口 {op_name} 写了 {name(pack, to)} 的表 {t}，没有一条交接写着这两个模块的卡", pack.where("design/api.json", op_name)))
    tell(pack, "断链", wrong, "改成调对方模块的函数，在 plan.json 的 handoffs 里写一条：from 是做这个函数的卡，to 是用它的卡；不该写的就从 x-tables 的 write 里去掉")


# ---- 下一步 ----

PUBLIC = {3: ["spec.md", "design/rules.json"], 4: ["model.md"], 5: ["design/system.md", "design/tokens.css", "demo/index.html"],
          6: ["design/architecture.md", "design/external.md", "commands.json", "deploy.json", "design/api.json"], 7: ["plan.json"]}
NO_PAGES = ("design/rules.json", "design/system.md", "design/tokens.css", "demo/index.html")  # 没有页面的项目把模板删掉就行
FIRST = {3: "目标、角色、用词、公用的参数、报错的写法", 4: "对象总表和权限的框架", 5: "设计系统、外壳和样板页，做进 Demo，当场发给负责人看", 6: "技术、目录、接口和库表的约定", 7: "阶段怎么分，每个 START 走通哪条主要旅程"}
LAST = {4: "补上跨模块的旅程和几处都出现的指标，", 7: "排好阶段、块和交接，看 show lines，"}


def unwritten(pack, step):
    """这一步公共部分还没写的文件。写成目录的看 00。"""
    out = []
    for one in PUBLIC[step]:
        stem, suffix = one.rsplit(".", 1)
        if one in ("spec.md", "model.md", "design/api.json") and not (pack.dir / one).is_file():
            one = f"{stem}/00.{suffix}"
        path = pack.dir / one
        if one in NO_PAGES and not path.exists():
            continue
        if not path.is_file() or not path.read_bytes().strip() or pack.is_template(one):
            out.append(f"package/{one}")
    return out


def turn(pack, step):
    """大包第 3 到 7 步轮到谁：(做什么, 读哪一节, 是不是该查漏了)。交回看 construction/modules/03-5.md。"""
    left = unwritten(pack, step)
    if left:
        return f"先写公共部分：{FIRST[step]}。还没写的：{'、'.join(left)}。写完再派模块会话", "每一步公共部分写什么", False
    def back(ident):
        path = pack.project.construction / "modules" / f"{ident}-{step}.md"
        return path.is_file() and path.read_bytes().strip()
    wait = [i for i in table(pack) if i != "00" and not back(i)]
    if wait:
        how = f"发 {TOOL.parent}/roles/module-author.md 全文，填上模块号和“第 3 步”" if step == 3 else f"还是原来那几个会话，各发一句“做第 {step} 步”"
        return (f"公共部分写好了。还差 {len(wait)} 个模块没交回第 {step} 步：{'、'.join(name(pack, i) for i in wait)}。还没派的同时派出去，{how}；"
                f"交回的是 " + "、".join(f"construction/modules/{i}-{step}.md" for i in wait)), "每一步怎么转一圈", False
    return f"各模块都交回了。你来{LAST.get(step, '')}看接缝，再查漏；报错按文件名里的模块号发回去改", "每一步怎么转一圈", True
