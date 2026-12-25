"""派评审、收结果、核对。证明不了评审真的是另一个会话，只保证它动手查过。"""
from __future__ import annotations

import json
import re
from collections import Counter

import modules
import score
from base import TOOL, Refusals, Refuse, matches, to_json
from plan import Package
from runner import clone, discard, environment, scratch
from state import State

EXAMPLE = {"role": "", "commit": "", "verdict": "pass 或 changes",
           "checked": [{"what": "查了什么", "command": "跑的命令或做的操作", "result": "看到的结果"}],
           "findings": [{"id": "F1", "level": "must 或 should", "where": "文件:行", "what": "哪里不对", "repro": "怎么重现", "expected": "应该怎样"}]}


# 大包的整包评审拆成三份，话术是同一份：名字 → (看哪一面, 只看什么)
FACES = {
    "sources": ("对原文", "从 `sources/` 往包里对，每一章都要抽到：要求、数字、例外还在不在，`package/explore/background.json` 里的是不是真的只是背景，算例算得对不对。不用拿卡写测试，不用走页面"),
    "cards": ("拿卡开工", "只凭任务卡、`show T-…` 打印的和卡上点名的小节，写不写得出第一条测试，每个模块都要抽到；接口、库表、命令、计划、交接、几路能不能同时做。不读 `sources/`，免得替卡补上它没写的"),
    "pages": ("走页面和旅程", "打开 Demo 把每条旅程走到头，跨模块的先走；按钮、接口、表、页面上的结果连得上吗，状态、文案、叫法、同一个数在几页里一样吗，`package/design/rules.json` 里要人看的那几条。不用逐段对原文，不用拿卡写测试"),
}


def roles_for(state, subject):
    """第 2 轮起只派上一轮有 must 的；终审过了以后代码又变，只请 final-auditor 看改动。

    终审以后又加了整个 START，再加上看它的那几路。"""
    if subject in state.reviews:
        roles = state.failed_roles(subject) or ["final-auditor"]
        fresh = state.fresh_starts() if subject == "audit" else []
        return [r for r in ("product", "look", "engineering", "final-auditor", "package-auditor", *FACES) if r in roles or (fresh and r in roles_of(state, fresh))]
    if subject in ("model", "package"):
        return list(FACES) if subject == "package" and modules.big(state.package) else ["package-auditor"]
    if subject == "audit":
        look = "look" in roles_of(state, state.fresh_starts())
        return [*(["product"] if state.package.pages() else []), *(["look"] if look else []), "engineering", "final-auditor"]
    return roles_of(state, [state.starts[subject]])


def roles_of(state, starts):
    """有页面加 product，有核心页面再加 look。"""
    pages = {p for s in starts for t in state.cards(s) for p in state.tasks[t].card["pages"]}
    return [*(["product"] if pages else []), *(["look"] if pages & state.package.core() else []), "engineering"]


def role_file(project, role):
    role = "package-auditor" if role in FACES else role
    name = f"reviewer-{role}.md" if role in ("product", "look", "engineering") else f"{role}.md"
    return ("package/roles/" if project.building else f"{TOOL.parent}/roles/") + name


def review(project, subject):
    """第一次运行写请求，评审交回后再运行一次核对。"""
    state = State(project)
    if not project.building:
        if subject not in ("model", "package"):
            raise Refuse("断链", f"出包时没有 {subject} 可评", "package/", "写 review model 或 review package")
        problems = Package(project).check(4 if subject == "model" else 8)
        if problems:
            raise Refusals(problems)
        project.commit(f"送评审：{subject}", ["package", "sources", "construction"])
    else:
        from work import need_units, ready_to_test
        state = ready_to_test(project)
        start = reviewable(project, state, subject)
        if state.review_state(subject, "") in ("none", "again"):
            for one in [*state.fresh_starts(start), start]:
                need_units(project, state, one)
            project.need_clean()
    return ask_or_collect(project, state, subject)


