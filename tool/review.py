"""派评审、收结果、核对。证明不了评审真的是另一个会话，只保证它动手查过。"""
from __future__ import annotations

import json
import re
import shlex
from collections import Counter

import modules
import score
import settled
import tries
from base import TOOL, Refusals, Refuse, matches, to_json
from plan import ATTACKED, Package
from runner import chosen, clone, discard, environment, scratch
from state import State, passed, waits_line

EXAMPLE = {"role": "", "commit": "", "verdict": "pass 或 changes",
           "checked": [{"what": "查了什么", "command": "跑的命令或做的操作", "result": "看到的结果"}],
           "findings": [{"id": "F1", "level": "must 或 should", "where": "文件:行", "what": "哪里不对", "repro": "怎么重现", "expected": "应该怎样"}]}


# 大包的整包评审拆成三份，话术是同一份：名字 → (看哪一面, 只看什么)
FACES = {
    "sources": ("对原文", "从 `sources/` 往包里对，每一章都要抽到：要求、数字、例外还在不在，`package/explore/background.json` 里的是不是真的只是背景，算例算得对不对。不用拿卡写测试，不用走页面"),
    "cards": ("拿卡开工", "只凭任务卡、`show T-…` 打印的和卡上点名的小节，写不写得出第一条测试，每个模块都要抽到；接口、库表、命令、计划、交接、几路能不能同时做。不读 `sources/`，免得替卡补上它没写的"),
    "pages": ("走页面和旅程", "打开 Demo 把每条旅程走到头，跨模块的先走；按钮、接口、表、页面上的结果连得上吗，状态、文案、叫法、同一个数在几页里一样吗，`package/design/rules.json` 里要人看的那几条。不用逐段对原文，不用拿卡写测试"),
}


REVIEWERS = ("product", "look", "engineering", "security", "performance")  # 话术是 roles/reviewer-<路>.md


def spread(state, subject):
    """这一轮：(一共看哪几块, {哪一路: 要从头看的块})。

    第 2 轮起只派上一轮没过的；终审过了以后代码又变，只请 final-auditor 看改动，后来又加了没人看过的块，再加上看它的那几路。"""
    previous, package, every = state.reviews.get(subject), state.package, [u for s in state.plan for u in state.unit_ids(s)]
    if not state.project.building:
        roles = state.failed_roles(subject) if previous else list(FACES) if subject == "package" and modules.big(package) else ["package-auditor"]
        return [], dict.fromkeys(roles, [])
    if subject == "audit":
        roles = state.failed_roles(subject) or ["final-auditor"] if previous else \
            [*(["product"] if package.pages() or package.has_surfaces() else []), "engineering", *(["security"] if any(r & ATTACKED for r in package.risks().values()) else []), "final-auditor"]
        return every, {**dict.fromkeys(roles, []), **state.unseen(every)}
    if previous:
        return previous["asked"]["units"], dict.fromkeys(state.failed_roles(subject), [])
    if subject in state.units:
        units = state.with_skeleton([subject])  # 每一路都连骨架一起看：登录、权限的底子在那里
        return units, {role: units for role, when in state.table[subject].items() if when == "now"}
    return state.stage(state.starts[subject])


def role_file(project, role):
    role = "package-auditor" if role in FACES else role
    name = f"reviewer-{role}.md" if role in REVIEWERS else f"{role}.md"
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
        from work import ready_to_test
        state = ready_to_test(project)
        reviewable(project, state, subject)
        if state.review_state(subject, "") in ("none", "again"):
            need_closed(project, state, subject)
            project.need_clean()
    return ask_or_collect(project, state, subject)


def need_closed(project, state, subject):
    """要看的块都收口了；START 里收口就评的块，自己那次也过了。"""
    from work import need_units
    if subject in state.starts:
        need_units(project, state, state.starts[subject])
    left = [u for u in (state.with_skeleton([subject]) if subject in state.units else []) if not state.unit_closed(state.units[u])]
    if left:
        raise Refuse("没通过", f"还没收口：{'、'.join(left)}", "construction/PROGRESS.md", "先收口。" + project.command("next"))


