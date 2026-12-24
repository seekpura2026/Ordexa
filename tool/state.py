"""从日志算出进度，说出下一步。不另存状态。"""
from __future__ import annotations

import json
from collections import OrderedDict

from base import TOOL, Refuse
from plan import GUIDES, STEPS, Package, changed_files


class Task:
    def __init__(self, ident, card):
        self.id, self.card = ident, card
        self.behaviors = OrderedDict((b, "none") for b in card["behaviors"])  # none → red → green
        self.test_files = {}      # red 或 proof 那一刻测试文件的指纹
        self.refactored = None    # 最近一次整理成功时代码的指纹
        self.base = None          # 这张卡开始之前的提交
        self.closed = False
        self.done_n = 0
        self.done_commit = None
        self.reopened = ""        # 为什么重开；还没有新的红灯时非空
        self.red_notes = []       # red 的时候动过的业务代码

    def pending(self, *states):
        return [b for b, s in self.behaviors.items() if s in states]


class State:
    def __init__(self, project):
        self.project, self.package = project, Package(project)
        self.events = project.events()
        self.tasks = {t: Task(t, c) for t, c in self.package.tasks().items()}
        self.closes, self.reviews, self.change = {}, {}, None
        self.exam = self.verify = self.rehearse = None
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
        if name in ("red", "green", "proof", "refactor", "done", "reopen") and task:
            if task.base is None and e.get("base"):
                task.base = e["base"]
            if name in ("red", "proof"):
                task.test_files.update(e.get("files") or {})
                task.reopened = ""
                task.red_notes += e.get("touched_code") or []
            if name in ("red", "green", "proof"):
                for b in e.get("behaviors") or {}:
                    if b in task.behaviors:
                        task.behaviors[b] = "red" if name == "red" else "green"
                task.refactored = None
            elif name == "refactor":
                task.refactored = e["tree"]
            elif name == "done":
                task.closed, task.done_n, task.done_commit, task.base = True, e["n"], e["commit"], None
                self.last_done = e["commit"]
                task.red_notes = []
            else:
                self.reopen(task, e["why"])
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
            self.change = None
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
        task.closed, task.refactored, task.reopened, task.base = False, None, why, None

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
        """none / waiting / changes / pass / stale。"""
        review = self.reviews.get(subject)
        if not review:
            return "none"
        if review["asked"]["tree"] != tree:
            return "stale"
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
        return all(self.start_closed(s) for s in self.package.plan())

    def current(self, event, tree):
        """verify、rehearse 的结果还算不算数：代码没变，而且在最后一次收口之后。"""
        last = max((e["n"] for e in self.closes.values()), default=0)
        return bool(event) and event["tree"] == tree and event["n"] > last

    def exam_key(self):
        return json.dumps(self.package.layers(), sort_keys=True)

    def exam_ok(self):
        return bool(self.exam) and self.exam.get("layers") == self.exam_key()

    def position(self):
        """按计划顺序走到哪了：(start, unit, task)。卡都关了 task 是空的；块都收口了 unit 也是空的。"""
        for start in self.package.plan():
            for unit in start["units"]:
                for task in (self.tasks[t] for t in unit["tasks"]):
                    if not task.closed and all(self.tasks[d].closed for d in task.card["depends"]):
                        return start, unit, task
                if not self.unit_closed(unit):
                    return start, unit, None
            if not self.start_closed(start):
                return start, None, None
        return None, None, None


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
        return say("包被改了，又没有走 change：" + "、".join(changed[:5]), "真要改就补上原因；不该改就运行 git checkout HEAD -- package 还原",
                   guide("6-change", "改包"), cmd('change begin "为什么"'))
    if not state.exam_ok():
        return say("S-0：先把环境搭起来", "搭工程骨架和测试工具，再让工具考一遍：它会放几个小测试进去，看报告读得对不对",
                   guide("0-setup", "搭骨架", "考测试工具"), cmd("exam"))
    start, unit, task = state.position()
    if task:
        return next_in_task(project, state, start, unit, task)
    if unit:
        return say(f"{start['id']} › {unit['id']}「{unit.get('title', '')}」的卡都关了", "收口这块业务：跑它的旅程", guide("3-stage", "收口一块业务"), cmd(f"close {unit['id']}"))
    if start:
        return say(f"{start['id']}「{start.get('title', '')}」的每块都收口了", "收口这个阶段：在干净克隆里从安装开始跑全部", guide("3-stage", "收口一个阶段"), cmd(f"close {start['id']}"))
    return next_after_starts(project, state)