def reviewable(project, state, subject):
    """这个编号能不能单独评；能就返回它的 START。"""
    start = state.starts.get(subject)
    if not start:
        home = next((s for s in state.plan for u in s["units"] if subject in (u["id"], *u["tasks"])), None)
        if not home:
            raise Refuse("断链", f"计划里没有 {subject}", "package/plan.json", "写计划里有的 S-…：" + "、".join(state.starts))
        raise Refuse("断链", f"现在评审按 START 做，不单独评 {subject}", "package/plan.json", f"{home['id']} 的每块都收口以后运行 " + project.command(f"review {home['id']}"))
    if subject in state.reviews or state.reviewed_alone(start):
        return start
    if start is state.plan[-1]:
        raise Refuse("断链", f"{subject} 不单独评：它是最后一个 START，终审就是它的评审", "package/plan.json", project.command("next"))
    if "audit" in state.reviews:
        raise Refuse("断链", f"{subject} 不单独评：终审已经开始了，由终审的下一轮看", "package/plan.json", project.command("next"))
    raise Refuse("断链", f"{subject} 不单独评：它只有骨架，跟下一个 START 一起评", "package/plan.json", "到时候运行 " + project.command(f"review {state.plan[1]['id']}"))


def ask_or_collect(project, state, subject):
    got = state.review_state(subject, project.tree())
    if got in ("none", "again"):
        return ask(project, state, subject)
    if got == "waiting":
        return collect(project, state, subject)
    if got == "pass":
        return f"{subject} 的评审已经过了。"
    current = state.reviews[subject]
    asked = [ask_ruling(project, state, subject, role) for role in state.failed_roles(subject)
             if role not in current["ruling"] and (project.construction / current["results"][role]["dir"] / "DISPUTE.md").is_file()]
    if asked:
        return "\n".join(asked)
    raise not_yet(project, state, subject)


def not_yet(project, state, subject):
    current = state.reviews[subject]
    bad = [r for r in current["results"].values() if r["verdict"] != "pass"]
    where = "、".join(f"construction/{r['dir']}/RESULT.json" for r in bad)
    fix = "改好再送一轮"
    if subject in state.starts:
        fix = "归到各自的卡，重开来改：" + project.command('reopen T-… "F1 …"') + "（只改写法就加 --tidy），关掉以后再送一轮"
    if any(r["role"] in current["ruling"] for r in bad):
        fix = "裁过了，还是要改。" + fix
    else:
        fix += "。不同意某条，就把理由写进同一目录的 DISPUTE.md，再运行一次 review"
    if subject == "audit":
        fix = "把每条 must 写成新卡，先运行 " + project.command('change begin "终审的发现"') + "。不同意某条，就写 DISPUTE.md 再运行一次 audit"
    return Refuse("评审没过", f"{subject} 还有没解决的 must：{'、'.join(m for r in bad for m in r['must']) or '评审要求修改'}", where, fix)


# ---- 写请求 ----

def folder_name(subject, number, role):
    return f"audit/{number}-{role}" if subject == "audit" else f"reviews/{subject}/{number}-{role}"


def ask(project, state, subject):
    previous = state.reviews.get(subject)
    number, roles = (previous["round"] + 1 if previous else 1), roles_for(state, subject)
    if number > 3:
        project.remind(f"{subject} 这是第 {number} 轮评审了。看看是不是卡太大，或者规格本身没说清")
    head, dirs = project.head(), {role: folder_name(subject, number, role) for role in roles}
    # 第 1 轮，和终审以后又加的：还没有哪次评审看过的 START
    fresh = [s["id"] for s in state.fresh_starts(state.starts.get(subject))] if project.building and (not previous or subject == "audit") else []
    starts = (previous["asked"].get("starts", []) if previous else []) + fresh
    own = {role: fresh if role in ("product", "look", "engineering") else [] for role in roles}
    pages = {role: score.to_score(state, subject, role, own[role]) for role in roles}
    drop_clones(project, subject)
    for role in roles:
        target = clone(project, head, scratch(project, f"review-{subject}-{number}-{role}"))
        project.write(project.construction / dirs[role] / "REQUEST.md", request(project, state, subject, role, number, head, target, dirs[role], starts, own[role], pages[role]))
    project.log("review-asked", task=subject, round=number, roles=roles, dirs=dirs, starts=starts, pages=pages, tree=project.tree(), commit=head)
    where = "\n".join(f"  construction/{d}/REQUEST.md" for d in dirs.values())
    return f"第 {number} 轮评审请求写好了，每份交给一个新会话：\n{where}\n它们写出 RESULT.json 之后，再运行一次这条命令。"