def reviewable(project, state, subject):
    """这个编号能不能单独评。不能，就说清它什么时候评。"""
    def no(what, fix):
        raise Refuse("断链", f"{subject} 不单独评：{what}", "package/plan.json", fix)
    last, late = state.plan[-1], "终审已经开始了，由终审的下一轮看"
    if subject in state.starts:
        start = state.starts[subject]
        if subject in state.reviews or state.reviewed_alone(start):
            return
        if start is last:
            no("它是最后一个 START，终审就是它的评审", project.command("next"))
        if "audit" in state.reviews:
            no(late, project.command("next"))
        if start is state.plan[0]:
            no(f"它只有骨架，跟样板块 {state.package.sample()} 一起评", "到时候运行 " + project.command(f"review {state.package.sample()}"))
        no("它的每块都评过了，后来也没改", "收口它：" + project.command(f"close {subject}"))
    if subject in state.units:
        if state.alone(subject):
            return
        start, sample = state.start_of(subject), state.package.sample()
        roles = "、".join(state.table[subject])
        if start is state.plan[0] and sample:
            no(f"它是骨架，跟样板块 {sample} 一起评", "到时候运行 " + project.command(f"review {sample}"))
        if "audit" in state.reviews:
            no(late, project.command("next"))
        if subject in state.covered:
            no(f"它在 {state.covered[subject]['task']} 的评审里看过了", project.command("next"))
        if start is last:
            no(f"它在最后一个 START，由终审看（{roles}）", project.command("next"))
        no(f"收口就评的只有样板块和要 security 的，它等阶段末跟 {start['id']} 一起评（{roles}）", f"{start['id']} 的每块都收口以后运行 " + project.command(f"review {start['id']}"))
    home = next((u["id"] for u in state.units.values() if subject in u["tasks"]), None)
    if home:
        raise Refuse("断链", f"评审按块和 START 做，不单独评一张卡 {subject}", "package/plan.json", f"它在 {home}。" + project.command("next"))
    raise Refuse("断链", f"计划里没有 {subject}", "package/plan.json", "写计划里有的：" + "、".join([*state.starts, *(u for u in state.units if state.alone(u))]))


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
    bad = [r for r in current["results"].values() if not passed(r)]
    where = "、".join(f"construction/{r['dir']}/RESULT.json" for r in bad)
    fix = "改好再送一轮"
    if subject in state.starts or subject in state.units:
        fix = "归到各自的卡，重开来改：" + project.command('reopen T-… "F1 …"') + "（只改写法就加 --tidy），关掉以后再送一轮"
    if any(r["role"] in current["ruling"] for r in bad):
        fix = "裁过了，还是要改。" + fix
    else:
        fix += "。不同意某条，就把理由写进同一目录的 DISPUTE.md，再运行一次 review"
    if subject == "audit":
        fix = "原来某张卡的毛病，重开那张卡来改：" + project.command('reopen T-… "F1 …"') + "；清单里没有的行为，先运行 " + project.command('change begin "终审的发现"') + "，加进最相关的卡；真是一块新东西才开新卡。不同意某条，就写 DISPUTE.md 再运行一次 audit"
    must, untried = [m for r in bad for m in r["must"]], [f"{r['role']} 的 {x['item']}（{x['why']}）" for r in bad for x in r.get("not_tried") or []]
    if untried and not must:
        fix = "把挡路的解决了，再运行一次 " + project.command("audit" if subject == "audit" else f"review {subject}") + "，下一轮只试这几条"
    what = [f"还有没解决的 must：{'、'.join(must)}" if must else "", f"还有没试成的：{'；'.join(untried)}" if untried else ""]
    return Refuse("评审没过", f"{subject} " + ("；".join(x for x in what if x) or "评审要求修改"), where, fix)


# ---- 写请求 ----

def folder_name(subject, number, role):
    return f"audit/{number}-{role}" if subject == "audit" else f"reviews/{subject}/{number}-{role}"


