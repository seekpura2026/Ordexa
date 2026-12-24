"""从日志算出进度，说出下一步。不另存状态。"""
from __future__ import annotations

import json
from collections import OrderedDict

from base import TOOL, Refuse
from plan import GUIDES, STEPS, Package, changed_files


WORK = ("red", "green", "proof", "refactor", "done", "reopen")


class Task:
    def __init__(self, ident, card):
        self.id, self.card = ident, card
        self.behaviors = OrderedDict((b, "none") for b in card["behaviors"])  # none → red → green
        self.refactored = None    # 最近一次整理成功时代码的指纹
        self.closed = False
        self.done_n = 0
        self.reopened = ""        # 为什么重开；还没有新的红灯时非空
        self.tidy = ""            # 重开只为改写法：不用新的红灯

    def pending(self, *states):
        return [b for b, s in self.behaviors.items() if s in states]


class State:
    def __init__(self, project):
        self.project, self.package = project, Package(project)
        self.events = project.events()
        self.tasks = {t: Task(t, c) for t, c in self.package.tasks().items()}
        # 改包改到一半时，计划里可能有还没写的卡，先不看它们
        self.plan = [{**s, "units": [{**u, "tasks": [t for t in u["tasks"] if t in self.tasks]} for u in s["units"]]} for s in self.package.plan()]
        self.units = {u["id"]: u for s in self.plan for u in s["units"]}
        self.closes, self.reviews, self.change = {}, {}, None
        self.accepted = {}        # 整个项目每个测试文件认可的内容：最近一次 red、proof、done 看到的
        self.where = {}           # 每条行为的测试写在哪几个文件里
        self.exam = self.verify = self.rehearse = None
        self.changed_n = 0        # 最近一次改完包
        self.steps, self.packed = set(), None
        self.last_done = None
        for event in self.events:
            self.apply(event)

    def apply(self, e):
        name, task = e["event"], self.tasks.get(e.get("task"))
        if name in ("review-asked", "review"):
            self.apply_review(e)
            return
        if not e.get("ok"):
            return
        if name in WORK and task:
            if name in ("red", "proof", "done"):
                self.accepted = {**({} if name == "done" else self.accepted), **e["files"]}
                self.where.update(e["tests"])
            if name in ("red", "proof"):
                task.reopened = task.tidy = ""
            if name in ("red", "green", "proof"):
                for b in e.get("behaviors") or {}:
                    if b in task.behaviors:
                        task.behaviors[b] = "red" if name == "red" else "green"
                task.refactored = None
            elif name == "refactor":
                task.refactored = e["tree"]
            elif name == "done":
                task.closed, task.done_n, task.tidy = True, e["n"], ""
                self.last_done = e["commit"]
            else:
                self.reopen(task, "" if e.get("tidy") else e["why"])
                task.tidy = e["why"] if e.get("tidy") else ""
        elif name == "close":
            self.closes[e["what"]] = e
        elif name == "exam":
            self.exam = e
        elif name == "verify":
            self.verify = e
        elif name == "rehearse":
            self.rehearse = e
        elif name == "change-begin":
            self.change = e
        elif name == "change-end":
            self.change, self.changed_n = None, e["n"]
            for t in e.get("reopened") or []:
                if t in self.tasks:
                    self.reopen(self.tasks[t], "")
            for b in e.get("behaviors") or []:
                for t in self.tasks.values():
                    if b in t.behaviors:
                        t.behaviors[b] = "none"
                        t.refactored = None
        elif name == "check":
            self.steps.add(e["step"])
        elif name == "pack":
            self.packed = e

    def reopen(self, task, why):
        task.closed, task.refactored, task.reopened = False, None, why

    def apply_review(self, e):
        """每个对象只看最近一轮。"""
        if e["event"] == "review-asked":
            if e.get("ruling"):
                self.reviews.setdefault(e["task"], {"round": e["round"], "asked": e, "results": {}, "ruling": {}})["ruling"][e["ruling"]] = e
            else:
                self.reviews[e["task"]] = {"round": e["round"], "asked": e, "results": {}, "ruling": {}, "previous": self.reviews.get(e["task"])}
        elif e.get("verdict") and e["task"] in self.reviews:
            self.reviews[e["task"]]["results"][e["role"]] = e

    # ---- 判断 ----
    def review_state(self, subject, tree):
        """none / waiting / changes / pass / stale。subject 是 U-…、model、package 或 audit。"""
        review = self.reviews.get(subject)
        if not review:
            return "none"
        if subject not in self.units:
            return "stale" if review["asked"]["tree"] != tree else self.verdict(review)
        mine, others = self.work_since(subject)
        if self.last_n(self.units[subject]["tasks"]) > review["asked"]["n"]:
            return "stale"
        got = self.verdict(review)
        # 要改的只能重开卡来改，所以“要改”一直算数。别的块动过代码，不影响这一块评过的结果
        return got if got == "changes" or mine or others or review["asked"]["tree"] == tree else "stale"

    def work_since(self, ident):
        """这块业务上一轮评审之后（没评过就从头），做过的事：(这块的卡, 别的卡)。"""
        after = self.reviews[ident]["asked"]["n"] if ident in self.reviews else 0
        rows = [e for e in self.events if e["n"] > after and e.get("ok") and e["event"] in WORK]
        mine = [e for e in rows if e.get("task") in self.units[ident]["tasks"]]
        return mine, [e for e in rows if e not in mine]

    def review_base(self, ident):
        """这一轮评审从哪个提交看起：上一轮的提交；中间做过别的块，就从这块重新动手的地方。"""
        mine, others = self.work_since(ident)
        if ident in self.reviews and not (mine and others):
            return self.reviews[ident]["asked"]["commit"]
        return mine[0].get("base") or mine[0]["commit"]

    def verdict(self, review):
        results = review["results"]
        if any(role not in results for role in review["asked"]["roles"]):
            return "waiting"
        if all(results[role]["verdict"] == "pass" for role in review["asked"]["roles"]):
            return "pass"
        if any(role in review["ruling"] and review["ruling"][role]["n"] > results[role]["n"] for role in results):
            return "waiting"
        return "changes"

    def passed_once(self, subject):
        """最近一轮通过了，不管后来内容有没有再改。建模的评审只要过一次，后面几步本来就会补充模型。"""
        review = self.reviews.get(subject)
        return bool(review) and all(review["results"].get(r, {}).get("verdict") == "pass" for r in review["asked"]["roles"])

    def last_n(self, tasks):
        return max((self.tasks[t].done_n for t in tasks if t in self.tasks), default=0)

    def unit_closed(self, unit):
        event = self.closes.get(unit["id"])
        return bool(event) and all(self.tasks[t].closed for t in unit["tasks"]) and event["n"] > self.last_n(unit["tasks"])

    def start_closed(self, start):
        event = self.closes.get(start["id"])
        return bool(event) and all(self.unit_closed(u) and event["n"] > self.closes[u["id"]]["n"] for u in start["units"])

    def all_closed(self):
        return all(self.start_closed(s) for s in self.plan)

    def current(self, event, tree):
        """verify、rehearse 的结果还算不算数：代码没变，而且在最后一次收口和改包之后。"""
        last = max([e["n"] for e in self.closes.values()] + [self.changed_n])
        return bool(event) and event["tree"] == tree and event["n"] > last

    def previous_start(self, tree):
        """演练升级用的上一版：按计划顺序最靠后的、代码和现在不同的那次 START 收口。"""
        order = {s["id"]: i for i, s in enumerate(self.plan)}
        rows = [e for e in self.events if e["event"] == "close" and e.get("ok") and e.get("what") in order]
        rows.sort(key=lambda e: (order[e["what"]], e["n"]), reverse=True)
        return next((e for e in rows if self.project.tree(e["commit"]) != tree), None)

    def exam_key(self):
        return json.dumps(self.package.layers(), sort_keys=True)

    def exam_ok(self):
        return bool(self.exam) and self.exam.get("layers") == self.exam_key()

    def position(self):
        """按计划顺序走到哪了：(start, unit, task)。卡都关了 task 是空的；块都收口了 unit 也是空的。"""
        for start in self.plan:
            for unit in start["units"]:
                for task in (self.tasks[t] for t in unit["tasks"]):
                    if not task.closed and all(self.tasks[d].closed for d in task.card["depends"]):
                        return start, unit, task
                if not self.unit_closed(unit):
                    return start, unit, None
            if not self.start_closed(start):
                return start, None, None
        return None, None, None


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
        command += " && git commit -qm 还原包 -- package"
    return command


