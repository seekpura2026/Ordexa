"""LINES.md 和派工单的字。"""
from __future__ import annotations

import re

from base import mentions
from trace import cells

RUN = "python3 package/tool/ordexa.py"
MADE = "工具从计划和任务卡算出来的，不手改；改了包，`change end` 会重写。"


def section(text, title):
    """卡里这一节的正文，去掉注释。"""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    found = re.search(rf"^(#+)[ \t]*{title}[^\n]*\n(.*?)(?=^#+[ \t]|\Z)", text, re.M | re.S)
    return [line.rstrip() for line in found.group(2).splitlines() if line.strip()] if found else []


def joined(rows, empty="—"):
    return "、".join(rows) or empty


def handoffs(lines, unit, end):
    """end 是 to：别人交给它的；from：它交给别人的。"""
    other = "from" if end == "to" else "to"
    return [(h, lines.home[h[other]]) for h in lines.pack.handoffs() if lines.home.get(h[end]) == unit and lines.home.get(h[other]) not in (None, unit)]


# ---- LINES.md ----

def page(lines):
    many, ids = lines.count > 1, [u for u in lines.units if u not in lines.alone]
    out = ["# 施工排班", "", MADE, "", "## 开几路", "", (f"**最多同时 {lines.count} 路。**" if many else "**不开路，照 `next` 一张一张做。**") + f"{lines.why}。", "",
           "| 同时几路 | 做完要多久 | 比一路省 |", "|---|---|---|"]
    out += [f"| {n} | {t} | {lines.saved(n)}% |" for n, t in lines.times.items()]
    out += ["", "一条行为算一份工夫，合并、评审、演练不算在内。", "", f"最长的一串：{lines.longest()}。再开多少路也短不过它。"]
    links = lines.links()
    out += [f"- {x}" for x in links] or ["- S-0 和样板块后面，没有哪块要等别的块的代码。"]
    if lines.pairs():
        out += ["", f"另外有 {len(lines.pairs())} 对块本来能同时做，因为动同一处只能排队，见下表。"]
    out += ["", "## 每块业务", "", "`S-0` 和样板块单独做，后面的都等它们，表里不重复写。", "",
            "| 块 | 哪个 START | 卡 | 行为 | 等谁的代码 | 先用谁的样例 | 不能和谁同时（因为什么） | 评审 |", "|---|---|---|---|---|---|---|---|"]
    pairs = set(lines.pairs())
    for u, unit in lines.units.items():
        hits = [f"{o}：{lines.told(u, o)}" for o in ids if (u, o) in pairs or (o, u) in pairs] if u in ids else ["谁都不能，单独做" + ("（样板块）" if u == lines.sample else "")]
        out.append(f"| {lines.title(u)} | {unit['start']['id']} | {joined(unit['tasks'])} | {lines.work[u]} | {joined(sorted(lines.waits(u), key=lines.place.get))} | {joined(sorted(lines.borrows(u), key=lines.place.get))} | "
                   f"{'<br>'.join(hits[:6]) + (f'<br>……共 {len(hits)} 块' if hits[6:] else '') or '—'} | {reviews(lines, u)} |")
    out += ["", "## 先后", "", f"照 {lines.count} 路试算出来的，真做时谁先合完，谁接着开下一块，以 `next` 说的为准。", "", "| 从 | 到 | 做哪块 | 这时一起开着 |", "|---|---|---|---|"]
    rows = lines._run(lines.count)[1]
    out += [f"| {a} | {b} | {lines.title(u)} | {joined([o for x, y, o in rows if o != u and x <= a < y])} |" for a, b, u in rows]
    if many:
        first = next((u for u in ids), "U-03")
        out += ["", "## 怎么开，怎么合", "",
                f"1. `S-0` 和样板块 {lines.sample} 在主线上做完。样板块的评审没有 must 了、第一次部署演练过了，才开路。",
                f"2. `{RUN} line {first}`，可以一次写几块。每块得到一份自己的代码和一份派工单，工具打印它们在哪。把派工单全文发给一个新会话，一块一个。`package/lines/` 里的是底稿，发打印出来的那份，它多写了此刻还开着哪几路。",
                f"3. 哪一路说做完了，就在主线上 `{RUN} merge {first}`，一次合一块。不过的退回那一路，发给原来写它的会话。",
                f"4. 合完一块就运行 `{RUN} next`，它说接着开哪块、送哪份评审。不等别的路。",
                "5. 有路开着时，主线只管开、合、派评审、改包，不写业务代码。",
                "", "开不了新会话，就不开路，照 `next` 在主线上一张一张做，先后照上面的表。"]
    return "\n".join(out) + "\n"