class Job:
    """一路评审这一轮的活：new 从头看的块，late 评过以后又改的块，pages 要打分的页，items 一定要试的。"""

    def __init__(self, state, subject, number, role, units, new):
        self.new, first = new, number == 1 and state.project.building
        stage, audit = subject in state.starts, subject == "audit"
        self.late = [u for u in units if u not in new and state.changed(u)] if first and stage and role in ("product", "engineering") else []
        # 旅程：阶段末走整个 START 的，终审走最后一个 START 的，再加上还没人看过的
        walked = state.unit_ids(state.starts[subject]) if first and stage else state.unit_ids(state.plan[-1]) if first and audit else []
        self.walked = [u for u in units if u in {*new, *walked}] if role == "product" else []
        self.pages = score.to_score(state, subject, role, [*new, *self.late])
        self.items = tries.listed(state, subject, role, new, self.walked, whole=first and audit)


def ask(project, state, subject):
    previous = state.reviews.get(subject)
    number, (units, new) = (previous["round"] + 1 if previous else 1), spread(state, subject)
    roles = [r for r in (*REVIEWERS, "final-auditor", "package-auditor", *FACES) if r in new]
    if number > 3:
        project.remind(f"{subject} 这是第 {number} 轮评审了。看看是不是卡太大，或者规格本身没说清")
    head, dirs, jobs = project.head(), {role: folder_name(subject, number, role) for role in roles}, {role: Job(state, subject, number, role, units, new[role]) for role in roles}
    drop_clones(project, subject)
    for role in roles:
        target = clone(project, head, scratch(project, f"review-{subject}-{number}-{role}"))
        project.write(project.construction / dirs[role] / "REQUEST.md", request(project, state, subject, role, number, head, target, dirs[role], jobs[role]))
    project.log("review-asked", task=subject, round=number, roles=roles, dirs=dirs, units=units, new=new, pages={r: j.pages for r, j in jobs.items()}, items={r: j.items for r, j in jobs.items()},
                tree=project.tree(), commit=head)
    where = "\n".join(f"  construction/{d}/REQUEST.md" for d in dirs.values())
    return f"第 {number} 轮评审请求写好了，每份交给一个新会话：\n{where}\n它们写出 RESULT.json 之后，再运行一次这条命令。"


def ask_ruling(project, state, subject, role):
    result = state.reviews[subject]["results"][role]
    number, head = state.reviews[subject]["round"], project.head()
    folder, job = result["dir"] + "-ruling", Job(state, subject, number + 1, role, [], [])
    target = clone(project, head, scratch(project, f"review-{subject}-{number}-{role}-ruling"))
    text = f"""# 裁一次分歧：{subject}

施工方不同意上一份评审里的某条发现。你是另一个新会话，只裁这件事。

- 上一份评审：{project.construction / result['dir'] / 'RESULT.json'}
- 施工方的理由：{project.construction / result['dir'] / 'DISPUTE.md'}

自己动手重现有争议的那几条。施工方对，verdict 写 pass；要改，写 changes，还要改的那几条照旧写成 must。
""" + "\n".join(job_lines(project, state, subject, number, job, role, folder, again=True) + ["", ""]) + how_to(project, state, role, head, target, folder, job)
    project.write(project.construction / folder / "REQUEST.md", text)
    project.log("review-asked", task=subject, round=number, ruling=role, roles=[role], dirs={role: folder}, pages={role: job.pages}, items={role: job.items}, tree=project.tree(), commit=head)
    return f"请另一个新会话来裁：construction/{folder}/REQUEST.md。它写出 RESULT.json 之后，再运行一次这条命令。"


def job_lines(project, state, subject, number, job, role, folder, again=False):
    """要编号试的、要打分的。编号的单子另写一份。"""
    path = project.construction / folder / "CHECKLIST.md"
    if job.items:
        project.write(path, tries.sheet(subject, role, job.items))
    return tries.lines(job.items, path, role, again) + score.lines(state, subject, number, job.pages, project.construction / "shots")