# ---- 下一步 ----

def say(now, what, read, run):
    return f"现在：{now}\n做什么：{what}\n读：{read}\n做完运行：{run}"


def guide(name, *sections):
    return f"package/guide/{name}.md 的" + "".join(f"“{s}”" for s in sections)


def plan_guide(step):
    return str(TOOL.parent / "guides/plan" / f"{GUIDES[step]}.md")


def next_step(project):
    return next_building(project) if project.building else next_planning(project)


def next_planning(project):
    state, cmd = State(project), project.command
    if not project.construction.is_dir():
        return say("还没开始", "建出包的工作目录", "SKILL.md", project.command("init <资料目录>"))
    tree = project.tree() if project.has_repo() else ""
    for step in range(1, 9):
        now, read = f"出包第 {step} 步，共 8 步：{STEPS[step]}", plan_guide(step)
        if step < 8 and step not in state.steps:
            return say(now, f"写出这一步的文件，写完查漏。查出问题就照着改，再查", read, cmd(f"check {step}"))
        subject = {4: "model", 8: "package"}.get(step)
        if not subject:
            continue
        got = state.review_state(subject, tree)
        if got == "pass" or (subject == "model" and state.passed_once("model")):
            continue
        if got == "waiting":
            return say(now, "把评审请求交给另一个新会话，等它写出 RESULT.json：" + "、".join(request_paths(project, state, subject)), read, cmd(f"review {subject}"))
        if got == "changes":
            return say(now, "照评审的发现改包，再送一轮：" + "、".join(result_paths(project, state, subject)), read, cmd(f"review {subject}"))
        what = "把 START.md、DECISIONS.md 写完，全部查漏通过后送评审" if step == 8 else "送评审"
        return say(now, what, read, cmd(f"review {subject}"))
    if not state.packed or state.packed["tree"] != tree:
        return say("出包第 8 步，共 8 步：成包", "评审过了，成包", plan_guide(8), cmd("pack"))
    return say("包已经成了", f"把 {state.packed['zip']} 解压到一个新的空目录，施工从那里开始", "解压出来的 START.md", "在新目录里 python3 package/tool/ordexa.py next")


