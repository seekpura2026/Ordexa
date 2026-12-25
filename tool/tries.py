"""一定要试的：编号 A1、A2……，写在请求旁边的 CHECKLIST.md，结果里一条不能少。"""
from __future__ import annotations

import re

import lines as schedule
from plan import ATTACKED


def listed(state, subject, role, new, walked, whole=False):
    """这一路这次一定要试的：{"A1": 原文}。

    new：这一路要从头看的块；walked：product 要走旅程的块；whole：终审第 1 轮，security 另加评过又改过的卡、几块都写的表。第 2 轮起只加上一轮没试成的。"""
    rows, package, before = [], state.package, state.answered.get((subject, role))
    if before and subject in state.reviews and role in state.failed_roles(subject):
        rows += [x["what"] for x in before.get("not_tried") or []]
    if role == "product":
        cards = [state.tasks[t].card for t in state.cards(walked)]
        pages = [p for p in package.pages() if any(p in c["pages"] for c in cards)]
        roles = {}
        for page in pages:  # 从哪进来、登不登录，一个面一个样，照那个面自己写的说；旧包没写，都从首页登录
            way = package.surface_of(page).get("enter", "")
            for who in package.pages()[page]["roles"]:
                roles.setdefault((who, way), []).append(page)
        rows += [(f"当一回“{who}”，照“{way}”进来，自己找路" if way else f"用“{who}”登录一遍，从首页自己找路") + f"，走到 {'、'.join(at)}" for (who, way), at in roles.items()]
        titles = package.journeys()
        rows += [f"旅程 {j}「{titles.get(j, '')}」从头走到终态，每一步换成该做的角色" for j in dict.fromkeys(j for u in walked if u in state.units for j in state.units[u].get("journeys") or [])]
    if role == "security":
        cards = [t for t in [*state.cards(new), *(again(state) if whole else [])] if package.risks()[t] & ATTACKED]
        rows += [f"{t}「{state.tasks[t].card['title']}」：{text}" for t in cards for text in package.dangers(t) or ["卡里没写“要防什么”（旧包）：照它碰的几样，自己想三种攻法，都试"]]
        rows += together(package) if whole else []
    if role == "performance":
        rows += [row for t in state.cards(new) if "speed" in package.risks()[t] for row in speed(package, t)]
    return {f"A{n}": text for n, text in enumerate(dict.fromkeys(rows), 1)}


def again(state):
    """security 看过、后来又改过的卡。阶段末不为它再派 security，终审就是第二次。"""
    out = []
    for unit in state.units:
        # 从头看过它的那个对象，后面几轮也核对它的改动；阶段末 engineering 看过的不算
        homes = {e["task"] for e in state.events if e["event"] == "review-asked" and unit in (e.get("new") or {}).get("security", [])}
        seen = max((e["n"] for e in state.events if e["event"] == "review-asked" and e["task"] in homes and "security" in e["roles"] and not e.get("ruling")), default=0)
        out += [t for t in state.cards([unit]) if seen and any(e["n"] > seen for e in state.work_of(t))]
    return out


def together(package):
    """两块以上都写的表，其中有一块碰钱、权限、数据或外面的系统：合起来才有的洞多半在这里。"""
    plan, risks, writers = schedule.of(package), package.risks(), {}
    for unit in plan.units:
        for table in plan.writes(unit):
            writers.setdefault(table, []).append(unit)
    return [f"表 {table}：" + "、".join(f"{u}「{plan.units[u].get('title', '')}」" for u in units) + "都写。两块的动作同时来、先后倒过来、一块做到一半另一块撤掉，各试一次；最后的数和流水对得上"
            for table, units in sorted(writers.items()) if units[1:] and any(risks[t] & ATTACKED for u in units for t in plan.units[u]["tasks"])]


def speed(package, task):
    """这张卡的快慢要求：放在阶段末那一层的行为；要防什么里说快慢的，卡只写了 speed 就是全部。"""
    card, layers = package.tasks()[task], package.layers()
    behaviors = [(b, package.behaviors().get(b)) for b in card["behaviors"]]
    rows = [f"{b} {x['title']}：{x['then']}" for b, x in behaviors if x and layers.get(x["layer"], {}).get("when") == "stage"]
    rows += [x for x in package.dangers(task) if package.risks()[task] == {"speed"} or re.search(r"秒|\bms\b|\d\s?ms|快|慢|超时|万[条行张个]", x)]
    return [f"{task}「{card['title']}」：{x}" for x in rows or ["资料没写数。照它会有的数据量，量最慢的一步，写下数据量和用时"]]


def lines(items, path, role, again=False):
    """评审请求里的那一段：只说单子在哪、什么时候打开。内容是卡里的原文，写在这里，“先看代码再看卡”就成了空话。"""
    if not items:
        return []
    when = "一开始就看" if again or role == "product" else "先看完代码、自己动过手，写下它到底做了什么，再打开"
    return ["", "## 一定要试的", "", f"- 单子在 `{path}`，{len(items)} 条，编号 A1 到 A{len(items)}。{when}",
            "- 一条一条真的动手试，再往外想。每条在 `checked` 里的 `covers` 写上编号；没试成的写进 `not_tried`，说明原因，结论就不能是 pass。少一条，工具不收"]


def sheet(subject, role, items):
    """请求旁边那份 CHECKLIST.md。"""
    return "\n".join([f"# 一定要试的：{subject}（{role}）", "", *(f"- {ident} {text}" for ident, text in items.items())]) + "\n"


def read(items, checked, untried):
    """核对结果。checked 只给写完整的那几条。返回 ([(问题, 怎么改)], [没试成的])。"""
    bad, out, covered = [], [], set()
    for row in checked:
        covers = row.get("covers") or []
        if not isinstance(covers, list) or not all(isinstance(x, str) for x in covers):
            bad.append((f"covers 要是编号的数组，写的是 {covers!r}", '写成 "covers": ["A1", "A2"]'))
            continue
        covered |= {x.strip() for x in covers}
    if not isinstance(untried, list) or not all(isinstance(x, dict) for x in untried):
        return bad + [("not_tried 要是数组，里面是对象", '写成 "not_tried": [{"item": "A5", "why": "为什么没试成"}]；都试了就写 []')], []
    for row in untried:
        item, why = str(row.get("item") or "").strip(), str(row.get("why") or "").strip()
        if not item or not why:
            bad.append((f"not_tried 的{item or '一条'}没写全", "item 写编号，why 写为什么没试成、缺什么"))
        else:
            out.append({"item": item, "why": why, "what": items.get(item, item)})
    skipped = {x["item"] for x in out}
    odd = sorted(x for x in covered if x not in items)
    if odd:
        bad.append((f"covers 里的 {'、'.join(odd)} 请求里没有", "照 CHECKLIST.md 里的编号写" if items else "这份请求没有编号的，covers 不用写"))
    left = [i for i in items if i not in covered and i not in skipped]
    if left:
        bad.append((f"一定要试的少了 {len(left)} 条：" + "；".join(f"{i} {items[i]}" for i in left[:5]) + (f"；……还有 {'、'.join(left[5:])}" if left[5:] else ""),
                    "去试，在 checked 里写清怎么试的、看到什么，covers 写上编号；真试不成的写进 not_tried，说明原因"))
    return bad, out
