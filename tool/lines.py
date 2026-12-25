"""排班：几块业务谁等谁、谁和谁不能同时做、开几路，都从计划和卡算出来。只读包，不看施工做到哪。"""
from __future__ import annotations

import heapq
import re

from globs import overlap
from trace import listed, tell

SMALL = 10      # 卡不超过这么多就不开路
MOST = 6        # 最多试算到几路
SHIPS = re.compile(r"(^|/)((deploy|scripts)/|deploy\.json$|Dockerfile[^/]*$|[^/]*compose[^/]*\.(ya?ml|sh)$)")  # 装上、开起来的脚本
WHOLE = ("**", "**/*", "./**")
WHEN = {"now": "收口就评", "stage": "阶段末评"}


def of(pack):
    """一个包只算一次。"""
    if ("lines",) not in pack._read:
        pack._read["lines",] = Lines(pack)
    return pack._read["lines",]


class Lines:
    """块的编号都写 "U-03" 这样；merged、opened 是编号的集合或列表。

    样板块的评审清没清、演练过没过，这里不知道：没清完以前，别把它放进 merged。"""

    def __init__(self, package):
        self.pack, self.cards = package, package.tasks()
        self.starts, self.units = package.plan(), {}
        for number, start in enumerate(self.starts):
            for unit in start["units"]:
                self.units[unit["id"]] = {**unit, "at": number, "start": start, "tasks": [t for t in unit["tasks"] if t in self.cards]}
        self.home = {}
        for ident, unit in self.units.items():
            for t in unit["tasks"]:
                self.home.setdefault(t, ident)
        self.place = {ident: n for n, ident in enumerate(self.units)}
        self.sample = package.sample()
        self.alone = [u for u, unit in self.units.items() if unit["at"] == 0] + ([self.sample] if self.sample else [])  # 各自单独做，人人都等
        self.work = {u: sum(max(1, len(self.cards[t]["behaviors"])) for t in unit["tasks"]) for u, unit in self.units.items()}
        self._waits, self._borrows, self._shared = {u: {} for u in self.units}, {u: set() for u in self.units}, {}
        for t, card in self.cards.items():
            for d in card["depends"]:
                self._wait(t, d, f"{t} 依赖 {d}")
        for h in package.handoffs():
            if h.get("kind") != "data":
                self._wait(h["to"], h["from"], f"{h['id']}：{h['to']} 用 {h['from']} 做的")
            elif self._apart(h["to"], h["from"]):
                self._borrows[self.home[h["to"]]].add(self.home[h["from"]])
        self._after, self._tails = {u: {v for v in self.units if u in self._waits[v]} for u in self.units}, {}
        self._makers()
        self.times = {n: self._run(n)[0] for n in range(1, MOST + 1)}
        self.count, self.why = self._pick()

    def _apart(self, t, d):
        a, b = self.home.get(t), self.home.get(d)
        return a and b and a != b and a not in self.alone and b not in self.alone

    def _wait(self, t, d, why):
        if self._apart(t, d):
            self._waits[self.home[t]].setdefault(self.home[d], []).append(why)

    def _makers(self):
        """接口是哪一块做的：计划里最先写到它的那一块。"""
        self.maker = {}
        for u, unit in self.units.items():
            for t in unit["tasks"]:
                for op in self.cards[t]["operations"]:
                    self.maker.setdefault(op, u)

    # ---- 谁等谁 ----
    def waits(self, unit):
        """要它们的代码，得等合进来。S-0 和样板块不算，人人都等。"""
        return set(self._waits[unit])

    def borrows(self, unit):
        """只要它们的数据，先用样例顶。"""
        return set(self._borrows[unit])

    def behind(self, unit):
        """直接、间接等着的全部块。"""
        out, todo = set(), list(self._waits[unit])
        while todo:
            one = todo.pop()
            if one not in out:
                out.add(one)
                todo += self._waits[one]
        return out

    def tail(self, unit):
        """从它开始，后面还拖着多长一串。"""
        if unit not in self._tails:
            self._tails[unit] = 0  # 互相等的计划也不死循环
            self._tails[unit] = self.work[unit] + max((self.tail(v) for v in self._after[unit]), default=0)
        return self._tails[unit]

    def chain(self):
        """最长的一串：[块, …]，从 S-0 数起。"""
        out = list(self.alone)
        at = max((u for u in self.units if u not in self.alone), key=self.tail, default=None)
        while at and at not in out:
            out.append(at)
            at = max(self._after[at], key=lambda u: (self.tail(u), -self.place[u]), default=None)
        return out

    # ---- 谁和谁撞 ----
    def files(self, unit):
        """占哪些文件。有一张卡没写（旧包），就当什么都占。"""
        rows = [self.cards[t]["files"] or ["**"] for t in self.units[unit]["tasks"]]
        return {re.sub(r"^(?:\./)+", "", f) + ("**" if f.endswith("/") else "") for row in rows for f in row}

    def writes(self, unit):
        """写哪些表。谁都往里加的（-- append）不算。"""
        ops, tables = self.pack.operations(), self.pack.tables()
        return {w for t in self.units[unit]["tasks"] for op in self.cards[t]["operations"] if op in ops for w in ops[op]["writes"] if not tables.get(w, {}).get("append")}

    def _keeper(self, a, b, table):
        """这张表归第三块写，两块都有一条 code 的交接从它来，改数只调它的函数：是哪一块。没有就是空的。
        它只交出一个写表的函数、没有自己的接口时，看它的卡 tables 里有没有这张表。"""
        if ("from",) not in self._shared:
            self._shared["from",] = {u: set() for u in self.units}
            for h in self.pack.handoffs():
                if h.get("kind", "code") == "code" and h["to"] in self.home and h["from"] in self.home:
                    self._shared["from",][self.home[h["to"]]].add(self.home[h["from"]])
        given = self._shared["from",]
        return next((c for c in self.units if c in given[a] & given[b] - {a, b} and (table in self.writes(c) or any(table in self.cards[t]["tables"] for t in self.units[c]["tasks"]))), "")

    def shared(self, a, b):
        """两块都要动的：[("文件" 或 "表", 怎么说)]。"""
        key = (a, b) if self.place[a] < self.place[b] else (b, a)
        if key not in self._shared:
            a, b = key
            if ("files", a) not in self._shared:
                self._shared["files", a], self._shared["tables", a] = sorted(self.files(a)), self.writes(a)
            if ("files", b) not in self._shared:
                self._shared["files", b], self._shared["tables", b] = sorted(self.files(b)), self.writes(b)
            out = []
            for f in self._shared["files", a]:
                for g in self._shared["files", b]:
                    how = overlap(f, g)
                    if how:
                        out.append(("文件", (f"`{f}`" if f == g else f"`{f}` 和 `{g}`") + ("（说不准是不是同一处，当撞）" if how == "maybe" else "")))
            self._shared[key] = out + [("表", t) for t in sorted(self._shared["tables", a] & self._shared["tables", b]) if not self._keeper(a, b, t)]
        return self._shared[key]

    def told(self, a, b):
        """撞在哪，一句话；不撞是空的。"""
        rows = self.shared(a, b)
        files, tables = [w for k, w in rows if k == "文件"], [w for k, w in rows if k == "表"]
        return "；".join(([f"都要动 {'、'.join(files[:3])}" + (f" 等 {len(files)} 处" if files[3:] else "")] if files else []) + ([f"都写表 {'、'.join(tables)}"] if tables else []))

    def clash(self, a, b):
        """两块为什么不能同时做，一句话；能同时做是空的。"""
        if a == b:
            return ""
        for one in (a, b):
            if one in self.alone:
                return f"{one} 是{'样板块' if one == self.sample else ' S-0 的，'}单独做"
        for one, other in ((a, b), (b, a)):
            if other in self.behind(one):
                return f"{one} 要等 {other} 的代码"
        return self.told(a, b)

    # ---- 现在能开哪几块 ----
    def startable(self, merged, opened):
        """(现在能开的, 按先后；{开不了的: 为什么})。能开的几块可以一起开：互相不撞，加上开着的不超过 count 路。"""
        return self._ready(set(merged), list(opened), self.count)

    def _ready(self, merged, opened, limit):
        good, held = [], {}
        left = [u for u in self.units if u not in merged and u not in opened]
        first = next((u for u in self.alone if u not in merged), None)
        if first:
            what = "样板块" if first == self.sample else "S-0"
            held = {u: f"先单独做完{what} {first}" for u in left if u != first}
            busy = [o for o in opened if o != first]
            if first in left and not busy:
                return [first], held
            return [], {**held, **({first: f"{what} 单独做，等开着的 {'、'.join(busy)}"} if first in left else {})}
        for u in sorted(left, key=lambda u: (self.units[u]["at"], -self.tail(u), self.place[u])):
            missing = [d for d in self._waits[u] if d not in merged]
            hit = next((o for o in [*opened, *good] if self.shared(u, o)), None)
            if missing:
                held[u] = f"等 {'、'.join(sorted(missing, key=self.place.get))} 的代码合进来"
            elif hit:
                held[u] = f"和{'开着的' if hit in opened else '先开的'} {hit} {self.told(u, hit)}"
            elif len(opened) + len(good) >= limit:
                held[u] = f"最多同时 {limit} 路，满了" if len(opened) >= limit else f"最多同时 {limit} 路，还没开满，这次先开 {'、'.join(good)}，它排在后面"
            else:
                good.append(u)
        return good, held

    # ---- 试算 ----
    def _run(self, limit):
        """按 limit 路做完全部要多久：(用时, [(开始, 做完, 块)])。一条行为算一份工夫，合并不算。"""
        now, merged, busy, rows = 0, set(), [], []
        while True:
            for u in self._ready(merged, [b for _, _, b in busy], limit)[0]:
                heapq.heappush(busy, (now + self.work[u], self.place[u], u))
                rows.append((now, now + self.work[u], u))
            if not busy:
                return now, rows
            now, _, done = heapq.heappop(busy)
            merged.add(done)

    def _pick(self):
        said = self.pack.json("plan.json").get("lines")
        if isinstance(said, int) and not isinstance(said, bool) and 2 <= said <= MOST:
            return said, f"plan.json 的 lines 写了 {said}"
        cards = len(self.home)
        if cards <= SMALL:
            return 1, f"一共 {cards} 张卡，不超过 {SMALL} 张，不开路"
        best = 1
        for n in range(2, MOST + 1):
            if self.times[n] <= self.times[best] * 0.9 ** (n - best):  # 平均每多开一路，能再省一成
                best = n
        if self.times[best] > self.times[1] * 0.8:
            least = min(self.times.values())
            most = self.saved(min(self.times, key=self.times.get))
            return 1, "开几路都一样快，不开" if least == self.times[1] else f"开到 {MOST} 路也只省 {most}% 的时间，不到两成，不开" if most < 20 else "平均每多开一路省不出一成，不开"
        return best, f"{best} 路比一张一张做省 {self.saved(best)}% 的时间" + ("" if best == MOST else "，再往上，平均每多开一路省不出一成")

    def saved(self, lines):
        return round(100 - 100 * self.times[lines] / self.times[1]) if self.times[1] else 0

    def trial(self):
        return "，".join(f"{n} 路 {t}" for n, t in self.times.items())

    def pairs(self):
        """本来能同时做、因为动同一处只能排队的：[(块, 块)]。"""
        if ("pairs",) not in self._shared:
            ids = [u for u in self.units if u not in self.alone]
            behind = {u: self.behind(u) for u in ids}
            self._shared["pairs",] = [(a, b) for n, a in enumerate(ids) for b in ids[n + 1:] if a not in behind[b] and b not in behind[a] and self.shared(a, b)]
        return self._shared["pairs",]

    def links(self):
        """最长的一串里，后一块为什么要等前一块。"""
        chain = [u for u in self.chain() if u not in self.alone]
        return [f"{b} 等 {a}（{'、'.join(self._waits[b][a][:3])}）" for a, b in zip(chain, chain[1:])]

    def longest(self):
        chain = self.chain()
        cards = sum(len(self.units[u]["tasks"]) for u in chain)
        over = f"超过一半（{cards}/{len(self.home)}）：" if len(self.home) > SMALL and cards * 2 > len(self.home) else ""
        return f"{over}{' → '.join(chain)}，{cards} 张卡、{sum(self.work[u] for u in chain)} 条行为"

    def heavy(self):
        """样板块的行为超过全部的三分之一，说一句；没超过是空的。卡少的不说。"""
        count = {u: sum(len(self.cards[t]["behaviors"]) for t in unit["tasks"]) for u, unit in self.units.items()}
        mine, every = count.get(self.sample, 0), sum(count.values())
        if len(self.home) <= SMALL or mine * 3 <= every:
            return ""
        unit = self.units[self.sample]
        walks = {b for b, row in self.pack.behaviors().items() if row.get("journey") in (unit.get("journeys") or [])}
        ends = [t for t, card in self.cards.items() if walks & set(card["behaviors"])]
        used, todo = set(), ends + [t for t in unit["tasks"] if any(SHIPS.search(f) for f in self.cards[t]["files"])]
        while todo:  # 顺着 depends 往回走得到的都用得到
            one = todo.pop()
            if one in self.cards and one not in used:
                used.add(one)
                todo += self.cards[one]["depends"]
        spare = [t for t in unit["tasks"] if t not in used] if ends else []  # 没写旅程的，说不准哪张用不到
        return f"样板块占了全部行为的 {round(100 * mine / every)}%（{mine} 条），别的路都在等它。" + (f"它的旅程用不到的卡：{'、'.join(spare)}。能挪到后面的块就挪。" if spare else "")

    # ---- 给人看的 ----
    def names(self):
        """pack 会放进包里的。不开路就没有派工单。"""
        return ["LINES.md", *(f"lines/{u}.md" for u in self.units if self.count > 1 and u not in self.alone)]

    def pages(self):
        return {name: self.page() if name == "LINES.md" else self.sheet(name[6:-3]) for name in self.names()}

    def title(self, unit):
        return f"{unit} {self.units[unit].get('title', '')}".strip()

    def page(self):
        """LINES.md 全文。"""
        from sheet import page
        return page(self)

    def sheet(self, unit):
        """派工单全文。"""
        from sheet import sheet
        return sheet(self, unit)