def how_to(project, state, role, head, target, folder, job=None):
    """怎么跑起来、结果写到哪、格式是什么。"""
    commands, lines = state.package.commands(), []
    if project.building:
        env = environment(project)
        lines = ["## 怎么把项目跑起来", "", "```sh", f"cd '{target}'"] + [f"export {k}={v}" for k, v in env.items()]
        lines += [commands[k] for k in ("install", "services", "check", "build") if commands.get(k)]
        if commands.get("open"):
            lines.append(f"{commands['open']}    # 打开系统自己用；会打印网址和账号，按 Ctrl-C 停")
        lines += [how_to_run(project, state.package, name, layer) for name, layer in state.package.layers().items()] + ["```", ""]
    example = dict(EXAMPLE, role=role, commit=head)
    if job and job.items:
        example["checked"] = [{**EXAMPLE["checked"][0], "covers": list(job.items)[:1]}]
        example["not_tried"] = [{"item": "没试成的编号", "why": "为什么；都试成了就写 []"}]
    if job and job.pages:
        example["pages"] = [{"page": p, "scores": [], "worst": "", "fix": ""} for p in job.pages]
    return "\n".join(lines) + f"""
## 结果写到哪

干净克隆在 `{target}`，随便动手，改坏也没关系；主仓库只读。
结果写到 `{project.construction / folder / 'RESULT.json'}`，格式：

```json
{to_json(example)}```

- `checked` 至少三条，每条写清跑了什么、看到什么。只读代码不算。
- `where` 写成 `文件:行`，要真的存在；说的是“缺了什么”，就指向应该写它的那个文件。
- 没有 must、也没有没试成的，就写 pass，有 should 也写 pass。
"""


def how_to_run(project, package, name, layer):
    """评审自己跑一层测试：写了 in 的进那个目录，尺寸和这一层自己的文件也给上，和工具自己跑的一样。用括号包着，几行接着跑也各在各的目录。"""
    mine = [f for f in project.files() if matches(f, layer["files"]) and not f.startswith(("package/", "construction/"))]
    if not mine:
        return f"# {name} 层：这一层还没有测试"
    sizes = package.sizes_for(name) if layer["kind"] == "playwright" else ""
    ready = ([f"cd {shlex.quote(layer['in'])}"] if layer.get("in") else []) + ([f"export ORDEXA_SIZES={sizes}"] if sizes else [])
    return f"({' && '.join([*ready, layer['run']])}{chosen(layer, mine)})    # {name} 层；只跑几个文件，就只留那几个文件名"


