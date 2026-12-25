"""施工排班。临时替身：接口和真的一样，算得很粗；真的由另一路交，合的时候整份换掉。"""
from __future__ import annotations

import re


class Lines:
    def __init__(self, package):
        self.package, self.cards = package, package.tasks()
        self.units = {u["id"]: u for _, u in package.units()}
        self.home = {t: u for u, unit in self.units.items() for t in unit["tasks"]}
        self.first = [u for u in list(self.units)[:2]]  # S-0 和样板块
        self.count = package.json("plan.json").get("lines") or 4

    def tasks(self, unit):
        return [self.cards[t] for t in self.units[unit]["tasks"] if t in self.cards]

    def waits(self, unit):
        data = {(h["from"], h["to"]) for h in self.package.handoffs() if h.get("kind") == "data"}
        needs = {self.home.get(d) for c in self.tasks(unit) for d in c["depends"] if (d, c["id"]) not in data}
        return {u for u in needs if u and u != unit and u not in self.first}

    def borrows(self, unit):
        rows = [(self.home.get(h["from"]), self.home.get(h["to"])) for h in self.package.handoffs() if h.get("kind") == "data"]
        return {a for a, b in rows if b == unit and a and a != unit}

    def files(self, unit):
        return {f for c in self.tasks(unit) for f in c["files"]}

    def clash(self, a, b):
        def fixed(pattern):
            return re.split(r"[*?{]", pattern)[0]
        for x in sorted(self.files(a)):
            for y in sorted(self.files(b)):
                one, two = fixed(x), fixed(y)
                if x == y or (x != one and two.startswith(one)) or (y != two and one.startswith(two)):
                    return f"都要动 {x}"
        return ""

    def startable(self, merged, opened):
        can, why = [], {}
        for unit in self.units:
            if unit in merged or unit in opened:
                continue
            left = [u for u in self.first if u not in merged and u != unit] or sorted(self.waits(unit) - set(merged))
            hit = next((f"{o}：{self.clash(unit, o)}" for o in sorted(opened) if self.clash(unit, o)), "")
            if left:
                why[unit] = "等 " + "、".join(left) + " 合进来"
            elif hit:
                why[unit] = "不能和开着的 " + hit
            elif len(opened) >= self.count:
                why[unit] = f"最多同时 {self.count} 路"
            else:
                can.append(unit)
        return can, why

    def sheet(self, unit):
        return f"# {unit}「{self.units[unit].get('title', '')}」派工单\n\n- 卡：{'、'.join(self.units[unit]['tasks'])}\n- 只许动：{'、'.join(sorted(self.files(unit)))}\n"