# ---- 查漏：第 7 步 ----

def check(pack):
    lines, cards = of(pack), pack.tasks()
    said = pack.json("plan.json").get("lines")
    if said is not None and (isinstance(said, bool) or not 2 <= said <= MOST):
        pack.bad("格式不对", f"plan.json 的 lines 写的是 {said}", pack.where("plan.json"), f"写 2 到 {MOST}，是最多同时开几路；不写就由工具试算")
    first = {t for s in pack.plan()[:1] for u in s["units"] for t in u["tasks"]}
    wide = [(f"{t} 的 files 写了 {f}，占住了全部文件", pack.where(f"tasks/{t}.md")) for t, card in cards.items() if t not in first for f in card["files"] if f in WHOLE]
    if pack.project.building and wide:
        pack.project.remind(f"只有 S-0 的卡能写 **，这几张也写了，和谁都不能同时做：{listed([w[0].split(' ')[0] for w in wide])}")
    else:
        tell(pack, "格式不对", wide, "** 只许 S-0 的那张卡用；写到目录，如 app/orders/**、tests/orders/**")
    for h in pack.handoffs():
        spot = pack.where("plan.json", h["id"])
        if h.get("kind", "code") not in ("code", "data"):
            pack.bad("格式不对", f"{h['id']} 的 kind 写的是 {h['kind']!r}", spot, "要对方的函数、接口、组件写 code，只读对方写进库的东西写 data")
        elif h["from"] in lines.home and h["to"] in lines.home:
            check_handoff(pack, lines, h, spot)
    if planned(lines):
        advise(pack, lines)