def request_paths(project, state, subject):
    review = state.reviews[subject]
    out = []
    for role in review["asked"]["roles"]:
        event = review["ruling"].get(role) or review["asked"]
        result = review["results"].get(role)
        if not result or (role in review["ruling"] and review["ruling"][role]["n"] > result["n"]):
            out.append(f"construction/{event['dirs'][role]}/REQUEST.md")
    return out


def result_paths(project, state, subject):
    return [f"construction/{r['dir']}/RESULT.json" for r in state.reviews[subject]["results"].values() if r["verdict"] != "pass"]


def next_building(project):
    cmd = project.command
    if not project.has_repo():
        return say("刚拿到包", "把这个目录建成 git 仓库，先提交收到的包", "START.md", "git init && git add -A && git commit -m '收到的包'")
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
    start, unit, task = state.position()
    if task:
        return next_in_task(project, state, start, unit, task)
    if unit:
        return next_in_unit(project, state, start, unit)
    if start:
        return say(f"{start['id']}「{start.get('title', '')}」的每块都收口了", "收口这个阶段：在干净克隆里从安装开始跑全部", guide("3-stage", "收口一个阶段"), cmd(f"close {start['id']}"))
    return next_after_starts(project, state)


def next_after_starts(project, state):
    cmd, tree = project.command, project.tree()
    audit = state.review_state("audit", tree)
    if audit == "changes" and state.reviews["audit"]["asked"]["n"] > max((e["n"] for e in state.events if e["event"] == "change-end"), default=0):
        return say("终审查出了问题", "把每条必须改的发现写成新卡（任务、行为、计划都要加）；原来某张卡的毛病也可以直接 reopen 它。结果在：" + "、".join(result_paths(project, state, "audit")),
                   guide("5-audit", "处理终审的发现"), cmd('change begin "终审的发现"'))
    if not state.current(state.verify, tree):
        return say("所有 START 都收口了", "最后的全量：干净克隆里安装、检查、构建、跑全部测试", guide("4-release", "最后的全量"), cmd("verify"))
    if not state.current(state.rehearse, tree):
        return say("最后的全量过了", "演练部署：全新安装、重启、备份恢复、升级、回滚", guide("4-release", "部署演练"), cmd("rehearse"))
    if audit == "waiting":
        return say("等终审", "把请求交给另一个新会话，等它写出 RESULT.json：" + "、".join(request_paths(project, state, "audit")), guide("5-audit", "派终审"), cmd("audit"))
    if audit != "pass" or state.reviews["audit"]["asked"]["n"] < state.rehearse["n"]:
        return say("部署演练过了", "写出终审请求", guide("5-audit", "派终审"), cmd("audit"))
    return say("全部完成", "写交付说明，把 construction/PROGRESS.md 和它一起交出去", guide("4-release", "交付说明"), cmd("status"))