def ask_ruling(project, state, subject, role):
    result = state.reviews[subject]["results"][role]
    number, head = state.reviews[subject]["round"], project.head()
    folder, pages = result["dir"] + "-ruling", score.to_score(state, subject, role, [])
    target = clone(project, head, scratch(project, f"review-{subject}-{number}-{role}-ruling"))
    text = f"""# 裁一次分歧：{subject}

施工方不同意上一份评审里的某条发现。你是另一个新会话，只裁这件事。

- 上一份评审：{project.construction / result['dir'] / 'RESULT.json'}
- 施工方的理由：{project.construction / result['dir'] / 'DISPUTE.md'}

自己动手重现有争议的那几条。施工方对，verdict 写 pass；要改，写 changes，并留下还要改的发现。
""" + "\n".join(score.lines(state, subject, number, pages, project.construction / "shots") + ["", ""]) + how_to(project, state, role, head, target, folder, pages)
    project.write(project.construction / folder / "REQUEST.md", text)
    project.log("review-asked", task=subject, round=number, ruling=role, roles=[role], dirs={role: folder}, pages={role: pages}, tree=project.tree(), commit=head)
    return f"请另一个新会话来裁：construction/{folder}/REQUEST.md。它写出 RESULT.json 之后，再运行一次这条命令。"


def how_to(project, state, role, head, target, folder, pages=()):
    """怎么跑起来、结果写到哪、格式是什么。"""
    commands, lines = state.package.commands(), []
    if project.building:
        env = environment(project)
        lines = ["## 怎么把项目跑起来", "", "```sh", f"cd '{target}'"] + [f"export {k}={v}" for k, v in env.items()]
        lines += [commands[k] for k in ("install", "services", "check", "build") if commands.get(k)]
        if commands.get("open"):
            lines.append(f"{commands['open']}    # 打开系统自己用；会打印网址和账号，按 Ctrl-C 停")
        lines += [f"{layer['run']}    # {name} 层，后面可以加文件名" for name, layer in state.package.layers().items()] + ["```", ""]
    example = dict(EXAMPLE, role=role, commit=head)
    if pages:
        example["pages"] = [{"page": p, "scores": [], "worst": "", "fix": ""} for p in pages]
    return "\n".join(lines) + f"""
## 结果写到哪

干净克隆在 `{target}`，随便动手，改坏也没关系；主仓库只读。
结果写到 `{project.construction / folder / 'RESULT.json'}`，格式：

```json
{to_json(example)}```

- `checked` 至少三条，每条写清跑了什么、看到什么。只读代码不算。
- `where` 写成 `文件:行`，要真的存在；说的是“缺了什么”，就指向应该写它的那个文件。
- 有 must 就写 changes；没有 must 才能写 pass。
"""