def check_handoff(pack, lines, h, spot):
    a, b = lines.home[h["from"]], lines.home[h["to"]]
    if lines.units[a]["at"] > lines.units[b]["at"]:
        pack.bad("断链", f"{h['id']}：{h['from']} 在 {lines.units[a]['start']['id']}，比 {h['to']} 的 {lines.units[b]['start']['id']} 还晚", spot, "交出东西的那块不能排在后面的 START：调计划，或者改 from、to")
    if h.get("kind") != "data" or a == b:
        return
    if b == lines.sample and a not in {u["id"] for u in pack.plan()[0]["units"]}:
        pack.bad("断链", f"{h['id']}：样板块 {b} 要等后面的 {a} 给数据", spot, f"样板块第一个做，后面都照它抄，不能等谁。把要这份数据的卡（{h['to']}）挪到后面的块，或者把交出数据的卡（{h['from']}）挪进样板块")
    joined = [f"{t} 依赖 {d}" for t, card in pack.tasks().items() for d in card["depends"] if {lines.home.get(t), lines.home.get(d)} == {a, b}]
    if not joined and (a in lines.behind(b) or b in lines.behind(a)):
        late, early = (b, a) if a in lines.behind(b) else (a, b)
        joined = [f"{late} 隔着别的块等 {early}"]
    if joined:
        pack.bad("断链", f"{h['id']} 写成 data，可 {a} 和 {b} 之间有依赖：{listed(joined)}", spot, "真的只读它写进库的东西，就去掉这条 depends；要调它的代码，kind 改成 code")
    used = {}
    for t in lines.units[b]["tasks"]:
        card = pack.tasks()[t]
        places = [(t, card["operations"])] + [(p, pack.pages()[p]["operations"]) for p in card["pages"] if p in pack.pages()]
        for where, ops in places:
            for op in ops:
                if lines.maker.get(op) == a:
                    used.setdefault(f"{where} 用 {op}")
    if used:
        pack.bad("断链", f"{h['id']} 写成 data，可 {b} 要调 {a} 做的接口：{listed(used)}", spot, f"要对方的接口就是要代码：kind 改成 code，{h['to']} 的 depends 写上 {h['from']}")


