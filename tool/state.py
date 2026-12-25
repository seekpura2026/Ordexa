"""从日志算出进度，说出下一步。不另存状态。"""
from __future__ import annotations

import json
import os
import re
import shlex
from collections import OrderedDict

import modules
import score
from base import TOOL, Refuse, sha
from lines import of as lines_of_plan
from plan import GUIDES, LAUNCH, STEPS, Package, changed_files
from surfaces import NOD


HELPERS = ("expectNoA11yViolations", "checkState")   # 页面助手导出的名字
WORK = ("red", "green", "proof", "refactor", "done", "reopen")


class Task:
    def __init__(self, ident, card):
        self.id, self.card = ident, card
        self.behaviors = OrderedDict((b, "none") for b in card["behaviors"])  # none → red → green
        self.refactor = None      # 最近一次整理成功的那条日志；关卡引用它的浏览器结果
        self.closed = False
        self.done_n = 0
        self.done_commit = ""     # 上次关上时的提交
        self.base = None          # 开始（重开算重新开始）那一刻最近一次 done 的提交；还没开始是 None
        self.reopened = ""        # 为什么重开；还没有新的红灯时非空
        self.tidy = ""            # 重开只为改写法：不用新的红灯
        self.last = {}            # 最近动它的那条日志
        self.borrowed = OrderedDict()   # 借来的红灯：别的卡的行为 → red、green；关上就还了

    def all(self):
        return [*self.behaviors, *self.borrowed]

    def pending(self, *states):
        return [b for b, s in [*self.behaviors.items(), *self.borrowed.items()] if s in states]


def passed(result):
    """这一份评审过没过，照内容算，不看写的那个字：没有 must，也没有没试成的。旧日志里只有建议也记成 changes 的，同样算过。"""
    return not result["must"] and not result.get("not_tried")