def request(project, state, subject, role, number, head, target, folder, starts, fresh, pages):
    """fresh：这一路要从头看的 START；starts：这个对象一共看哪些；pages：这一路要打分的页。"""
    lines, place = [f"# 评审请求：{subject}（第 {number} 轮，{role}）", "", f"- 你的话术：`{role_file(project, role)}`，先读它"], state.package.place
    if subject == "model":
        lines += [f"- 评什么：`{place('model.md')}`，对照 `{place('spec.md')}`、`{place('requirements.json')}` 和 `sources/`"]
    elif role in FACES:
        face, only = FACES[role]
        lines += [f"- 看哪一面：**{face}**。只看这一面，另外两面有别的会话在看，顺手看到的问题照写", f"- 评什么：{only}",
                  "- 这是大包，一个模块一个文件，`00` 是公共部分。模块：" + "、".join(modules.name(state.package, i) for i in modules.table(state.package))]
    elif subject == "package":
        lines += ["- 评什么：整个 `package/`，对照 `sources/`。问自己：一个什么都不知道的新会话，只拿这个包能不能做对"]
        if "model" not in state.reviews:
            lines += ["- `package/model.md` 没有单独评过，这次一起看：对象、状态、规则、权限有没有漏的和互相矛盾的"]
    elif role == "final-auditor":
        lines += [f"- 评什么：整个系统，依次对照 `package/sources/`（负责人的原话）、`{place('spec.md')}`、`{place('acceptance.json')}`"]
    elif role == "look":
        lines += [f"- 评什么：只看核心页面 {'、'.join(pages) or '里上一轮的 must'}。照这一页要办的事自己用一遍，自己打分；别的页面和代码有别的会话在看"]
    else:
        lines += [f"- 评什么：{'、'.join(s + '「' + state.starts[s].get('title', '') + '」' for s in fresh or starts if s in state.starts) or '后来的改动'}"]
    if subject == "audit":
        lines += [f"- 最后的全量：`construction/{state.verify['run']}`；部署演练：`construction/{state.rehearse['run']}`" + (f"（上一版：{state.rehearse['previous_name']}）" if state.rehearse.get("previous_name") else "")]
        lines += [f"  - {note}" for note in state.rehearse.get("notes") or []]
    lines.append(f"- 提交：`{head}`")
    if number > 1:
        if not fresh or role in state.failed_roles(subject):
            lines += again_lines(project, state, subject, role, head, starts, fresh)
        if fresh and role != "look":
            lines += start_lines(project, state, fresh, head, state.reviews[subject]["asked"]["commit"], "新加的 START：")
    elif project.building:
        if role not in ("final-auditor", "look"):
            asked = [e for e in state.events if e["event"] == "review-asked" and e.get("starts") and e["round"] == 1]
            lines += start_lines(project, state, fresh, head, asked[-1]["commit"] if asked else first_commit(project))
        if subject == "audit":
            lines += later_lines(project, state, head)
    if project.building and role != "engineering" and state.package.pages():
        seen = state.tasks if subject == "audit" else [t for s in starts if s in state.starts for t in state.cards(state.starts[s])]
        lines += page_lines(project, state, set(pages) if role == "look" else {p for t in seen for p in state.tasks[t].card["pages"]})
    lines += score.lines(state, subject, number, pages, project.construction / "shots")
    return "\n".join(lines) + "\n\n" + how_to(project, state, role, head, target, folder, pages)


def page_lines(project, state, pages):
    """页面规则的提醒，每页每个状态只看最近一次查的；同一条规则、同一页一行。截图不在 git 里，克隆里没有，写主仓库的位置。"""
    latest = {}
    for e in state.events:
        if e.get("ok") and e.get("rules"):
            latest.update({tuple(key): [] for key in e["rules"]["checked"]})
            for row in e["rules"]["rows"]:
                latest[row["page"], row["state"]].append(row)
    merged = {}
    for (page, _), rows in sorted(latest.items()):
        for row in rows if page in pages else ():
            merged.setdefault((page, row["rule"]), []).append(row)
    lines = ["", "## 页面规则", "", f"- 截图：`{project.construction / 'shots'}/<页面编号>/<状态>-<角色>-<宽度>.jpg`，没写角色的不带那一截；三种宽度 390、768、1280，只留最近一次。几个角色看到的不一样，都要看",
             "- 要改的都改完了。下面是只提醒、没有拦的，对着截图看哪些该改：" if merged else "- 要改的都改完了，也没有提醒"]
    lines += [f"  - {page} [{rule}] " + "、".join(f"{r['state']} {r['count']} 处" for r in rows) + f"。例如 {rows[0]['what']}" for (page, rule), rows in list(merged.items())[:30]]
    return lines + ([f"  - 还有 {len(merged) - 30} 行"] if len(merged) > 30 else [])


def start_lines(project, state, starts, head, base, which=""):
    """第一次看这几个 START：全部块、卡、旅程，和从 base（上一次评审）以来的改动。"""
    lines, risks = ["", f"## {which}要看的块和卡", ""], state.package.risks()
    for unit in [u for s in starts for u in state.starts[s]["units"]]:
        lines.append(f"- {unit['id']}「{unit.get('title', '')}」，旅程 {'、'.join(unit.get('journeys', [])) or '没有'}（全部行为、接口、库表用 `{project.command('show ' + unit['id'])}` 打印）")
        for t in sorted(unit["tasks"], key=lambda t: not risks[t]):
            card = state.tasks[t].card
            lines.append(f"  - `package/tasks/{t}.md` {card['title']}" + (f"（risk: {card['risk']}，先亲手攻击它）" if risks[t] else ""))
    lines += ["", f"## {which}改动", "", f"- 提交范围：`git diff {base[:12]} {head[:12]}`"]
    return lines + work_lines(project, state, [t for s in starts for t in state.cards(state.starts[s])], 0, [(base, head)])