def planned(lines):
    """卡少、又没点名要开路的，不拿排班的事打扰。"""
    return len(lines.home) > SMALL or lines.count > 1


def across(pack, lines):
    """跨块的依赖，没写交接的：(只看出先后的, 只读了对方写的表的)。"""
    order, data, ops, pages = [], [], pack.operations(), pack.pages()
    told = {(h["from"], h["to"]) for h in pack.handoffs()}
    for t, card in pack.tasks().items():
        for d in card["depends"]:
            if not lines._apart(t, d) or (d, t) in told:
                continue
            other = pack.tasks()[d]
            calls = {*card["operations"], *(op for p in card["pages"] if p in pages for op in pages[p]["operations"])}
            if calls & set(other["operations"]) or set(card["pages"]) & set(other["pages"]) or any(overlap(f, g) for f in card["files"] for g in other["files"]):
                continue
            mine, theirs = ({x for op in c["operations"] if op in ops for x in ops[op]["writes"]} for c in (card, other))
            both = {*card["tables"], *(x for op in calls if op in ops for x in ops[op]["reads"] + ops[op]["writes"])} & {*other["tables"], *theirs}
            if not both:
                order.append((t, d))
            elif both & theirs and not both & mine:
                data.append((t, d, sorted(both & theirs)))
    return order, data