def reviews(lines, unit):
    roles = lines.pack.reviewers(unit)
    if not roles:
        return "跟样板块一起" if unit in lines.alone else "—"
    return "；".join(f"{said}：{'、'.join(r for r, w in roles.items() if w == when)}" for when, said in (("now", "收口就评"), ("stage", "阶段末评")) if when in roles.values())


# ---- 派工单 ----

def sheet(lines, unit):
    pack, one = lines.pack, lines.units[unit]
    cards = [(t, lines.cards[t]) for t in one["tasks"]]
    title = lines.title(unit)
    out = [f"# 派工单：{title}", "", MADE, "",
           f"你是一个新会话，只做一块业务：**{title}**。从它的第一条测试做到能合进主线，做完交回、停下。别的块有别的会话同时在做，你看不见它们，它们也看不见你。", "",
           "## 先做这几步", "",
           f"1. `git branch --show-current` 应该是 `line/{unit}`。不是就停下，回一句“我不在 {unit} 的那份代码里”，什么都不改。",
           "2. 读 `package/roles/implementer.md` 从“先读”到“交回前自己看一遍”；它开头要填的几行，就是这份派工单。再读 `package/guide/1-task.md`。",
           f"3. 读下面“先看哪几节”。\n4. 运行 `{RUN} next`，它说从哪张卡的哪一步开始。没做过的话，就是 `{RUN} show {one['tasks'][0]}`，读完写这张卡的第一条测试。" if cards else "", "",
           "## 做什么", ""]
    if one["start"].get("goal"):
        out.append(f"这个阶段（{one['start']['id']} {one['start'].get('title', '')}）要做到：{one['start']['goal'].rstrip('。')}。")
    names = pack.journeys()
    if one.get("journeys"):
        out.append("这块收口时要走通的旅程：" + "、".join(f"{j} {names.get(j, '')}".strip() for j in one["journeys"]))
    out += ["", "照这个先后，一张关了再做下一张：", "", "| 卡 | 做什么 | 行为 | 碰到什么（risk） |", "|---|---|---|---|"]
    out += [f"| `package/tasks/{t}.md` | {card['title']} | {joined(card['behaviors'])} | {card['risk']} |" for t, card in cards]
    out += ["", "**不做的**", ""]
    out += [f"- {t}：{re.sub(r'^[-*] *', '', x)}" for t, _ in cards for x in section(pack.raw(f"tasks/{t}.md"), "不做的")]
    out += ["- 别的块的卡，看到毛病也不改，写进交回。"]
    out += files(lines, unit) + meets(lines, unit) + places(lines, unit, cards)
    out += ["", "## 每张卡怎么走", ""] + rounds(lines, unit, cards)
    out += [
            "", "## 规矩", "",
            "- 只在这份代码里干活：不切分支，不去改主线那一份。环境变量，发给你的人没另外说就是没有。",
            "- 没看到测试失败，不写业务代码；`red` 以后不改测试。",
            "- `package/` 和 `construction/` 不手改。卡和合同对不上、缺了东西，写进交回，由主线改包。",
            "- 不加依赖，不改表：骨架里一次装全、建全了。真缺，写进交回。",
            "- 端口、库都由工具每次分新的，不写死，不停别人的容器，不运行 `docker compose down`。",
            f"- 主线的命令在这里不能用：`review` `merge` `close` `verify` `change`。要主线的新东西，运行 `{RUN} line`（后面不带编号），它把主线合进来。",
            "- 不开别的会话，不推送，不部署。"]
    risks, roles = pack.risks(), pack.reviewers(unit)
    risky = [t for t, _ in cards if risks[t]]
    if risky:
        out.append(f"- {'、'.join(risky)} 写了 risk：卡里“要防什么”的每一条都要有测试。")
    if "security" in roles:
        out.append(f"- {'这块一合进来' if roles['security'] == 'now' else '这个阶段的块都合完'}，就有安全专项审照着“要防什么”一条一条真攻。你先攻一遍，别等它攻出来。")
    if "performance" in roles:
        out.append("- 这个阶段的块都合完，有性能专项审灌进大数据量真的量。")
    out += back(lines, unit)
    return "\n".join(out) + "\n"