def next_after_starts(project, state):
    cmd, tree = project.command, project.tree()
    audit = state.review_state("audit", tree)
    if audit == "changes" and state.reviews["audit"]["asked"]["n"] > max((e["n"] for e in state.events if e["event"] == "change-end"), default=0):
        return say("终审查出了问题", "把每条必须改的发现写成新卡（任务、行为、计划都要加）：" + "、".join(result_paths(project, state, "audit")),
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


def next_in_task(project, state, start, unit, task):
    cmd, card = project.command, f"package/tasks/{task.id}.md"
    behaviors = state.package.behaviors()

    def at(step):
        return f"{start['id']} › {unit['id']} › {task.id}「{task.card['title']}」 第 {step} 步，共 5 步"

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
        return say(at(1), f"{task.id} 重开了：{task.reopened}。先加一条能重现它的行为（改 acceptance.json 和这张卡的表头）",
                   f"{card}，" + guide("6-change", "重开一张卡"), cmd(f'change begin "给 {task.id} 加一条能重现问题的行为"'))
    tree = project.tree()
    got = state.review_state(task.id, tree)
    if task.refactored != tree:
        if got in ("changes", "stale") and state.reviews[task.id]["asked"]["n"] > task.done_n:
            what, read = "照评审的发现改，改完再跑一遍这张卡的测试：" + "、".join(result_paths(project, state, task.id)), guide("2-review", "处理发现")
        else:
            what, read = "整理刚写的代码，行为不变；真没什么可整理就加 --none \"理由\"", guide("1-task", "整理")
        return say(at(3), what, f"{card}，{read}", cmd(f"refactor {task.id}"))
    if got == "waiting":
        return say(at(4), "把评审请求交给另一个新会话，等它写出 RESULT.json：" + "、".join(request_paths(project, state, task.id)), guide("2-review", "派评审"), cmd(f"review {task.id}"))
    if got == "changes":
        return say(at(4), "照评审的发现改代码：" + "、".join(result_paths(project, state, task.id)) + "。不同意就把理由写进同一目录的 DISPUTE.md，再运行 review 请人裁",
                   guide("2-review", "处理发现", "有分歧时"), cmd(f"refactor {task.id}"))
    if got != "pass":
        return say(at(4), "写出评审请求，备好干净克隆", guide("2-review", "派评审"), cmd(f"review {task.id}"))
    return say(at(5), "关卡：在当前提交上再跑一遍该跑的测试", guide("1-task", "关卡"), cmd(f"done {task.id}"))


# ---- 进度 ----

def progress(project):
    lines = ["# 进度", "", "这一页是工具生成的，不要手改。", "", "```text", next_step(project), "```", ""]
    state = State(project)
    if project.building:
        for start in state.package.plan():
            lines.append(f"## {start['id']} {start.get('title', '')}" + ("（已收口）" if state.start_closed(start) else ""))
            lines += ["", "| 块 | 任务 | 行为 | 状态 |", "|---|---|---|---|"]
            for unit in start["units"]:
                for t in unit["tasks"]:
                    task = state.tasks[t]
                    green, total = len(task.pending("green")), len(task.behaviors)
                    word = "已关" if task.closed else "重开" if task.done_n else "进行中" if green or task.pending("red") else "没开始"
                    lines.append(f"| {unit['id']} | {t} {task.card['title']} | {green}/{total} 通过 | {word} |")
            lines.append("")
        for title, event in (("最后的全量", state.verify), ("部署演练", state.rehearse)):
            if event:
                lines.append(f"- {title}：{event['time']}，提交 {event['commit'][:10]}，记录 construction/{event['run']}")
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