def request(project, state, subject, role, number, head, target, folder, job):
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
        lines += [f"- 评什么：只看核心页面 {'、'.join(job.pages) or '里上一轮的 must'}。照这一页要办的事自己用一遍，自己打分；别的页面和代码有别的会话在看"]
        cards = [t for t in state.cards(job.new or state.reviews[subject]["asked"]["units"]) if set(job.pages) & set(state.tasks[t].card["pages"])]
        lines += ["- 做出这几页的卡：" + "、".join(f"`package/tasks/{t}.md`" for t in cards)] if cards else []
    elif role == "security" and subject == "audit" and number == 1:
        lines += ["- 评什么：把整个系统再攻一次。每块各自攻过了，专找几块合起来才有的洞：这一块放进来的，到那一块成了钱、权限或数据", f"- 提交范围：`git diff {first_commit(project)[:12]} {head[:12]}`，从收到包到现在的全部"]
    else:
        lines += [f"- 评什么：{names(state, [*job.new, *job.late, *(u for u in job.walked if u not in (*job.new, *job.late))]) or (names(state, [subject]) if number > 1 else '后来的改动')}"]
    if role == "product" and project.building and state.package.has_surfaces():
        paged, faces = state.package.typed([state.tasks[t].card for t in (state.tasks if subject == "audit" else state.cards(job.new or state.reviews[subject]["asked"]["units"]))])
        how = "这几个面没有页面，另外看：" if paged else "这里没有页面，话术里说用浏览器的，换成这样："
        ways = "；".join(f"{r.get('title') or r['id']}：{r.get('enter', '')}" for r in faces)
        lines += [f"- {how}在一个干净地方，只看帮助、README、文档，照着从头用一次。从哪进来：{ways}", "- 帮助说得清吗，每种报错的原话看完知不知道下一步，文档照抄能不能成"] if faces else []
    if subject == "audit":
        lines += [f"- 最后的全量：`construction/{state.verify['run']}`；部署演练：`construction/{state.rehearse['run']}`" + (f"（上一版：{state.rehearse['previous_name']}）" if state.rehearse.get("previous_name") else "")]
        lines += [f"  - {note}" for note in state.rehearse.get("notes") or []]
    lines.append(f"- 提交：`{head}`")
    if number > 1:
        if not job.new or role in state.failed_roles(subject):
            lines += again_lines(project, state, subject, role, head, job.new)
        if job.new and role != "look":
            lines += unit_lines(project, state, job.new, head, "后来加的，")
    elif project.building:
        if job.new and role != "look":
            lines += unit_lines(project, state, job.new, head)
        if subject == "audit":
            lines += later_lines(project, state, head, "前面各 START 评审之后又改过的", [u for s in state.plan for u in state.unit_ids(s)])
        elif job.late:
            lines += later_lines(project, state, head, "这几块评过了，只看评审之后又改过的", job.late)
    seams = [b for t in state.tasks.values() if t.closed for b in t.behaviors if state.waits(b)] if project.building else []
    if seams:
        lines += ["", f"- 接头测试 {waits_line(state, seams)}：对方还没做好，它现在红着是对的，不算问题；等对方合进来会再跑"]
    if role in ("engineering", "final-auditor") and (number == 1 or job.new):
        lines += helper_lines(project, state)
    if project.building and role == "engineering" and (number == 1 or job.new):
        said = {b: c["said"] for t in state.cards([*job.new, *job.late]) for e in state.work_of(t) if e["event"] == "red" for b, c in (e.get("cases") or {}).items() if c.get("said")}
        lines += ["", "- 这几条红灯是工具靠字认的，请看一眼是不是真停在断言上："] + [f"  - {b} {x}" for b, x in said.items()] if said else []
    if project.building and role in ("product", "look", "final-auditor") and state.package.browser_pages():
        mine = [t for t in state.tasks if subject == "audit"] or state.cards(state.reviews[subject]["asked"]["units"] if number > 1 else [*job.new, *job.late, *job.walked])
        lines += page_lines(project, state, set(job.pages) if role == "look" else {p for t in mine for p in state.tasks[t].card["pages"]})
    cards = None if subject == "audit" else state.cards(state.reviews[subject]["asked"]["units"] if number > 1 else [*job.new, *job.late, *job.walked]) if project.building else []
    phone, speed = ({} if not project.building else state.evidence(kind, cards) for kind in ("phone", "speed"))
    if phone:
        lines += ["", "- 这几条测试里，手机是测试替它答的，只说明代码接住了这个回答，不说明手机真的这样答：" + "；".join(f"{b} {'，'.join(said)}" for b, said in phone.items())]
    if speed and role in ("performance", "final-auditor"):
        lines += ["", "- 测试量到的数，自己再量一遍，别照抄："] + [f"  - {b} {'；'.join(said)}" for b, said in speed.items()]
    lines += job_lines(project, state, subject, number, job, role, folder, again=not job.new and number > 1)
    return "\n".join(lines) + "\n\n" + how_to(project, state, role, head, target, folder, job)


def names(state, idents):
    """几块、几个 START 的名字；整个 START 都在，就只说 START。"""
    out = []
    for start in state.plan:
        units = state.unit_ids(start)
        if start["id"] in idents or all(u in idents for u in units):
            out.append(f"{start['id']}「{start.get('title', '')}」")
        else:
            out += [f"{u}「{state.units[u].get('title', '')}」" for u in units if u in idents]
    return "、".join(out)