def rounds(lines, unit, cards):
    """每张卡的命令，照头一张卡写；有页面的卡分两轮。"""
    if not cards:
        return ["这块还没有卡。"]
    pack = lines.pack
    known = pack.behaviors()
    later = {b for h, _ in handoffs(lines, unit, "to") if h.get("kind") == "data" for b in h["behaviors"]}  # 对方没合进来以前过不了
    paged, shown = [t for t, card in cards if card["pages"]], [p for _, card in cards for p in card["pages"] if p in pack.browser_pages()]
    first, card = next(((t, c) for t, c in cards if c["pages"]), cards[0])
    on_page = [b for b in card["behaviors"] if known.get(b, {}).get("page") or known.get(b, {}).get("layer") in ({r.get("walk") for r in pack.surfaces()} or {"e2e"})]
    rows = [(said, ids) for said, ids in (("接口和规则", [b for b in card["behaviors"] if b not in on_page]), ("页面", on_page)) if ids]
    out = [f"拿 {first} 作例子，编号都是它的：", "", "```sh", f"{RUN} show {first}   # 这张卡的行为、接口、库表"]
    for said, ids in rows:
        done = [b for b in ids if b not in later]
        out += ["", f"# {said}：这一轮的测试一次写全，看着每一条都因为断言失败", f"{RUN} red {first} {' '.join(ids)}"]
        out += ["# 写刚好够的代码，测试一个字不改" + ("；接头测试对方没合进来以前过不了，先不点名" if len(done) < len(ids) else ""), f"{RUN} green {first} {' '.join(done)}"] if done else []
    out += ["", f"{RUN} refactor {first}   # 整理完再跑一遍", f"{RUN} done {first}", "```", "",
            "每一轮先 `red` 后 `green`。没把握的（算法、锁、外部服务）可以单独先做一小组。每一步工具自己提交，不用你提交。拿不准下一步，就运行 `next`。"]
    if paged:
        helpers = dict.fromkeys("/".join(filter(None, (pack.layers().get(pack.surface_of(p).get("walk"), {}).get("in"), "tests/support/page.ts"))) for p in shown)
        out += ["", f"**有页面的卡（{'、'.join(paged)}）分两轮：先接口和规则，再页面。页面那一轮当场做完，不留到收口，也不留给别人。**", "",
                "- 先写浏览器测试（E2E），看着它失败，再写页面。",
                *([f"- 测试走到 `states` 里的每一个状态，断言看到了它，就在原地调用 `checkState`（{joined([f'`{x}`' for x in helpers])}）。它一次做完三件：扫 axe；在 {pack.told_sizes(dict.fromkeys(shown))}查页面规则；各截一张图。",
                "- 有一个状态没调用它，或者它报了要改的，`green` 和 `refactor` 都不过。改页面，不改助手。",
                    "- `green` 以后打开 `construction/shots/` 里这几页的截图，自己看一遍好不好看、好不好用。"] if shown else ["- 测试要走到 `states` 里的每一个状态，并断言看到了它。"])]
    return out


def files(lines, unit):
    """只许动哪些，哪些是别人占着的。"""
    out = ["", "## 只许动这些文件", ""] + [f"- `{f}`" for f in sorted(lines.files(unit))]
    others = [o for o in lines.units if o not in lines.alone and o != unit and not lines.clash(unit, o)]
    out += ["", "单子以外的文件，先当不能动。非动不可、下面又没有别人占着的，可以动，写进交回；别人占着的一律不动，动了合不进去。"]
    if others:
        out += ["", "可能和你同时在做的块，占着这些：", ""]
        out += [f"- {lines.title(o)}：{joined([f'`{f}`' for f in sorted(lines.files(o))])}" for o in others[:12]]
        out += [f"- 还有 {len(others) - 12} 块，见各自的 `package/lines/U-….md`"] if others[12:] else []
    return out


def meets(lines, unit):
    """接谁的、交给谁、哪几条是接头测试。"""
    pack, out = lines.pack, ["", "## 接谁的，交给谁", ""]
    got, given, told = handoffs(lines, unit, "to"), handoffs(lines, unit, "from"), set()
    for h, other in got:
        told.add(other)
        mine = [b for b in h["behaviors"] if lines.home.get(pack.owner(b)) == unit]
        proof = joined(mine or [f"{b}（归 {lines.home.get(pack.owner(b))}，不用你写）" for b in h["behaviors"]])
        if h.get("kind") != "data" or other in lines.alone:
            out.append(f"- **用 {lines.title(other)} 做的**（{h['id']}，{h['to']} 开始用）：{h['what']}。它的代码已经在你这份里，直接调，不另写一份。{proof} 证明接上了。")
            continue
        read = {x for t in lines.units[unit]["tasks"] for x in lines.cards[t]["tables"]} | {x for t in lines.units[unit]["tasks"] for op in lines.cards[t]["operations"] if op in pack.operations() for x in pack.operations()[op]["reads"]}
        wrote = {x for t in lines.units[other]["tasks"] for x in lines.cards[t]["tables"] if not pack.tables().get(x, {}).get("append")} | lines.writes(other)
        found = [f"`package/examples/{x}.json`" for x in sorted(read & wrote) if (pack.dir / f"examples/{x}.json").is_file()]
        out.append(f"- **先用 {lines.title(other)} 的样例**（{h['id']}，{h['to']} 开始用）：{h['what']}。不等它的代码；测试里照 {joined(found, '`package/examples/` 里的样例')} 往库里放数据，照样先红后绿。")
        if not mine:
            out.append(f"  - 接头测试是 {proof}。")
            continue
        out.append(f"  - 接头测试 {proof}：走 {other} 真的入口做出数据，不许拿样例顶。{other} 没合进来以前它会失败，这是对的：`red` 照记，标着“等 {other}”，`green`、`done` 不催它。你比 {other} 后合的话，由你接上：先运行 `{RUN} line`，再改到它通过。")
    for other in sorted(lines.waits(unit) - told, key=lines.place.get):
        out.append(f"- **用 {lines.title(other)} 做的**：{'、'.join(lines._waits[unit][other])}。它的代码已经在你这份里。")
    for h, other in given:
        kind = "它等你合进去才开工" if h.get("kind") != "data" else "它现在拿样例顶着，靠你把数据写成说好的样子"
        out.append(f"- **交给 {lines.title(other)}**（{h['id']}，{h['from']} 做出来）：{h['what']}。{kind}；名字、输入输出照这里写的，不改。它那边的 {joined(h['behaviors'])} 会走你的入口。")
    needs = [n for n in pack.needs() if lines.home.get(n["before"]) == unit]
    out += [f"- 要别人给的 {n['id']} {n['what']}：{n['before']} 之前要，找{n['who']}；没给时{n['until']}。" for n in needs]
    return out if out[3:] else [*out, "- 没有：不等谁，也没有谁等你。"]