class State:
    def __init__(self, project, events=None):
        self.project, self.package = project, Package(project)
        self.events = project.events() if events is None else events
        self.tasks = {t: Task(t, c) for t, c in self.package.tasks().items()}
        # 改包改到一半时，计划里可能有还没写的卡，先不看它们
        self.plan = [{**s, "units": [{**u, "tasks": [t for t in u["tasks"] if t in self.tasks]} for u in s["units"]]} for s in self.package.plan()]
        self.starts = {s["id"]: s for s in self.plan}
        self.units = {u["id"]: u for s in self.plan for u in s["units"]}
        self.home = {t: u for u, unit in self.units.items() for t in unit["tasks"]}
        self.owner = {b: t for t, task in self.tasks.items() for b in task.behaviors}
        self.givers = self.find_givers()   # 接头测试：{行为: 它要对方哪几张卡做好了才过得了}
        self.joints = {b: list(dict.fromkeys(self.home[t] for t in cards)) for b, cards in self.givers.items()}   # 同上，说到块
        self.closes, self.reviews, self.change = {}, {}, None
        self.covered, self.looked = {}, {}   # 每块业务第一次、最近一次由哪次评审看：那条 review-asked 日志
        self.seen = set()         # (块, 哪一路)：这一路从头看过这块
        self.table = {u: self.package.reviewers(u) for u in self.units}
        self.asked, self.answered = {}, {}   # (对象, 角色) 最近一次请求、最近一次结果
        self.suggestions = []     # 评审里不拦的建议
        self.scores = {}          # 每页最近一次打的分，两路取低的
        self.accepted = {}        # 整个项目每个测试文件认可的内容：最近一次 red、proof、done 看到的
        self.failed_once = {}    # 有过成功的 red 或 proof 的行为：{编号: [每次成功的 red 的记录]}，只有过 proof 的是空的
        self.where = {}           # 每条行为的测试写在哪几个文件里
        self.exam = self.verify = self.rehearse = None
        self.changed_n = 0        # 最近一次改完包
        self.steps, self.packed = set(), None
        self.tried = False        # 样板块收口以后，部署演练过了一次
        self.last_done = None     # 最近一次关上卡的提交；合进来一路，就是合好的那个提交
        self.opened = {}          # 开着的路：{块: 主线上 line 那条日志}
        self.theirs = ""          # 在一路里最近一次合进来的主线提交
        for event in self.events:
            self.apply(event)

    def find_givers(self):
        """只要对方数据的交接（kind: data）里写的行为。S-0 和样板块人人都等，不会缺。"""
        alone, out = {u["id"] for u in (self.plan[0]["units"] if self.plan else [])} | {self.package.sample()}, {}
        for h in self.package.handoffs():
            ends = [self.home.get(h[end]) for end in ("from", "to")]
            if h.get("kind") == "data" and all(ends) and ends[0] != ends[1] and not alone & set(ends):
                for b in h["behaviors"]:
                    out.setdefault(b, []).extend(h[end] for end, u in zip(("from", "to"), ends) if u != self.home.get(self.owner.get(b)) and h[end] not in out[b])
        return out

    def green(self, behavior):
        """它的测试现在应该是过的：做成过，意思也没改过。卡重开着也算。"""
        owner = self.tasks.get(self.owner.get(behavior))
        return bool(owner) and owner.behaviors[behavior] == "green"

    def waits(self, behavior, me=""):
        """这条接头测试还在等哪几块；不是接头测试，或者对方那几张卡都关着，就是空的。对方重开着，也要等。
        me：正要借它当红灯的卡，由它来接上，不算在等。"""
        if self.green(behavior):
            return []
        return list(dict.fromkeys(self.home[t] for t in self.givers.get(behavior, ())
                                  if t != me and not self.tasks[t].closed and behavior not in self.tasks[t].borrowed))

    def loose(self, behavior):
        """接头测试两边有一边还没做好（没做、重开着），现在红着是对的。做成过的，就一直要过。"""
        return behavior in self.givers and not self.green(behavior) and (bool(self.waits(behavior)) or not self.tasks[self.owner[behavior]].closed)

    def guarded(self):
        """有人守着的行为：测试先失败过，意思也没改过。它的卡关着还是重开着都一样，少一行、改松一行都要有个说法。"""
        return {b for t in self.tasks.values() for b, s in t.behaviors.items() if s != "none"}

    def unclosed(self):
        """重开过、又都关上了，还没再收口的块。"""
        return [u for u, unit in self.units.items() if u in self.closes and all(self.tasks[t].closed for t in unit["tasks"]) and not self.unit_closed(unit)]

    def sample_left(self):
        """样板块收口了，可还差什么才算清完；清完了是空的。没清完不开路：后面都照它抄。"""
        sample = self.package.sample()
        if sample in self.unclosed():
            return "重开过，还没再收口"
        got = self.review_state(sample, "") if sample in self.closes and self.alone(sample) else "pass"  # 旧的日志里，它跟着阶段末评过
        if got != "pass":
            return {"none": "还没评审", "waiting": "在等评审", "again": "改过了，要再评一轮"}.get(got, "的评审还有要改的")
        return "" if self.tried or sample not in self.closes else "还没做第一次部署演练"

    def due(self, idents):
        """现在就该过的：去掉还在等对方的接头测试。"""
        return [b for b in idents if not self.waits(b)]

    def apply(self, e):
        name, task = e["event"], self.tasks.get(e.get("task"))
        if name in ("review-asked", "review"):
            self.apply_review(e)
            return
        if not e.get("ok"):
            return
        if name in ("done", "close", "merge", "verify"):  # 等着的接头测试，别的命令跑到它过了，也算过
            for b, got in (e.get("behaviors") or {}).items():
                owner = self.tasks.get(self.owner.get(b))
                if got == "passed" and owner and owner.closed and owner.behaviors[b] == "red":
                    owner.behaviors[b] = "green"
        if name in WORK and task:
            task.last = e
            if name in ("red", "proof", "done"):
                self.accepted = {**({} if name == "done" else self.accepted), **e["files"]}
                self.where.update(e["tests"])
            if name in ("red", "proof"):
                if not set(e["behaviors"]) <= set(e.get("waiting") or ()):  # 在等对方的接头测试本来就红着，不算重现了问题
                    task.reopened = task.tidy = ""
                task.base = e.get("start", self.last_done or "") if task.base is None else task.base
                for b in e["behaviors"]:
                    if b not in (e.get("borrowed") or []):
                        self.failed_once.setdefault(b, []).extend([e] if name == "red" else [])
            if name in ("red", "green", "proof"):
                for b in e.get("behaviors") or {}:
                    if b in task.behaviors:
                        task.behaviors[b] = "red" if name == "red" else "green"
                    elif b in self.owner and b in (e.get("borrowed") or task.borrowed):  # 后来被改包删掉的，不用再借
                        task.borrowed[b] = "red" if name == "red" else "green"
                task.refactor = None
            elif name == "refactor":
                task.refactor = e
            elif name == "done":
                task.closed, task.done_n, task.done_commit, task.tidy = True, e["n"], e["commit"], ""
                task.borrowed.clear()
                self.last_done = e["commit"]
            else:
                self.reopen(task, "" if e.get("tidy") else e["why"])
                task.tidy = e["why"] if e.get("tidy") else ""
        elif name == "close":
            self.closes[e["what"]] = e
        elif name == "line":
            self.opened[e["what"]] = e
        elif name == "merge":  # 合好的代码从安装开始全跑过：这块收口了，全部测试文件认可的都是这时的样子
            self.closes[e["what"]], self.last_done, self.accepted = e, e["commit"], e["files"]
            self.where.update(e["tests"])
            self.opened.pop(e["what"], None)
        elif name == "synced":  # 这一路把主线合进来：别人的测试认可主线的；主线改过包的，对这一路的卡在这里生效
            self.theirs, self.accepted = e["main"], e["files"]
            self.where.update(e["tests"])
            self.meaning_changed(e)
        elif name == "exam":
            self.exam = e
        elif name == "verify":
            self.verify = e
        elif name == "rehearse":
            self.rehearse = e
            self.tried = self.tried or self.package.sample() in self.closes
        elif name == "change-begin":
            self.change = e
        elif name == "change-end":
            self.change, self.changed_n = None, e["n"]
            self.meaning_changed(e)
        elif name == "check":
            self.steps.add(e["step"])
        elif name == "pack":
            self.packed = e

    def meaning_changed(self, e):
        """改了包：意思变了的行为从头来，已关的卡重开。"""
        for b in e.get("behaviors") or []:  # 意思改了，以前那次失败说的是旧的意思
            self.failed_once.pop(b, None)
        for t in e.get("reopened") or []:
            if t in self.tasks:
                self.reopen(self.tasks[t], "")
        for b in e.get("behaviors") or []:
            for t in self.tasks.values():
                if b in t.behaviors:
                    t.behaviors[b] = "none"
                    t.refactor = None
                t.borrowed.pop(b, None)

    def reopen(self, task, why):
        task.closed, task.refactor, task.reopened, task.base = False, None, why, None
        task.borrowed.clear()

    def apply_review(self, e):
        """每个对象只看最近一轮。"""
        subject = e["task"]
        if e["event"] == "review-asked":
            for role in e["roles"]:
                self.asked[subject, role] = e
            if e.get("ruling") and subject in self.reviews:
                self.reviews[subject]["ruling"][e["ruling"]] = e
            else:
                self.reviews[subject] = {"round": e["round"], "asked": e, "results": {}, "ruling": {}}
                for unit in e.get("units") or []:
                    self.covered.setdefault(unit, e)
                    self.looked[unit] = e
                self.seen |= {(unit, role) for role, units in (e.get("new") or {}).items() for unit in units}
        elif e.get("verdict") and subject in self.reviews:
            self.reviews[subject]["results"][e["role"]] = self.answered[subject, e["role"]] = e
            pages = e.get("pages") or {}
            for page, row in pages.items():
                self.scores[page] = score.merge(self.scores.get(page), row, subject, e["round"], e["role"], e.get("ruling"))
            self.suggestions = [x for x in self.suggestions if x.get("page") not in pages]  # 重新打过的，旧账不算了
            self.suggestions += [{**x, "from": f"{subject} 第 {e['round']} 轮 {e['role']}"} for x in e.get("should") or []]

    # ---- 判断 ----
    def review_state(self, subject, tree):
        """none / waiting / changes / again / pass。again：要改的改过了，该再评一轮。

        过了就是过了：后来再改的，由终审一起看。只有终审自己过了以后，代码又变才要再看一次。
        """
        review = self.reviews.get(subject)
        if not review:
            return "none"
        got = self.verdict(review)
        if got == "changes" and (self.touched(subject, review, tree) or self.untried(subject)):
            return "again"
        return "again" if got == "pass" and subject == "audit" and review["asked"]["tree"] != tree else got

    def touched(self, subject, review, tree):
        """拿到结果以后动过没有。START 和单独评的块，要有重开或新加的卡关上了才算，别的看内容变没变。"""
        last = max(review["results"].values(), key=lambda e: e["n"])
        if subject in self.starts or subject in self.units:
            return any(self.tasks[t].done_n > last["n"] for t in self.cards(review["asked"]["units"]))
        return last["seen"] != tree

    def untried(self, subject):
        """没过，只因为有没试成的：没有代码要改，把挡路的解决了就能再送。"""
        bad = [self.reviews[subject]["results"][role] for role in self.failed_roles(subject)]
        return any(r.get("not_tried") for r in bad) and not any(r["must"] for r in bad)

    def verdict(self, review):
        results = review["results"]
        if self.pending(review):
            return "waiting"
        return "pass" if all(passed(results[role]) for role in review["asked"]["roles"]) else "changes"

    def pending(self, review):
        """还没收到结果的那几份请求：[(角色, 请求那条日志)]。请人裁过的，看裁决。"""
        rows = [(role, review["ruling"].get(role) or review["asked"]) for role in review["asked"]["roles"]]
        return [(role, e) for role, e in rows if role not in review["results"] or review["results"][role]["n"] < e["n"]]

    def failed_roles(self, subject):
        review = self.reviews[subject]
        return [role for role in review["asked"]["roles"] if not passed(review["results"][role])]

    def cards(self, units):
        """这几块（编号）的卡。改包以后已经没有了的块不算。"""
        return [t for u in units if u in self.units for t in self.units[u]["tasks"]]

    def unit_ids(self, start):
        return [u["id"] for u in start["units"]]

    def start_of(self, unit):
        return next(s for s in self.plan if any(u["id"] == unit for u in s["units"]))

    def work_of(self, task):
        return [e for e in self.events if e["event"] in WORK and e.get("ok") and e.get("task") == task]

    def evidence(self, kind, cards=None):
        """这几张卡（不写就是全部）的测试自己交代的：{行为: [原话]}，看最近一次真跑的。kind：phone 是替手机答的，speed 是量到的数。"""
        out = {}
        for e in self.events:
            if e.get("ok") and e["event"] in ("refactor", "close", "verify"):
                out.update({b: (e.get(kind) or {}).get(b) for b in e.get("behaviors") or {}})
        return {b: said for b, said in out.items() if said and b in self.owner and (cards is None or self.owner[b] in cards)}

    # ---- 哪块由哪次评审看 ----
    def with_skeleton(self, units):
        """S-0 不单独评，算在样板块头上；没有样板块评过它，就跟第一个送评审的一起看。"""
        first = [u["id"] for u in self.plan[0]["units"]]
        return [*(first if self.package.sample() in units or not set(first) <= set(self.covered) else []), *(u for u in units if u not in first)]

    def alone(self, unit):
        """收口就评的块。阶段末或终审已经看过的、终审开始以后才加的，不再单独评。"""
        return unit in self.reviews or ("now" in self.table[unit].values() and unit not in self.covered and "audit" not in self.reviews)

    def unseen(self, units):
        """照表该派、可还没有从头看过的：{哪一路: [块]}。"""
        rows = {}
        for unit in units:
            for role in self.package.wanted(self.cards([unit])):
                if (unit, role) not in self.seen:
                    rows.setdefault(role, []).append(unit)
        return rows

    def changed(self, unit):
        """评过以后又动过它的卡。"""
        return unit in self.looked and any(e["n"] > self.looked[unit]["n"] for t in self.cards([unit]) for e in self.work_of(t))

    def stage(self, start):
        """阶段末这一次：(看哪几块, {哪一路: 要从头看的块})。空的就是没有要看的了。

        没评过的照表派；评过的只看评过以后又改的；product 把整个 START 的旅程走一遍，整个 START 只有一块、它刚走过又没改，就不用再走。"""
        units = [u["id"] for u in start["units"]]
        scope = self.with_skeleton(units)
        roles, late = self.unseen(scope), [u for u in scope if self.changed(u)]
        if late:
            roles.setdefault("engineering", [])
        if any("product" in self.table[u] for u in units) and (units[1:] or late):
            roles.setdefault("product", [])
        return scope, roles

    def reviewed_alone(self, start):
        """第一个跟着样板块评，最后一个由终审评；终审开始以后加的也由终审看。每块都评过、又没改的，也不用再评。"""
        return start is not self.plan[0] and start is not self.plan[-1] and "audit" not in self.reviews and (start["id"] in self.reviews or bool(self.stage(start)[1]))

    def unit_closed(self, unit):
        """卡都关着，而且最后一张关上以后收过口。重开过的要再收口一次：done 只跑这一块，带坏了别的块要在那里看到。"""
        tasks = [self.tasks[t] for t in unit["tasks"]]
        return unit["id"] in self.closes and all(t.closed and t.done_n < self.closes[unit["id"]]["n"] for t in tasks)

    def start_closed(self, start):
        return start["id"] in self.closes and all(self.unit_closed(u) for u in start["units"])

    def all_closed(self):
        return all(self.start_closed(s) for s in self.plan)

    def current(self, event, tree):
        """verify、rehearse 的结果还算不算数：代码没变，而且在最后一次收口和改包之后。"""
        last = max([e["n"] for e in self.closes.values()] + [self.changed_n])
        return bool(event) and event["tree"] == tree and event["n"] > last

    def previous_start(self, tree):
        """演练升级用的上一版：最后一个 START 前面的，从最近往前找，第一个代码和现在不同的。返回 {what, name, commit}。

        送评审时的提交也算：等评审时后面的卡可能都做完了，收口时的代码就和现在一样；送评审时那几块都收口了，代码是能跑的。
        """
        before = [s["id"] for s in self.plan[:-1]]
        rows = [(e["n"], e["what"], "收口时的提交", e["commit"]) for e in self.closes.values()]
        rows += [(e["n"], e["task"], f"第 {e['round']} 轮送评审时的提交", e["commit"]) for e in self.events if e["event"] == "review-asked" and not e.get("ruling")]
        before += [u["id"] for s in self.plan[:-1] for u in s["units"] if u["id"] in self.reviews]  # 单独评的块
        rows = sorted((r for r in rows if r[1] in before and (r[1] in self.starts or r[2] != "收口时的提交")), reverse=True)
        return next(({"what": what, "name": f"{what} {when}", "commit": commit} for _, what, when, commit in rows if self.project.tree(commit) != tree), None)

    def exam_key(self):
        """考试考的是哪几层、哪几种尺寸：变了就要再考。旧包没有尺寸，和以前一样。"""
        sizes = {n: self.package.sizes_for(n) for n in self.package.layers()} if self.package.has_surfaces() else {}
        return json.dumps(self.package.layers(), sort_keys=True) + (json.dumps(sizes, sort_keys=True) if sizes else "")

    def exam_ok(self):
        return bool(self.exam) and self.exam.get("layers") == self.exam_key()

    def helpers_with(self, name):
        """测试目录里导出 name 的文件。"""
        from review import is_test
        exports = re.compile(rf"\bexport\s+(?:async\s+)?(?:function|const|let|var)\s+{name}\b|\bexport\s*\{{[^}}]*\b{name}\b[^}}]*\}}")
        return [f for f in self.project.files() if re.search(r"\.[cm]?[jt]sx?$", f) and not f.startswith(("package/", "construction/")) and is_test(self, f)
                and exports.search((self.project.root / f).read_text(encoding="utf-8", errors="replace"))]

    def has_pages(self):
        """有页面，也有浏览器的测试：页面助手只在这时候要。"""
        return bool(self.package.browser_pages()) and any(x["kind"] == "playwright" for x in self.package.layers().values())

    def helpers(self):
        """页面助手的指纹：导出那两个名字的文件，和它们一路用相对路径引进来的。"""
        todo, out = [f for n in HELPERS for f in self.helpers_with(n)] if self.has_pages() else [], {}
        while todo:
            name = todo.pop()
            if name not in out:
                data = (self.project.root / name).read_bytes()
                out[name] = sha(data)
                todo += imported(self.project.root, name, data.decode("utf-8", "replace"))
        return out

    def turners(self):
        """JUnit 层里自己写的那几份的指纹：run 命令里点名的仓库文件（转报告的脚本），和四个小测试。git 忽略的不算：那是每次跑出来的。旧包不看。"""
        layers = self.package.layers().values() if self.package.has_surfaces() else ()
        out, root, kept = {}, self.project.root, {*self.project.files()} if layers else ()
        for layer in layers:
            if layer["kind"] == "junit":
                try:
                    words = shlex.split(layer["run"])
                except ValueError:
                    words = layer["run"].split()
                names = [layer.get("exam", ""), *(os.path.normpath(os.path.join(layer.get("in", ""), w)) for w in words)]
                out.update({n: sha((root / n).read_bytes()) for n in names if n in kept and not n.startswith("package/")})
        return out

    def examined(self):
        """考测试工具时考的是哪几份文件。"""
        return {**self.helpers(), **self.turners()}

    def helpers_changed(self):
        """考过以后改过、多出来、不见了的。改松了的助手、转报告的脚本什么都放过，所以要再考。"""
        old, new = self.exam.get("helpers") or {}, self.examined()
        return sorted(f for f in {*old, *new} if old.get(f) != new.get(f))

    def loose_said(self, loose):
        return ("转报告的脚本、小测试" if {*loose} & {*self.turners()} else "页面助手") + "改过了"

    def begun(self, units=None, but=()):
        """手上做到一半的卡：(start, unit, task)。重开了还没动手的不算。units：只看这几块；but：不看这几块。"""
        rows = [(s, u, self.tasks[t]) for s in self.plan for u in s["units"] if (units is None or u["id"] in units) and u["id"] not in but for t in u["tasks"]]
        rows = [r for r in rows if not r[2].closed and r[2].last.get("event") in ("red", "green", "proof", "refactor")]
        return max(rows, key=lambda r: r[2].last["n"], default=None)