def helper_lines(project, state):
    """项目里的页面助手和包里带的不一样：不拦，请评审看放松了什么。考试只考得出两三种毛病。"""
    home, out = "package/starter/tests/support", []
    if not (project.root / home / "page.ts").is_file():
        return []
    given = {f: twin for twin, name in (("axe.ts", "expectNoA11yViolations"), ("page.ts", "checkState")) for f in state.helpers_with(name)}
    for name in state.helpers():
        twin = f"package/starter/{name}" if (project.root / "package/starter" / name).is_file() else f"{home}/{given[name]}" if name in given else ""
        if not twin:
            out.append(f"- `{name}`：助手引进来的，包里没有这一份，整份看")
        elif (project.root / twin).read_bytes() != (project.root / name).read_bytes():
            out.append(f"- `git diff --no-index {shlex.quote(twin)} {shlex.quote(name)}`")
    return ["", "## 页面助手和包里带的不一样", "", "页面查得严不严全看它们，考测试工具考不出每一种放松。逐行说出每处改动放松了什么：少查了哪条规则、哪种宽度、哪个元素，写进 `checked`；放松了又说不出必须这样的理由，就写 must。", "", *out] if out else []


def page_lines(project, state, pages):
    """页面规则的提醒，每页每个状态只看最近一次查的；同一条规则、同一页一行。截图不在 git 里，克隆里没有，写主仓库的位置。"""
    latest = {}
    for e in state.events:
        if e.get("ok") and e.get("rules"):
            latest.update({tuple(key): [] for key in e["rules"]["checked"]})
            for row in e["rules"]["rows"]:
                latest[row["page"], row["state"]].append(row)
    merged, down = {}, []
    for (page, _), rows in sorted(latest.items()):
        for row in rows if page in pages else ():
            if row["rule"] == "server-error":
                down.append(f"  - {page} “{row['state']}”：{row['what']}")
            else:
                merged.setdefault((page, row["rule"]), []).append(row)
    lines = ["", "## 页面规则", "", f"- 截图：`{project.construction / 'shots'}/<页面编号>/<状态>-<角色>-<宽度>.jpg`，没写角色的不带那一截；宽度{state.package.told_sizes([p for p in state.package.browser_pages() if p in pages] or list(state.package.browser_pages())[:1])}，只留最近一次。几个角色看到的不一样，都要看",
             "- 要改的都改完了。下面是只提醒、没有拦的，对着截图看哪些该改：" if merged else "- 要改的都改完了，也没有提醒"]
    if down:
        lines[4:4] = ["- 这几个状态是按服务出错扫的，测试里写明了。逐个看截图，应该是设计里的出错页，说清出了什么事、接下来怎么办；是框架自带的那张就写 must：", *down]
    drawn = {page: (word, found) for page in sorted(pages) for word, folder in (("原型", "design/proto"), ("定稿图", "design/look")) if (found := state.package.pictures(folder, page))}
    lines[4:4] = ["- 对着看的图：" + "；".join(f"{page} {word} " + "、".join(f"`package/{f}`" for f in found[:6]) + (f" 等 {len(found)} 张" if found[6:] else "") for page, (word, found) in drawn.items())] if drawn else []
    lines += [f"  - {page} [{rule}] " + "、".join(f"{r['state']} {r['count']} 处" for r in rows) + f"。例如 {rows[0]['what']}" for (page, rule), rows in list(merged.items())[:30]]
    return lines + ([f"  - 还有 {len(merged) - 30} 行"] if len(merged) > 30 else [])