def places(lines, unit, cards):
    """共用的东西在哪，先看哪几节。"""
    pack, out = lines.pack, ["", "## 共用的东西在哪", ""]
    out.append("- 登录、权限、菜单外壳、表，`S-0` 和样板块都做好了；共用的函数和组件各归哪张卡做，看下面列的和 `package/design/architecture.md` “共用的”那张表，已经合进来的照用，不另造。各放在哪、一块一个的文件叫什么名字、谁来收，看同一份的“目录”。")
    out += shared(pack, unit)
    known, pages = pack.pages(), [p for t in (lines.units[lines.sample]["tasks"] if lines.sample else []) for p in lines.cards[t]["pages"]]
    if any(card["pages"] for _, card in cards):
        out.append(f"- 页面的样子照 `package/design/system.md`" + (f"，和样板块已经做好的 {joined([p + ' ' + known[p]['title'] for p in dict.fromkeys(pages) if p in known])}" if pages else "") + "。" + "用词、日期和金额的写法照 `package/design/rules.json`。" * (pack.dir / "design/rules.json").is_file())
    out += ["", "## 先看哪几节", ""]
    rows = {}
    for t, _ in cards:
        for x in section(pack.raw(f"tasks/{t}.md"), "要读的"):
            rows.setdefault(re.sub(r"^\s*(?:[-*]|\d+[.、)]) *", "", x), []).append(t)
    out += [f"- {x}（{'、'.join(ts)}）" for x, ts in rows.items()]
    if not rows:
        out += ["- 每张卡的全文，和 `show` 打印的。"]
        out += [f"- `package/design/pages/{p}.md`（{t}）" for t, card in cards for p in card["pages"]]
    return out


def shared(pack, unit):
    """architecture.md“共用的”那张表里，这一块要用的几行，原样。"""
    table = [line for line in section(pack.raw("design/architecture.md"), r"(?:[\d.、]+[ \t]*)?共用的") if line.lstrip().startswith("|")]
    if not table[2:]:
        return []
    column = next((k for k, title in enumerate(cells(table[0])) if "哪几块" in title), None)
    def mine(line):
        row = cells(line)
        users = line if column is None or column >= len(row) else row[column]
        return mentions(users, unit) or re.search(r"全部|所有|都用|[每各]一?块", users) or not re.search(r"U-\d", users)  # 写的不是编号，认不出归谁的照样印
    rows = [line for line in table[2:] if mine(line)]
    return ["- 这几样这一块要用，归表里写的那张卡做，已经合进来的照用，不另写一份：", "", *table[:2], *rows, ""] if rows else []


def back(lines, unit):
    return ["", "## 做完交回", "",
            f"做完是指：`{RUN} next` 说这块的卡都关了；`git status --short` 什么都不打印。做不下去也照样交回，先做完不受影响的。", "",
            "不另写文件，只回复下面这些，没有的写“无”，然后停下等话：", "", "```text",
            f"{unit} 做完 | 做完但有疑问 | 做不下去", f"关了的卡：{' '.join(lines.units[unit]['tasks'])}", "最后的提交：…",
            "接头测试：哪几条过了，哪几条在等谁", "动了单子以外的文件：哪个，为什么", "自己定的事：…", "包里要改的、要主线做的：…", "没做到的、没把握的：…", "该共用的：是什么，在哪个文件，还有谁会用到", "```", "",
            f"合并由主线做，你不合。退回来的话：先运行 `{RUN} line` 把主线合进来，再照它说的重开卡，改好，重新交回。"]