def imported(root, name, text):
    """这个文件用相对路径引进来的文件。写法照 TypeScript：可以不写后缀，写 .js 也可能是 .ts，目录就是里面的 index。"""
    out = []
    for path in re.findall(r"""(?:\bfrom|\bimport|\brequire)\s*\(?\s*['"`](\.{1,2}(?:/[^'"`\n]*)?)['"`]""", text):
        base = os.path.normpath(os.path.join(os.path.dirname(name), path)).replace(os.sep, "/")
        ends = [f"{a}{b}" for a in ("", "/index") for b in (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs", ".json")]
        maybe = [base, *(base + e for e in ends), *([re.sub(r"js(x?)$", r"ts\1", base)] if re.search(r"\.[cm]?jsx?$", base) else [])]
        found = next((f for f in maybe if not f.startswith("../") and (root / f).is_file()), "")
        out += [found] if found else []
    return out


# ---- 包被悄悄改了，怎么还原 ----

def package_commit(project):
    """清单上一次写进提交的那一刻，包和清单是一致的。"""
    return project.git("log", "-1", "--format=%H", "--", "package/MANIFEST.json").text.strip()


def way_back(project):
    """还原 package/ 的命令：多出来的文件一起去掉；已经提交过的改动，还原后再提交一次。"""
    good = package_commit(project)
    command = f"git restore --source={good[:12]} --staged --worktree -- package"
    if project.git("ls-files", "-o", "--", "package").text.strip():
        command += " && git clean -fdxq -- package"
    if project.git("diff", "--quiet", good, "HEAD", "--", "package", check=False).returncode:
        command += f" && {' '.join(['git', *project.who()])} commit -qm 还原包 -- package"
    return command


# ---- 下一步 ----

def say(now, what, read, run, also=()):
    return f"现在：{now}\n做什么：{what}\n读：{read}\n" + "".join(f"另外：{x}\n" for x in also) + f"做完运行：{run}"


def guide(name, *sections):
    return f"package/guide/{name}.md 的" + "".join(f"“{s}”" for s in sections)


def plan_guide(step, package=None):
    name = "5b-noscreen" if step == 5 and package and package.has_surfaces() and not package.seen_faces() else GUIDES[step]
    return str(TOOL.parent / "guides/plan" / f"{name}.md")


def next_step(project):
    return next_building(project) if project.building else next_planning(project)


def next_planning(project):
    state, cmd = State(project), project.command
    if not project.construction.is_dir():
        return say("还没开始", "建出包的工作目录", "SKILL.md", project.command("init <资料目录>"))
    tree = project.tree() if project.has_repo() else ""
    for step in range(1, 9):
        now, read = f"出包第 {step} 步，共 8 步：{STEPS[step]}", plan_guide(step, state.package)
        if step in modules.PUBLIC and step not in state.steps and modules.big(state.package):
            what, section, ready = modules.turn(state.package, step)
            return say(now, what, f"{modules.GUIDE} 的“{section}”，{read}", cmd(f"check {step}" if ready else "next"))
        if step < 8 and step not in state.steps:
            return say(now, f"写出这一步的文件，写完查漏。查出问题就照着改，再查", read, cmd(f"check {step}"), modules.hint(state.package, step))
        subject = {4: "model", 8: "package"}.get(step)
        got = state.review_state(subject, tree)
        # 需求不多时，模型由成包前的评审一起看
        if not subject or got == "pass" or (subject == "model" and got == "none" and len(state.package.in_scope()) <= modules.MANY and not modules.big(state.package)):
            continue
        if got == "waiting":
            return say(now, "把评审请求各交给一个新会话，等它们写出 RESULT.json：" + "、".join(request_paths(state, subject)), read, cmd(f"review {subject}"))
        if got == "changes":
            return say(now, "照评审的发现改包，再送一轮：" + "、".join(result_paths(state, subject)), read, cmd(f"review {subject}"))
        what = "照发现改过了，再送一轮" if got == "again" else "把 START.md、DECISIONS.md 写完，全部查漏通过后送评审" if step == 8 else "送评审"
        return say(now, what, read, cmd(f"review {subject}"))
    if not state.packed or state.packed["tree"] != tree:
        return say("出包第 8 步，共 8 步：成包", "评审过了，成包", plan_guide(8), cmd("pack"), [f"{NOD}。没有就停在这里等，成不了包"] if state.package.unanswered() else [])
    return say("包已经成了", f"把 {state.packed['zip']} 解压到一个新的空目录，施工从那里开始", "解压出来的 START.md", "在新目录里 python3 package/tool/ordexa.py next")


def request_paths(state, subject):
    return [f"construction/{e['dirs'][role]}/REQUEST.md" for role, e in state.pending(state.reviews[subject])]


def result_paths(state, subject):
    return [f"construction/{r['dir']}/RESULT.json" for r in state.reviews[subject]["results"].values() if not passed(r)]


def came_back(project, state, subject):
    """等着的结果都写出来了，还没收。"""
    return all((project.root / path).with_name("RESULT.json").is_file() for path in request_paths(state, subject))


def next_building(project):
    cmd = project.command
    if not project.has_repo():
        return say("刚拿到包", "把这个目录建成 git 仓库，先提交收到的包", "START.md", project.first_commit())
    if project.line:
        from parallel import landed, main_place, unmerged
        if project.git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode == 0:
            return say(f"{project.line} 正在合主线的新东西，停在冲突里", f"解好它，两边的意思都留下，git add 它们：{'、'.join(unmerged(project)[:8]) or '都 add 过了'}", guide("7-lines", "在一路里"), cmd("line"))
        if landed(project):
            return say(f"{project.line} 已经合进主线了", "这里没有事做了。评审退回来要改的，由主线重开卡、再开这一路，会再把派工单发给你", guide("7-lines", "合进来"), f"cd '{main_place(project)}' && {cmd('next')}")
    state = State(project)
    if state.change:
        return say(f"正在改包：{state.change['why']}", "改 package/ 里的文件，改完收尾；工具会查漏、列出受影响的卡", guide("6-change", "改包"), cmd("change end"))
    changed = changed_files(project.package)
    if changed:
        return say("包被改了，又没有走 change：" + "、".join(changed[:5]), f"真要改就补上原因；不该改就运行 {way_back(project)}",
                   guide("6-change", "改包"), cmd('change begin "为什么"'))
    if not state.exam_ok():
        return say("S-0：先把环境搭起来", "搭工程骨架和测试工具，再让工具考一遍：它会放几个小测试进去，看报告读得对不对",
                   guide("0-setup", "搭骨架", "考测试工具"), cmd("exam"))
    loose = state.helpers_changed()
    if loose:
        return say(state.loose_said(loose) + "：" + "、".join(loose), "再考一次。考过以后改的，查出来的结果不算数；要是嫌它太严改松的，还原它，去改页面", guide("0-setup", "考测试工具"), cmd("exam"))
    if project.line:
        return next_in_line(project, state)
    subjects = [i for s in state.plan for i in (*(u["id"] for u in s["units"]), s["id"]) if i in state.reviews]
    waiting = [i for i in subjects if state.review_state(i, "") == "waiting"]
    back = [i for i in waiting if came_back(project, state, i)]
    also = [f"{i} 在等评审：{'、'.join(request_paths(state, i))}，交回来后运行 {cmd('review ' + i)}" for i in waiting if i not in back]
    from parallel import next_with_lines, open_lines
    begun = state.begun(but=open_lines(project, state))  # 开着的那几块，在它们自己那边做
    if begun:
        back += [i for i in subjects if state.review_state(i, "") == "changes"]
        return next_in_task(project, state, *begun, [f"{i} 的评审交回来了，这张关了就处理" for i in back] + also)
    found = next_with_lines(project, state, back, also)
    if found:
        return found
    for start in state.plan:
        found = "" if state.start_closed(start) else next_in_start(project, state, start, back, also)
        if found:
            return found
    if also:
        return say("等评审", "手上没有别的事了。把评审请求各交给一个新会话，等它们写出 RESULT.json", guide("2-review", "派评审"), cmd(f"review {waiting[0]}"), also)
    return next_after_starts(project, state)


def next_in_line(project, state):
    """在一路里：只看这一块的卡，做完了回主线合。"""
    from parallel import behind, main_place
    ident, why = project.line, behind(project, state)
    if why:
        return say(f"{ident} 这一路还没跟上主线：{why}", "把主线的新东西合进来，工具会记下来，再接着做", guide("7-lines", "在一路里"), project.command("line"))
    begun = state.begun((ident,))
    start, unit = next(((s, u) for s in state.plan for u in s["units"] if u["id"] == ident), (None, None))
    if not unit:
        return say(f"{ident} 这一路", "计划里已经没有这一块了，问主线", "package/plan.json", project.command("status"))
    left = [state.tasks[t] for t in unit["tasks"] if not state.tasks[t].closed]
    if begun:
        return next_in_task(project, state, *begun, ())
    if left:
        free = [t for t in left if all(state.tasks[d].closed for d in t.card["depends"])]
        return next_in_task(project, state, start, unit, (free or left)[0], ())
    return say(f"{ident}「{unit.get('title', '')}」的卡都关了", f"交回主线的会话。主线在 {main_place(project)}，合进去在那里运行", guide("7-lines", "合进来"), project.command(f"merge {ident}"))


def next_in_start(project, state, start, back, also, cards=True):
    """这个 START 现在能做的一件事。在等评审、或者轮到最后的全量了，就返回空。cards：没关的卡在主线上做；开着几路时不在这里做。"""
    cmd, ident, wait = project.command, start["id"], False
    for unit in start["units"]:
        left = [state.tasks[t] for t in unit["tasks"] if not state.tasks[t].closed]
        if left and not cards:
            wait = True
            continue
        if left:
            free = [t for t in left if all(state.tasks[d].closed for d in t.card["depends"])]
            return next_in_task(project, state, start, unit, (free or left)[0], also)
        if not state.unit_closed(unit):
            again = "重开过的块也要再收口一次" if unit["id"] in state.closes else "收口这块业务"
            return failed_before(project, state, "close", unit["id"], also) \
                or say(f"{ident} › {unit['id']}「{unit.get('title', '')}」的卡都关了", f"{again}：跑全部非浏览器测试，加这块的页面测试和旅程", guide("3-stage", "收口一块业务"), cmd(f"close {unit['id']}"), also)
        if state.alone(unit["id"]):
            got, said = next_review(project, state, unit["id"], f"{ident} › {unit['id']}「{unit.get('title', '')}」收口了，它要马上评", back, also)
            if said:
                return said
            wait = wait or got == "waiting"
        if unit["id"] == state.package.sample() and any(not state.unit_closed(u) for u in state.units.values()):
            if not state.tried:
                return say(f"样板块 {unit['id']} 收口了", "做第一次部署演练：后面都照样板块抄，部署脚本现在就要真的跑通。评审不用等，边等边做", guide("4-release", "部署演练"), cmd("rehearse"), also)
            if wait and lines_of_plan(state.package).count > 1:
                return say(f"样板块 {unit['id']} 在等评审", "这份计划要开几路，后面都照样板块抄：等它的评审没有必须改的了，才开。把评审请求各交给一个新会话，等它们写出 RESULT.json", guide("2-review", "派评审"), cmd(f"review {unit['id']}"), also)
    if start is state.plan[-1] or wait:
        return ""
    now = f"{ident}「{start.get('title', '')}」的每块都收口了"
    got, said = next_review(project, state, ident, now, back, also) if state.reviewed_alone(start) else ("pass", "")
    if got == "pass" and any(state.waits(b) for t in state.cards(state.unit_ids(start)) for b in state.tasks[t].behaviors):
        return ""  # 接头测试还在等别的块，先做那一块
    if got == "pass":
        return failed_before(project, state, "close", ident, also) or say(now, "收口这个阶段：在干净克隆里从安装开始跑全部", guide("3-stage", "收口一个阶段"), cmd(f"close {ident}"), also)
    return said


def next_review(project, state, ident, now, back, also):
    """单独评的块、阶段末的 START，评审走到哪了：(状态, 要做的事)。在等、或者过了，就没有事。"""
    cmd, got = project.command, state.review_state(ident, "")
    if got == "waiting":
        return got, say(f"{ident} 的评审交回来了", "收结果", guide("2-review", "处理发现"), cmd(f"review {ident}"), also) if ident in back else ""
    if got == "pass":
        return got, ""
    if got == "changes":
        return got, say(f"{ident} 的评审要求修改", "先把每条发现归到它那张卡，重开那张卡来改（行为没错、只改写法的，后面加 --tidy）：" + "、".join(result_paths(state, ident))
                        + f"。不同意就把理由写进同一目录的 DISPUTE.md，再运行 review {ident} 请人裁", guide("2-review", "处理发现", "有分歧时"), cmd('reopen T-… "F1 …"'), also)
    if got == "none":
        what = "写出评审请求，备好干净克隆。写完不用等，接着往下做"
    elif state.untried(ident):
        what = f"上一轮有没试成的，原因在 {'、'.join(result_paths(state, ident))}：先把挡路的解决了，再写出第 {state.reviews[ident]['round'] + 1} 轮评审请求"
    else:
        what = f"要改的改过了，写出第 {state.reviews[ident]['round'] + 1} 轮评审请求，只核对上一轮的 must"
    return got, say(now, what, guide("2-review", "派评审"), cmd(f"review {ident}"), also)


def failed_before(project, state, command, what, also):
    """上次收口、全量没过，之后还没有动过卡：说清为什么没过，下一步重开哪张卡。没有这回事就是空的。"""
    last = next((e for e in reversed(state.events) if e["event"] == command and (not what or what in (e.get("task"), e.get("what")))), None)
    if not last or last.get("ok") or any(e["n"] > last["n"] for e in state.events if e.get("ok") and e["event"] in (*WORK, "change-end")):
        return ""
    why, run = "；".join(last.get("why") or [])[:300], project.command(f"{command} {what}".strip())
    now, (reds, plain) = f"{what or '最后的全量'} 上次没过：{why}", red_ones(last.get("why") or [])
    if not reds and not plain:
        return say(now, "照上面说的解决了，再运行一次", guide("3-stage", "收口一块业务") if what else guide("4-release", "最后的全量"), run, also)
    task = latest_done(state, what)
    return say(now, repair(project, task, reds) + f"。跟代码没关系（比如 Docker 没开）的，修好了再运行 {run}",
               guide("6-change", "重开一张卡"), project.command(f"reopen {task} \"带坏了 {'、'.join(reds)}\"" if reds else f'reopen {task} "带坏了没有编号的老测试" --tidy'), also)


def red_ones(why):
    """没过的原因里：(红了的行为, 有没有没编号的老测试红了)。"""
    others = [r.split("别的测试红了：", 1)[1] for r in why if "别的测试红了：" in r]
    named = [re.match(r"[^：]+：(?:接头没接上：)?(B-\d{2,}) (?!报告里找不到|被跳过)", r) for r in why]
    found = [m.group(1) for m in named if m] + [b for r in others for b in re.findall(r"(?<![A-Za-z0-9-])B-\d{2,}", r)]
    return list(dict.fromkeys(found))[:5], any(not re.search(r"B-\d{2,}", r) for r in others)


def latest_done(state, what=""):
    """最可能带坏它的卡：最近关上的；收口一块时先看这一块的。"""
    mine = state.cards([what]) if what in state.units else state.cards(state.unit_ids(state.starts[what])) if what in state.starts else list(state.tasks)
    return max([t for t in mine if state.tasks[t].done_n] or list(state.tasks), key=lambda t: state.tasks[t].done_n)


def repair(project, task, reds):
    """红了怎么修：重开带坏它的卡，拿红的那条当红灯。task：最可能是哪张。"""
    who = f"重开带坏它的那张卡（最近关的是 {task}），不要直接改代码" if task else "重开自己的那张卡，不要直接改代码"
    ident = task or "T-…"
    if not reds:
        return f"{who}。红的是没有编号的老测试，借不来当红灯：{project.command(f'reopen {ident} …')} 后面加 --tidy，改好代码，再 refactor、done"
    return f"{who}，用 {project.command(f'red {ident} {reds[0]}')} 拿它当红灯，测试不改，改到通过"


def red_again(task):
    """叫人对这张卡运行 red。都先失败过了，要写上重做哪一条。"""
    return f"red {task.id}" + ("" if task.pending("none") else f" {next(iter(task.behaviors))}" if len(task.behaviors) == 1 else " B-…")


def next_after_starts(project, state):
    """所有的卡都关了，前面的 START 也都收口了。"""
    cmd, tree = project.command, project.tree()
    audit = state.review_state("audit", tree)
    if audit == "changes":
        return say("终审查出了问题", f"原来某张卡的毛病，重开那张卡来改；清单里没有的行为，先运行 {cmd('change begin')} \"终审的发现\"，加进最相关的卡；真是一块新东西才开新卡。结果在：" + "、".join(result_paths(state, "audit")),
                   guide("5-audit", "处理终审的发现"), cmd('reopen T-… "F1 …"'))
    if not state.all_closed() or not state.current(state.verify, tree):
        count, owed = len([x for x in state.suggestions if not x.get("page")]), score.booked_line(state)
        also = [f"评审留下 {count} 条建议（{cmd('status')} 里有清单）：值得改的现在一次改完，其余写进 README 的“已知问题”"] if count else []
        also += [f"这几页修了两轮还有低于 3 分的，记着账：{owed}。现在一次清完，怎么改在 {cmd('status')} 里"] if owed else []
        return failed_before(project, state, "verify", "", also) or say("所有的卡都关了", "最后的全量：干净克隆里安装、检查、构建、跑全部测试", guide("4-release", "最后的全量"), cmd("verify"), also)
    if not state.current(state.rehearse, tree):
        return say("最后的全量过了", "演练部署：全新安装、重启、备份恢复、升级、回滚", guide("4-release", "部署演练"), cmd("rehearse"))
    if audit == "waiting":
        return say("等终审", "把每份请求各交给一个新会话，可以同时跑，等它们写出 RESULT.json：" + "、".join(request_paths(state, "audit")), guide("5-audit", "派终审"), cmd("audit"))
    if audit == "pass":
        owed = score.booked_line(state)
        phone = state.evidence("phone")
        return say("全部完成" + (f"。有 {len(phone)} 条测试是替手机答的，不是手机真答的：{'、'.join(phone)}" if phone else "") + "".join(f"。没跑：{x}" for x in state.package.not_run()), "写交付说明，把 construction/PROGRESS.md 和它一起交出去" + ("，没跑的一条一条写进去" if state.package.not_run() else ""), guide("4-release", "交付说明"), cmd("status"),
                   [f"这几页还有低于 3 分的，没清的写进 README 的“已知问题”：{owed}"] if owed else [])
    return say("部署演练过了", "写出终审请求", guide("5-audit", "派终审"), cmd("audit"))


def next_in_task(project, state, start, unit, task, also):
    cmd, card = project.command, f"package/tasks/{task.id}.md，{project.command(f'show {task.id}')} 打印的内容"
    behaviors = state.package.behaviors()

    def at(step):
        return f"{start['id']} › {unit['id']} › {task.id}「{task.card['title']}」 第 {step} 步，共 4 步"

    red, none, waits = state.due(task.pending("red")), task.pending("none"), [b for b in task.pending("red") if state.waits(b)]
    if waits:
        also = [*also, f"接头测试 {waits_line(state, waits)}：对方没合进来以前不催它"]
    if red and task.reopened:  # 重开以前就红着的接头测试，对方到了：先看着它失败一次，才算有了能重现的测试
        return say(at(1), f"{task.id} 重开了：{task.reopened}。{'、'.join(red)} 等的对方到了，先拿它当红灯，测试不改。它一上来就过，说明毛病不在这里：加强能重现它的那条行为的测试，改成 red 那一条",
                   f"{card}，" + guide("6-change", "重开一张卡"), cmd(f"red {task.id} {' '.join(red)}"), also)
    if red:
        return say(at(2), f"写业务代码，让 {'、'.join(red)} 通过。测试文件不要再动", f"{card}，" + guide("1-task", "再通过"), cmd(f"green {task.id}"), also)
    if none:
        sections = ["开始一张卡", "先失败"] if len(none) == len(task.behaviors) else ["先失败"]
        if any(behaviors[b].get("page") for b in none):
            sections.append("页面的测试")
        for b in none:
            if state.joints.get(b):
                also = [*also, f"{b} 是接头测试：走 {'、'.join(state.joints[b])} 真的入口做出数据，不许拿样例顶" + ("。它还没合进来，现在失败是对的" if state.waits(b) else "")]
        first = "先写测试，标题里带编号，看到它们因为断言失败：" + "、".join(f"{b} {behaviors[b]['title']}" for b in none)
        return say(at(1), first + "。可以一次做几条，命令后面写上编号", f"{card}，" + guide("1-task", *sections), cmd(f"red {task.id}"), also)
    if task.reopened:
        return say(at(1), f"{task.id} 重开了：{task.reopened}。先要有一条能重现它的失败测试：已有这条行为，就用同一个编号加强测试；别的卡的测试现在红着，直接写它的编号，借来当红灯，测试不改；都没有，先 {'在交回的话里写清楚，由主线' if project.line else cmd('change begin')} 加一条行为。红的是没有编号的老测试，或者只改写法，再运行一次 reopen，后面加 --tidy",
                   f"{card}，" + guide("6-change", "重开一张卡"), cmd(f"red {task.id} B-…"), also)
    if not task.refactor or task.refactor["tree"] != project.tree():
        if task.tidy:
            what, read = f"{task.id} 重开了，只改写法：{task.tidy}。行为和测试都不动", guide("6-change", "重开一张卡")
        else:
            what, read = "整理刚写的代码，行为不变；真没什么可整理就加 --none \"理由\"", guide("1-task", "整理")
        return say(at(3), what, f"{card}，{read}", cmd(f"refactor {task.id}"), also)
    return say(at(4), "关卡：在当前提交上再跑一遍该跑的测试", f"{card}，" + guide("1-task", "关卡"), cmd(f"done {task.id}"), also)


# ---- 进度 ----

def waits_line(state, idents, me=""):
    return "、".join(f"{b} 等 {'、'.join(state.waits(b, me))}" for b in idents)


def totals(project, state):
    """负责人只看这一行就知道到哪了。"""
    from parallel import open_lines
    done = {b for t in state.tasks.values() if t.closed for b, s in t.behaviors.items() if s == "green"}
    needs = {r["id"]: [b["id"] for b in state.package.behaviors().values() if r["id"] in (b.get("requirements") or [])] for r in state.package.in_scope()}
    opened = open_lines(project, state)
    waits = [f"{'、'.join(opened)} 写完"] if opened else []
    waits += [f"{s} 的评审（{'、'.join(role for role, _ in state.pending(r))}）" for s, r in state.reviews.items() if state.pending(r)]
    asked = [d["id"] for d in state.package.decisions(need=False) if d.get("ask") and not d.get("answer")]
    waits += [f"负责人答复 {len(asked)} 条"] if asked else []
    seams = [b for t in state.tasks.values() if t.closed for b in t.pending("red") if state.waits(b)]
    waits += [f"接头测试 {waits_line(state, seams)}"] if seams else []
    return (f"**{project.line + ' 这一路里：' if project.line else ''}卡关了 {len([t for t in state.tasks.values() if t.closed])}/{len(state.tasks)} 张"
            f"，需求做到 {len([r for r, found in needs.items() if found and done.issuperset(found)])}/{len(needs)} 条"
            f"，开着 {len(opened)} 路，合进 {len([u for u in state.units.values() if state.unit_closed(u)])}/{len(state.units)} 块。在等：{'；'.join(waits) or '没有'}。**")

REVIEW_WORDS = {"none": "还没评审", "waiting": "等结果", "changes": "要求修改", "pass": "通过", "again": "改过了，要再评一轮"}


def reviewed_line(state, start, tree):
    """这个 START 的每块由哪次评审第一次看过，现在怎么样；阶段末那一次另外说。"""
    rows, units = OrderedDict(), [u["id"] for u in start["units"]]
    for unit in units:
        rows.setdefault(state.covered[unit]["task"] if unit in state.covered else "", []).append(unit)
    if start["id"] in state.reviews:
        rows.setdefault(start["id"], [])
    if list(rows) == [""]:
        return []
    out = []
    for subject, mine in rows.items():
        who = "、".join(mine) + " " if mine and len(mine) < len(units) else ""
        if not subject:
            out.append(f"{who}还没评审")
            continue
        first, now = state.covered[mine[0]]["round"] if mine else 1, state.reviews[subject]["round"]
        out.append(f"{who}由 {subject} 第 {first} 轮评审看，" + (f"现在是第 {now} 轮，" if now > first else "") + REVIEW_WORDS[state.review_state(subject, tree)])
    return out


def axe_line(axe):
    return f"axe 扫了 {axe['pages']} 页 {axe['states']} 个状态，违规 0"


def rules_line(rules):
    many = rules.get("widths", 3)  # 几个面的宽度不一样多，就只说每种都查了
    return f"页面规则查了 {rules['pages']} 页 {rules['states']} 个状态，{'一两三四五六七八九'[many - 1] + '种宽度' if 0 < many < 10 else '每种宽度'}，要改的 0，提醒 {rules['notes']} 条"


def progress(project):
    state = State(project)
    lines = ["# 进度", "", *([totals(project, state), ""] if project.building else []), "这一页是工具生成的，不要手改。", "", "```text", next_step(project), "```", ""]
    if project.building:
        tree = project.tree() if project.has_repo() else ""
        for start in state.plan:
            lines.append(f"## {start['id']} {start.get('title', '')}" + ("（已收口）" if state.start_closed(start) else ""))
            lines += ["", "| 块 | 任务 | 行为 | 状态 |", "|---|---|---|---|"]
            for unit in start["units"]:
                for t in unit["tasks"]:
                    task = state.tasks[t]
                    green, total, waits = list(task.behaviors.values()).count("green"), len(task.behaviors), [b for b in task.pending("red") if state.waits(b)]
                    word = "已关" if task.closed else "重开" if task.done_n else "进行中" if green or task.pending("red") else "没开始"
                    lines.append(f"| {unit['id']} | {t} {task.card['title']} | {green}/{total} 通过{'，' + waits_line(state, waits) if waits else ''} | {word} |")
            word = "；".join(reviewed_line(state, start, tree)) or "还没评审"
            lines += ["", f"- 收口了的块：{'、'.join(u['id'] for u in start['units'] if state.unit_closed(u)) or '没有'}", f"- 评审：{word}", ""]
        scanned = [e for e in [*state.closes.values(), state.verify] if e and e.get("axe")]
        if scanned:
            lines.append(f"- {axe_line(max(scanned, key=lambda e: e['n'])['axe'])}")
        checked = [e for e in scanned if e.get("rules")]
        if checked:
            lines.append(f"- {rules_line(max(checked, key=lambda e: e['n'])['rules'])}")
        for title, event in (("最后的全量", state.verify), ("部署演练", state.rehearse)):
            if event:
                lines.append(f"- {title}{'（试演）' if event.get('trial') else ''}：{event['time']}，提交 {event['commit'][:10]}，记录 construction/{event['run']}")
                lines += [f"  - {x}" for x in event.get("notes") or []]
        speed = state.evidence("speed")
        lines += ["", "## 量到的快慢", ""] + [f"- {b} {'；'.join(said)}" for b, said in speed.items()] if speed else []
    else:
        lines += [f"- [{'x' if n in state.steps else ' '}] {n} {title}" for n, title in STEPS.items() if n < 8]
    if state.package.not_run():
        lines += ["", "## 没跑的（该做，这里没条件）", ""] + [f"- 没跑：{x}" for x in state.package.not_run()]
    lines += score.table(state)
    if state.suggestions:
        lines += ["", "## 评审的建议（不拦）", ""] + [f"- {x['id']} {x['where']}：{x['what']}（{x['from']}）" for x in state.suggestions]
    if state.package.excepts():
        lines += ["", "## 页面规则的例外（负责人批过，到期那天起重新拦）", ""] + [f"- {except_line(x)}" for x in state.package.excepts()]
    if state.package.needs():
        lines += ["", "## 要别人给的", ""] + [f"- {need_line(n)}" for n in state.package.needs()]
    if state.package.handoffs():
        lines += ["", "## 谁交给谁", ""] + [f"- {handoff_line(h)}" for h in state.package.handoffs()]
    asked = [d for d in state.package.decisions(need=False) if d.get("ask") and not d.get("answer")]
    if asked:
        lines += ["", "## 等负责人答复（先按建议做）", ""] + [f"- {d['id']} {d['topic']}：现在按“{d['choice']}”做" for d in asked]
    return "\n".join(lines) + "\n"


def except_line(x):
    return f"{x['rule']}：{x['page']}" + (f" 的“{x['state']}”" if x.get("state") else "") + f"，到 {x['until']}。{x['why']}（{x['by']}）"


def need_line(n):
    return f"{n['id']} {n['what']}：找{n['who']}要，最晚{'上线' if n['before'] == LAUNCH else ' ' + n['before'] + ' '}之前{'，不挡哪张卡' if n['before'] == LAUNCH else ''}；没给时{n['until']}"


def handoff_line(h):
    return f"{h['id']} {h['from']} 交给 {h['to']}：{h['what']}；{'、'.join(h['behaviors'])} 证明接得上"


def need_task(state, ident):
    if ident not in state.tasks:
        raise Refuse("断链", f"没有 {ident} 这张卡", "package/tasks/", "写对编号；有这些：" + "、".join(state.tasks))
    return state.tasks[ident]