def unit_lines(project, state, units, head, which=""):
    """从头看这几块：全部卡、旅程，和它们的改动。"""
    lines, risks, mine = ["", f"## {which}要看的块和卡", ""], state.package.risks(), state.cards(units)
    for ident in units:
        unit, start = state.units[ident], state.start_of(ident)
        lines.append(f"- {ident}「{unit.get('title', '')}」（{start['id']}「{start.get('title', '')}」），旅程 {'、'.join(unit.get('journeys', [])) or '没有'}（全部行为、接口、库表用 `{project.command('show ' + ident)}` 打印）")
        for t in sorted(unit["tasks"], key=lambda t: not risks[t] & ATTACKED):
            card = state.tasks[t].card
            lines.append(f"  - `package/tasks/{t}.md` {card['title']}" + (f"（risk: {card['risk']}）" if risks[t] else ""))
    base = base_of(project, state, mine)
    commits, every, hands = commits_of(project, base, head, mine), commits_of(project, base, head, state.tasks), settled.of(project, state, units, base, head)
    lines += ["", f"## {which}改动", ""]
    if len(commits) == len(every):
        return lines + [f"- 提交范围：`git diff {base[:12]} {head[:12]}`"] + [f"- {row}" for hand in hands for row in hand.lines()] + work_lines(project, state, mine, 0, [(base, head)], hands)
    lines += [f"- 提交范围：`git diff {base[:12]} {head[:12]}`，里面夹着别的块的提交，要看的是这些："] + [f"  - `git show {c[:12]}` {title}" for c, title in commits] + [f"  - {row}" for hand in hands for row in hand.lines()]
    return lines + work_lines(project, state, mine, 0, [(c + "^", c) for c, _ in commits], hands)


def base_of(project, state, cards):
    """改动从哪算起：动手做这几张卡之前，最近一次送评审的提交；还没送过，就是收到的包。"""
    begun = min((state.work_of(t)[0]["n"] for t in cards if state.work_of(t)), default=0)
    asked = [e for e in state.events if e["event"] == "review-asked" and not e.get("ruling") and e["n"] < begun]
    return asked[-1]["commit"] if asked else first_commit(project)


def again_lines(project, state, subject, role, head, fresh):
    """第 2 轮起：只核对。改动从这一路上次看的那一刻算起，按提交列，不混进别的 START 的，也不混进 fresh：它们另有一段。"""
    since, result = state.asked.get((subject, role)), state.answered.get((subject, role))
    if role in state.failed_roles(subject):
        title = "## 这一轮只核对上一轮的 must" if result["must"] or not result.get("not_tried") else "## 这一轮只试上一轮没试成的"
        lines = ["", title, "", *(f"- {m}" for m in result["must"]), f"- 上轮结果：`{project.construction / result['dir'] / 'RESULT.json'}`",
                 "- 逐条重新动手确认，再看为它们改的地方有没有带出新问题"]
    else:
        lines = ["", "## 这一轮只看改动", "", "- 上次通过以后，代码又变了", f"- 上次结果：`{project.construction / result['dir'] / 'RESULT.json'}`"]
    lines += ["- 另外的新发现，只有会丢数据、越权、算错、用不了的才写 must，其余写 should", "", "## 改动", ""]
    if not project.building:
        return lines + [f"- `git diff {since['commit'][:12]} {head[:12]} -- package`"]
    apart = state.cards(fresh)
    cards = [t for t in (state.tasks if subject == "audit" else state.cards(state.reviews[subject]["asked"]["units"])) if t not in apart and any(e["n"] > since["n"] for e in state.work_of(t))]
    commits = commits_of(project, since["commit"], head, cards)
    hands = settled.of(project, state, [u for u, unit in state.units.items() if set(unit["tasks"]) & set(cards)], since["commit"], head)
    lines += [f"- `git show {commit[:12]}` {title}" for commit, title in commits] + [f"- {row}" for hand in hands for row in hand.lines()] or ["- 没有代码改动"]
    return lines + work_lines(project, state, cards, since["n"], [(commit + "^", commit) for commit, _ in commits], hands)