def again_lines(project, state, subject, role, head, starts, fresh):
    """第 2 轮起：只核对。改动从这一路上次看的那一刻算起，按提交列，不混进别的 START 的，也不混进 fresh：它们另有一段。"""
    since, result = state.asked.get((subject, role)), state.answered.get((subject, role))
    if role in state.failed_roles(subject):
        lines = ["", "## 这一轮只核对上一轮的 must", "", *(f"- {m}" for m in result["must"]), f"- 上轮结果：`{project.construction / result['dir'] / 'RESULT.json'}`",
                 "- 逐条重新动手确认，再看为它们改的地方有没有带出新问题"]
    else:
        lines = ["", "## 这一轮只看改动", "", "- 上次通过以后，代码又变了", f"- 上次结果：`{project.construction / result['dir'] / 'RESULT.json'}`"]
    lines += ["- 另外的新发现，只有会丢数据、越权、算错、用不了的才写 must，其余写 should", "", "## 改动", ""]
    if not project.building:
        return lines + [f"- `git diff {since['commit'][:12]} {head[:12]} -- package`"]
    everything = subject == "audit"
    apart = [t for s in fresh for t in state.cards(state.starts[s])]
    cards = [t for t in (state.tasks if everything else [t for s in starts if s in state.starts for t in state.cards(state.starts[s])])
             if t not in apart and any(e["n"] > since["n"] for e in state.work_of(t))]
    commits = commits_of(project, since["commit"], head, cards)
    lines += [f"- `git show {commit[:12]}` {title}" for commit, title in commits] or ["- 没有代码改动"]
    return lines + work_lines(project, state, cards, since["n"], [(commit + "^", commit) for commit, _ in commits])


def later_lines(project, state, head):
    """已经评过的 START，请求写出以后又改过的卡：过了就是过了，留到终审一起看。"""
    lines = ["", "## 前面各 START 评审之后又改过的", ""]
    for start in state.plan:
        by = state.covered[start["id"]]["task"] if start["id"] in state.covered else ""
        for t in state.cards(start) if by else ():
            asked = state.reviews[by]["asked"]
            work = [e for e in state.work_of(t) if e["n"] > asked["n"]]
            if work:
                files = [f for c, _ in commits_of(project, asked["commit"], head, [t], only=True) for f in changed(project, c + "^", c)]
                why = [e["why"] for e in work if e["event"] == "reopen"] + [e["why"] for e in state.events if e["event"] == "change-end" and e["n"] > asked["n"] and t in e["tasks"]]
                lines.append(f"- {start['id']} 的 `package/tasks/{t}.md`：{'；'.join(why) or '新加的卡'}。文件：" + ("、".join(f"`{f}`" for f in dict.fromkeys(files)) or "没有"))
    return lines + ([] if lines[-1] else ["- 没有"])


def first_commit(project):
    """收到的包：清单第一次写进提交的那一刻。"""
    return project.git("log", "--diff-filter=A", "--format=%H", "--", "package/MANIFEST.json").text.split()[-1]


def commits_of(project, base, head, cards, only=False):
    """这几张卡的提交，从早到晚：[(提交, 标题)]。没写卡号的也列上，免得漏看；only 就只要这几张卡的。"""
    rows = [r.split("\t", 1) for r in project.git("log", "--reverse", "--no-merges", "--format=%H%x09%s", f"{base}..{head}", "--", ".", ":(exclude)construction").text.splitlines()]
    return [(commit, title) for commit, title in rows if title.split(" ")[0] in cards or not (only or re.match(r"T-\d", title))]


def changed(project, base, head):
    return [f for f in project.git("diff", "--name-only", "-z", base, head, "--", ".", ":(exclude)construction").text.split("\0") if f]