def advise(pack, lines):
    """5.1 的四样提醒，加上样板块占得太多。"""
    if lines.heavy():
        pack.project.remind(lines.heavy())
    same = {}
    for a, b in lines.pairs():
        for kind, what in lines.shared(a, b):
            same.setdefault(f"{kind} {what}", {}).update({a: 1, b: 1})
    if same:
        worst = sorted(same.items(), key=lambda x: -len(x[1]))
        pack.project.remind(f"有 {len(lines.pairs())} 对块本来能同时做，因为动同一处只能排队：" + "；".join(f"{what}（{'、'.join(us)}）" for what, us in worst[:10]) + (f"……共 {len(worst)} 处" if worst[10:] else "")
                            + "。文件拆成一块一个，由公共部分自动收集；一张表归一块写，别的块改它只调那块交来的函数，各写一条从那块来的 code 交接，这样写同一张表就不算撞；谁都往里加的表，上一行写 -- append: 谁在写")
    order, data = across(pack, lines)
    if order:
        pack.project.remind(f"跨块的依赖，没看出用了对方什么，多半只是先后顺序：{listed(f'{t} 依赖 {d}' for t, d in order)}。没用到就去掉 depends；用到了就在 handoffs 里写清楚")
    if data:
        pack.project.remind("跨块的依赖，只看出用了对方写的表：" + listed(f"{t} 依赖 {d}（{'、'.join(tables)}）" for t, d, tables in data) + "。只是读它写进库的东西，就去掉 depends，写一条 kind 是 data 的交接，两块可以同时做")
    pack.project.remind(f"排班：{len(lines.home)} 张卡，最长一串 {lines.longest()}。试算做完要多久（一条行为算一份）：{lines.trial()}。{lines.why}" + ("" if lines.count > 1 or not lines.links() else "。拖住的是：" + "；".join(lines.links()[:10])) + "。全文看 show lines")