def next_in_unit(project, state, start, unit):
    cmd, ident = project.command, unit["id"]
    now, got = f"{start['id']} › {ident}「{unit.get('title', '')}」的卡都关了", state.review_state(ident, project.tree())
    if got == "pass":
        return say(now + "，评审过了", "收口这块业务：跑它的旅程", guide("3-stage", "收口一块业务"), cmd(f"close {ident}"))
    if got == "waiting":
        return say(now + "，等评审", "把评审请求交给另一个新会话，等它写出 RESULT.json：" + "、".join(request_paths(project, state, ident)), guide("2-review", "派评审"), cmd(f"review {ident}"))
    if got == "changes":
        return say(now + "，评审要求修改", "先把每条发现归到它那张卡，重开那张卡来改（行为没错、只改写法的，后面加 --tidy）：" + "、".join(result_paths(project, state, ident))
                   + f"。不同意就把理由写进同一目录的 DISPUTE.md，再运行 review {ident} 请人裁", guide("2-review", "处理发现", "有分歧时"), cmd('reopen T-… "F1 …"'))
    again = f"（第 {state.reviews[ident]['round'] + 1} 轮，只看改动和上轮的发现）" if ident in state.reviews else ""
    return say(now, f"写出这块业务的评审请求，备好干净克隆{again}", guide("2-review", "派评审"), cmd(f"review {ident}"))