def work_lines(project, state, cards, after, spans):
    """评审要知道的：改了哪些文件、重开的原因、红灯时的异常、旧测试被改掉的行。"""
    work = [e for t in cards for e in state.work_of(t) if e["n"] > after]
    files = [(name, base, head) for base, head in spans for name in changed(project, base, head)]
    lines = ["- 改了哪些文件：" + ("、".join(f"`{f}`" for f in dict.fromkeys(name for name, _, _ in files)) or "没有")]
    lines += [f"- 重开 {e['task']} 的原因：{e['why']}" + ("（只改写法）" if e.get("tidy") else "") for e in work if e["event"] == "reopen"]
    lines += [f"- {e['task']} 改了旧测试，理由：{e['tests_changed']}" for e in work if e.get("tests_changed")]
    lines += [f"- {e['task']} 动了卡里 files 没写的文件：" + "、".join(f"`{f}`" for f in e["extra_files"]) for e in work if e.get("extra_files")]
    early = Counter()
    for e in work:
        early.update(e.get("touched_code") or {})
        lines += [f"- {b} 有 {len(c['passed'])} 个情形在红灯时一上来就过了，看它们测没测到东西：" + "、".join(c["passed"]) for b, c in (e.get("cases") or {}).items() if c.get("passed")]
    if early:
        lines.append("- 注意：还在 red（写失败的测试）的时候，业务代码也动了：" + "、".join(f"`{f}`（加了 {n} 行）" for f, n in sorted(early.items())) + "。几行是空的实现，很多行就是先写了代码")
    removed = []
    for name, base, head in files:
        if is_test(state, name):
            diff = project.git("diff", "-U0", "--no-renames", base, head, "--", name).text
            removed += [f"{name}: {line[1:]}" for line in diff.splitlines() if line.startswith("-") and not line.startswith("---") and line[1:].strip()]
    removed += [line for e in work for line in e.get("weakened") or [] if line not in removed]  # 这一段里先加、后来又改掉的，上面的 diff 看不到
    lines.append("- 测试里被改掉或删掉的旧行：" + ("没有" if not removed else f"{len(removed)} 行，逐条看有没有改弱"))
    if removed:
        lines += ["", "```text", *removed[:200], "```", ""]
    return lines


def is_test(state, name):
    """测试目录里的都算，包括辅助文件：改弱辅助文件也能让测试变松。"""
    for layer in state.package.layers().values():
        for pattern in layer["files"]:
            top = pattern.split("/")[0]
            if matches(name, [pattern]) or ("*" not in top and name.startswith(top + "/") and not matches(name, state.package.commands().get("code") or [])):
                return True
    return False


# ---- 收结果 ----

def collect(project, state, subject):
    current, problems, missing, got = state.reviews[subject], [], [], []
    for role, event in state.pending(current):
        path = project.construction / event["dirs"][role] / "RESULT.json"
        if not path.is_file():
            missing.append(project.rel(path))
            continue
        found, result = read_result(project, path, role, event["commit"], event.get("pages", {}).get(role) or [], state.package.core())
        if not found:
            found = [Refuse("评审没过", what, project.rel(path), fix) for what, fix in score.judge(state, subject, current["round"], role, event.get("ruling"), result)]
        if found:
            problems += found
            continue
        must = [f"{f['id']} {f['what']}" for f in result["findings"] if f["level"] == "must"]
        should = [{k: str(f[k]) for k in ("id", "where", "what")} for f in result["findings"] if f["level"] == "should"]
        if should:
            project.remind(f"{role} 建议改（不拦）：" + "；".join(f"{f['id']} {f['what']}" for f in should))
        for x in result["booked"]:
            project.remind(f"{x['where']} 修了两轮还不到 3 分，转成建议记账：{x['what']}")
        got.append((role, event, result["verdict"], must, should + result["booked"], result["pages"]))
        for page, row in result["pages"].items():  # 后一份拿它比
            state.scores[page] = score.merge(state.scores.get(page), row, subject, current["round"], role, event.get("ruling"))
    for role, event, verdict, must, should, pages in got:
        project.log("review", ok=verdict == "pass", task=subject, round=current["round"], role=role, verdict=verdict, must=must, should=should, pages=pages, ruling=event.get("ruling"), tree=event["tree"],
                    seen=project.tree(), commit=event["commit"], dir=event["dirs"][role])
    if problems:
        raise Refusals(problems)
    if missing:
        raise Refuse("评审没过", "评审还没交回结果", "、".join(missing), "把同一目录的 REQUEST.md 交给一个新会话，等它写出 RESULT.json，再运行一次")
    project.save_records(f"{subject} review {current['round']}")
    state = State(project)
    if state.failed_roles(subject):
        raise not_yet(project, state, subject)
    drop_clones(project, subject)
    return f"{subject} 第 {current['round']} 轮评审过了。"