def later_lines(project, state, head, title, units):
    """已经评过的块，请求写出以后又改过的卡：过了就是过了，留到阶段末、终审一起看。"""
    lines = ["", f"## {title}", ""]
    for unit in [u for u in units if u in state.looked]:
        asked = state.looked[unit]
        for t in state.cards([unit]):
            work = [e for e in state.work_of(t) if e["n"] > asked["n"]]
            if work:
                commits = [c for c, _ in commits_of(project, asked["commit"], head, [t], only=True)]
                files = [f for c in commits for f in changed(project, c + "^", c)]
                why = [e["why"] for e in work if e["event"] == "reopen"] + [e["why"] for e in state.events if e["event"] == "change-end" and e["n"] > asked["n"] and t in e["tasks"]]
                lines.append(f"- {state.start_of(unit)['id']} › {unit} 的 `package/tasks/{t}.md`：{'；'.join(why) or '新加的卡'}。文件：" + ("、".join(f"`{f}`" for f in dict.fromkeys(files)) or "没有")
                             + "".join(f"\n  - `git show {c[:12]}`" for c in commits))
        for hand in settled.of(project, state, [unit], asked["commit"], head):
            lines += [f"- {state.start_of(unit)['id']} › {row}" for row in hand.lines()] + [f"  - 测试里没了的旧行：`{name}: {row}`" for name, row in hand.lost if is_test(state, name)]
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


def work_lines(project, state, cards, after, spans, hands=()):
    """评审要知道的：改了哪些文件、重开的原因、红灯时的异常、旧测试被改掉的行。hands：手工解过冲突的合并提交。"""
    work = [e for t in cards for e in state.work_of(t) if e["n"] > after]
    files = [(name, base, head) for base, head in spans for name in changed(project, base, head)]
    lines = ["- 改了哪些文件：" + ("、".join(f"`{f}`" for f in dict.fromkeys([name for name, _, _ in files] + [f for hand in hands for f in hand.files])) or "没有")]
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
    removed += [row for row in dict.fromkeys(f"{name}: {line}" for hand in hands for name, line in hand.lost if is_test(state, name)) if row not in removed]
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
        big = [p.name for p in sorted(path.parent.iterdir()) if p.suffix.lower() in score.PICTURES and p.stat().st_size > score.HEAVY]
        if big:  # 证据跟着 construction/ 进 git
            project.remind(f"{project.rel(path.parent)}/ 里的 {'、'.join(big)} 超过 1 MB，要进 git 的，存小一点的 jpg")
        found, result = read_result(project, path, role, event["commit"], event.get("pages", {}).get(role) or [], state.package.core(), event.get("items", {}).get(role) or {})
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
        if should and result["verdict"] == "changes" and passed({**result, "must": must}):
            project.remind(f"{role}：{'、'.join(f['id'] for f in should)} 都是建议，没有 must，这一份算过")
        got.append((role, event, must, should + result["booked"], result["pages"], result["not_tried"]))
        for page, row in result["pages"].items():  # 后一份拿它比
            state.scores[page] = score.merge(state.scores.get(page), row, subject, current["round"], role, event.get("ruling"))
    for role, event, must, should, pages, untried in got:
        fine = passed({"must": must, "not_tried": untried})
        project.log("review", ok=fine, task=subject, round=current["round"], role=role, verdict="pass" if fine else "changes", must=must, should=should, pages=pages, not_tried=untried, ruling=event.get("ruling"), tree=event["tree"],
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


def read_result(project, path, role, commit, pages=(), core=(), items=None):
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
    wrong, untried = tries.read(items or {}, real, result.get("not_tried") or [])
    for what, fix in wrong:
        bad(what, fix)
    if result.get("verdict") == "pass" and untried:
        bad(f"有 {len(untried)} 条没试成（{'、'.join(x['item'] for x in untried)}），却写了 pass", "写成 changes；或者想办法试成了再写 pass")
    if result.get("verdict") == "changes" and not findings and not untried:
        bad("写了 changes，却没有一条发现", "写清要改什么；没有要改的就写 pass")
    found, scores = score.read(project.construction / "shots", path.parent, pages, core, result.get("pages")) if pages else ([], {})
    for what, fix in found:
        bad(what, fix)
    result["findings"], result["pages"], result["not_tried"] = findings, scores, untried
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