def next_in_task(project, state, start, unit, task):
    cmd, card = project.command, f"package/tasks/{task.id}.md，{project.command(f'show {task.id}')} 打印的内容"
    behaviors = state.package.behaviors()

    def at(step):
        return f"{start['id']} › {unit['id']} › {task.id}「{task.card['title']}」 第 {step} 步，共 4 步"

    red, none = task.pending("red"), task.pending("none")
    if red:
        return say(at(2), f"写业务代码，让 {'、'.join(red)} 通过。测试文件不要再动", f"{card}，" + guide("1-task", "再通过"), cmd(f"green {task.id}"))
    if none:
        sections = ["开始一张卡", "先失败"] if len(none) == len(task.behaviors) else ["先失败"]
        if any(behaviors[b].get("page") for b in none):
            sections.append("页面的测试")
        first = "先写测试，标题里带编号，看到它们因为断言失败：" + "、".join(f"{b} {behaviors[b]['title']}" for b in none)
        return say(at(1), first + "。可以一次做几条，命令后面写上编号", f"{card}，" + guide("1-task", *sections), cmd(f"red {task.id}"))
    if task.reopened:
        return say(at(1), f"{task.id} 重开了：{task.reopened}。先要有一条能重现它的失败测试：已有这条行为，就用同一个编号加强测试；没有，先 {cmd('change begin')} 加一条行为",
                   f"{card}，" + guide("6-change", "重开一张卡"), cmd(f"red {task.id} B-…"))
    if task.refactored != project.tree():
        if task.tidy:
            what, read = f"{task.id} 重开了，只改写法：{task.tidy}。行为和测试都不动", guide("6-change", "重开一张卡")
        else:
            what, read = "整理刚写的代码，行为不变；真没什么可整理就加 --none \"理由\"", guide("1-task", "整理")
        return say(at(3), what, f"{card}，{read}", cmd(f"refactor {task.id}"))
    return say(at(4), "关卡：在当前提交上再跑一遍该跑的测试", f"{card}，" + guide("1-task", "关卡"), cmd(f"done {task.id}"))


# ---- 进度 ----

REVIEW_WORDS = {"none": "还没评审", "waiting": "等结果", "changes": "要求修改", "pass": "通过", "stale": "之后又改过，要再评一轮"}


def progress(project):
    lines = ["# 进度", "", "这一页是工具生成的，不要手改。", "", "```text", next_step(project), "```", ""]
    state = State(project)
    if project.building:
        tree = project.tree() if project.has_repo() else ""
        for start in state.plan:
            lines.append(f"## {start['id']} {start.get('title', '')}" + ("（已收口）" if state.start_closed(start) else ""))
            lines += ["", "| 块 | 任务 | 行为 | 状态 |", "|---|---|---|---|"]
            for unit in start["units"]:
                for t in unit["tasks"]:
                    task = state.tasks[t]
                    green, total = len(task.pending("green")), len(task.behaviors)
                    word = "已关" if task.closed else "重开" if task.done_n else "进行中" if green or task.pending("red") else "没开始"
                    lines.append(f"| {unit['id']} | {t} {task.card['title']} | {green}/{total} 通过 | {word} |")
            for unit in start["units"]:
                review, closed = state.reviews.get(unit["id"]), state.unit_closed(unit)
                word = REVIEW_WORDS["pass" if closed else state.review_state(unit["id"], tree)]
                lines += ["", f"- {unit['id']} {unit.get('title', '')}：" + (f"第 {review['round']} 轮评审，{word}" if review else word) + ("，已收口" if closed else "")]
            lines.append("")
        for title, event in (("最后的全量", state.verify), ("部署演练", state.rehearse)):
            if event:
                lines.append(f"- {title}{'（试演）' if event.get('trial') else ''}：{event['time']}，提交 {event['commit'][:10]}，记录 construction/{event['run']}")
                lines += [f"  - {x}" for x in event.get("notes") or []]
    else:
        lines += [f"- [{'x' if n in state.steps else ' '}] {n} {title}" for n, title in STEPS.items() if n < 8]
    asked = [d for d in state.package.decisions(need=False) if d.get("ask") and not d.get("answer")]
    if asked:
        lines += ["", "## 等负责人答复（先按建议做）", ""] + [f"- {d['id']} {d['topic']}：现在按“{d['choice']}”做" for d in asked]
    return "\n".join(lines) + "\n"


def need_task(state, ident):
    if ident not in state.tasks:
        raise Refuse("断链", f"没有 {ident} 这张卡", "package/tasks/", "写对编号；有这些：" + "、".join(state.tasks))
    return state.tasks[ident]