def read_result(project, path, role, commit, pages=(), core=()):
    """返回 (问题, 结果)。格式问题让评审的人自己改。"""
    spot, problems = project.rel(path), []

    def bad(what, fix):
        problems.append(Refuse("评审没过", what, spot, fix))

    try:
        result = json.loads(path.read_text(encoding="utf-8"))
        checked, findings = result.get("checked") or [], result.get("findings") or []
        if not isinstance(checked, list) or not isinstance(findings, list) or not all(isinstance(x, dict) for x in checked + findings):
            raise ValueError("checked 和 findings 要是数组，里面是对象")
    except (ValueError, AttributeError) as error:
        bad(f"RESULT.json 读不出来：{error}", "照 REQUEST.md 里的格式重写")
        return problems, None
    if result.get("role") != role:
        bad(f"role 写的是 {result.get('role')!r}，应该是 {role}", "改成这份请求的角色")
    said = str(result.get("commit") or "")
    if len(said) < 7 or not commit.startswith(said):
        bad(f"评的提交是 {said or '（没写）'}，要评的是 {commit}", "在请求里写的那个提交上重新查一遍")
    if result.get("verdict") not in ("pass", "changes"):
        bad(f"verdict 写的是 {result.get('verdict')!r}", "只能写 pass 或 changes")
    real = [c for c in checked if str(c.get("what") or "").strip() and str(c.get("command") or c.get("action") or "").strip() and str(c.get("result") or "").strip()]
    if len(real) < 3:
        bad(f"动手查的记录只有 {len(real)} 条是完整的，至少要三条", "每条写清 what、command（命令或操作）、result，要真的做过")
    for i, f in enumerate(findings, 1):
        if not all(str(f.get(k) or "").strip() for k in ("id", "where", "what")) or f.get("level") not in ("must", "should"):
            bad(f"第 {i} 条发现写得不全", "要有 id、level（must 或 should）、where、what、repro、expected")
        elif not place_exists(project, commit, str(f["where"])):
            bad(f"{f['id']} 指的位置不存在：{f['where']}", "写成 文件:行，用干净克隆里真有的文件和行号")
    musts = [f for f in findings if f.get("level") == "must"]
    if result.get("verdict") == "pass" and musts:
        bad(f"有 {len(musts)} 条 must，却写了 pass", "写成 changes；或者确认它不是必须改的，改成 should")
    if result.get("verdict") == "changes" and not findings:
        bad("写了 changes，却没有一条发现", "写清要改什么；没有要改的就写 pass")
    found, scores = score.read(project.construction / "shots", pages, core, result.get("pages")) if pages else ([], {})
    for what, fix in found:
        bad(what, fix)
    result["findings"], result["pages"] = findings, scores
    return problems, result


def place_exists(project, commit, where):
    found = re.fullmatch(r"(.+?)(?::(\d+)(?:-(\d+))?(?::\d+)?)?", where.strip())
    name, first, last = found.group(1), int(found.group(2) or 1), int(found.group(3) or found.group(2) or 1)
    shown = project.git("show", f"{commit}:{name}", check=False)
    if shown.returncode != 0 or shown.stdout.startswith(b"tree "):
        return False
    return 1 <= first <= last <= max(len(shown.stdout.splitlines()), 1)


def need_review(project, state, subject):
    got = state.review_state(subject, project.tree())
    if got == "pass":
        return
    if got == "changes":
        raise not_yet(project, state, subject)
    what = {"none": "还没有评审", "waiting": "评审还没交回，或者交回后没有核对", "again": "改过之后还没有再评"}[got]
    raise Refuse("评审没过", f"{subject} {what}", f"construction/reviews/{subject}/", "运行 " + project.command(f"review {subject}"))


def drop_clones(project, subject):
    base = scratch(project, "x").parent
    for path in base.glob(f"review-{subject}-*") if base.is_dir() else []:
        discard(path)


def audit(project):
    from work import ready_to_test
    state = ready_to_test(project)
    project.need_clean()
    tree = project.tree()
    if not state.all_closed() or not state.current(state.verify, tree) or not state.current(state.rehearse, tree):
        raise Refuse("没通过", "终审之前，要先收口全部 START，并在当前代码上跑过 verify 和 rehearse", "construction/PROGRESS.md", project.command("next"))
    return ask_or_collect(project, state, "audit")
