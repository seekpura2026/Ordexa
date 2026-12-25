"""几路同时写：开一路、在一路里跟上主线、合进来。一路是一块业务，一个分支 line/U-03，一份 git worktree。"""
from __future__ import annotations

import contextlib
import fcntl
import json
import re
import shutil
import tempfile
from pathlib import Path

from base import Project, Refusals, Refuse, Usage, matches, sha, write_file
from lines import WHOLE
from lines import of as lines_of_plan
from plan import changed_files
from runner import Recorder, clone, discard, scratch
from state import State, result_paths, waits_line

LOG, PAGE = "construction/log.jsonl", "construction/PROGRESS.md"
QUIET = ("-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false")   # 合并是工具做的，不跑项目自己的钩子
MAIN_ONLY = {"review", "merge", "close", "verify", "rehearse", "audit", "change", "pack"}
WORKING = {"red", "green", "refactor", "done", "proof", "reopen"}
READING = {"next", "status", "show", "check"}


def branch(unit):
    return f"line/{unit}"


def home(project, unit):
    return project.root.parent / f"{project.root.name}-lines" / unit


def head_of(project, name):
    """分支指着的提交；没有这个分支是空的。"""
    return project.git("rev-parse", "-q", "--verify", f"refs/heads/{name}", check=False).text.strip()


def worktrees(project):
    """{分支: 那份代码在哪}。"""
    out, path = {}, ""
    for row in project.git("worktree", "list", "--porcelain").text.splitlines():
        key, _, value = row.partition(" ")
        path = value if key == "worktree" else path
        if key == "branch":
            out[value[len("refs/heads/"):]] = Path(path)
    return out


def open_lines(project, state):
    """开着的路：主线的日志里开了还没合，分支也还在。删掉分支就是不要它了。"""
    opened = [u for u, still in lines_of(main_rows(project)).items() if still] if project.line else state.opened
    return [u for u in state.units if u in opened and head_of(project.main or project, branch(u))]


def main_branch(project):
    """在一路里问：主线是哪个分支。看主线那份代码现在在哪个分支上，改过名、切过分支都认得；那份挪走了，才看开这一路时记的。"""
    folder = project.root.parent
    if folder.name.endswith("-lines"):
        found = next((name for name, path in worktrees(project).items() if path == folder.parent / folder.name[:-len("-lines")]), "")
        if found:
            return found
    return next((e["branch"] for e in reversed(project.events()) if e["event"] == "line" and e.get("what") == project.line), "")


def main_place(project):
    """在一路里问：主线那份代码在哪。"""
    return worktrees(project).get(main_branch(project), "主线那份代码")


def main_rows(project):
    """主线的日志。在一路里，看主线分支上提交了的那份。"""
    project = project.main or project
    if not project.line:
        return project.events()
    name = main_branch(project)
    return parse(project.blob(name, LOG)) if name else []


def lines_of(rows):
    """{块: 开着没有}：日志里开过的每一路，开了还没合是 True。"""
    return {e["what"]: e["event"] == "line" for e in rows if e["event"] in ("line", "merge") and e.get("ok")}


def how_many(project):
    """此刻开着几路，测试分几个进程跑要照它平分。"""
    rows = main_rows(project) if any(e["event"] == "line" for e in project.events()) else []
    return len([u for u, still in lines_of(rows).items() if still and head_of(project.main or project, branch(u))])


def behind(project, state):
    """在一路里问：有没有该登记、该跟上的。说得出就要先运行 line，没有就是空的。"""
    if unrecorded(project, state, head_of(project, main_branch(project)) or "HEAD"):
        return "这里自己合过主线，还没有登记"
    last = next((e for e in reversed(main_rows(project)) if e["event"] == "line" and e.get("what") == project.line), None)
    return "主线把它重开了，这里还没有合进来" if last and last not in state.events else ""


def landed(project):
    """在一路里问：这一路是不是已经合进主线、没有再开。"""
    return lines_of(main_rows(project)).get(project.line) is False


def right_place(project, command, task, behavior):
    """主线的命令在一路里不能用；一路里只认自己那一块的卡；开着的那块，主线不碰它的卡；正在合的时候主线先别动。"""
    if not project.line:
        if command not in READING | {"merge"} and project.has_repo():
            with merging(project, only_look=True):
                pass
        if command in WORKING:
            state = State(project)
            task = task or state.package.owner(behavior)
            opened = open_lines(project, state)
            mine = next((u for u in opened if task in state.units[u]["tasks"]), None)
            if mine:
                raise Usage(f"{task} 在 {mine} 那一路里做：到 {home(project, mine)} 去运行")
            if opened and command != "reopen":
                raise Usage(f"还开着 {'、'.join(opened)}，主线不写业务代码，只管开路、合、派评审、改包。{task} 归 {state.home.get(task)}：给它也开一路，或者等开着的都合完再在主线上做。" + project.command("next"))
        return
    if command in MAIN_ONLY:
        raise Usage(f"{command} 是主线的命令，这里是 {project.line} 这一路。到 {main_place(project)} 去运行" + ("；包里哪里不对，写进交回的话，由主线改" if command == "change" else ""))
    if command in WORKING:
        if landed(project):
            raise Usage(f"{project.line} 已经合进主线了，在这里做的合不进去。真要改，在主线（{main_place(project)}）上重开卡，再运行 line {project.line}")
        state = State(project)
        mine = state.units.get(project.line, {"tasks": []})["tasks"]
        task = task or state.package.owner(behavior)
        if task not in mine:
            raise Refuse("断链", f"这里是 {project.line} 这一路，{task or behavior} 不归它", "package/plan.json", "只做这一块的卡：" + "、".join(mine))


@contextlib.contextmanager
def merging(project, only_look=False):
    """一次只合一路，合的时候主线不许动。进程被杀掉，锁自己就放了。"""
    path = project.root / project.git("rev-parse", "--git-path", "ordexa-merge.lock").text.strip()
    with open(path, "w") as stream:
        try:
            fcntl.flock(stream, (fcntl.LOCK_SH if only_look else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        except OSError:
            raise Usage("主线上正在合一路，等它合完再来")
        yield


# ---- 日志 ----

def parse(data):
    out = []
    for row in (data or b"").decode("utf-8", "replace").splitlines():
        with contextlib.suppress(ValueError):
            out.append(json.loads(row))
    return out


def own_rows(rows, unit, known=()):
    """rows 里这一路自己写的，known（主线的日志）里已经有的不算。靠 id 认：n 每合一次都重排，id 不变。"""
    seen = {r.get("id") for r in known}
    return [r for r in {r["id"]: r for r in rows if r.get("line") == unit and r.get("id")}.values() if r["id"] not in seen]


def join_log(main, own):
    """合好的日志：主线的一字不动，后面接上这一路自己的，n 接着排。"""
    top = max([r["n"] for r in parse(main)], default=0)
    main = main if not main or main.endswith(b"\n") else main + b"\n"
    return main + b"".join((json.dumps({**row, "n": top + k}, ensure_ascii=False) + "\n").encode() for k, row in enumerate(own, 1))


def bring(project, commit, log, title):
    """把 commit 合进当前分支，不提交。日志用工具合好的 log；返回解不开的文件。"""
    done = project.git(*QUIET, *project.who(), "merge", "--no-ff", "--no-commit", "-m", title, commit, check=False)
    if project.git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode:
        raise Usage(f"git 合不了：{(done.stderr or done.stdout).decode('utf-8', 'replace').strip()[:600]}")
    project.write(project.log_file, log)
    if project.blob(commit, PAGE) is not None:
        project.write(project.root / PAGE, project.blob(commit, PAGE))
    project.git("add", "-A", "--", "construction")
    return unmerged(project)


def unmerged(project):
    return [f for f in project.git("diff", "--name-only", "--diff-filter=U", "-z").text.split("\0") if f]


def conclude(project, title):
    project.git(*QUIET, *project.who(), "commit", "--no-verify", "-q", "-m", title)
    return project.head()


def keep_records(project):
    """还没提交的记录（没过的那几次、写好的评审请求）先提交。"""
    if project.construction.is_dir():
        project.commit("记录", ["construction"])


# ---- 各路做到哪了 ----

def whereabouts(project, state, unit):
    """开着的这一路：(ready 能合了 / back 合的时候退回来了 / busy 还在写, 一句话)。"""
    place = worktrees(project.main or project).get(branch(unit))
    if not place or not place.is_dir():
        return "gone", f"{unit} 那份代码不见了，运行 {project.command('line ' + unit)} 照分支再摆一份"
    there = Project(place)
    if there.git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode == 0:
        return "busy", f"{unit} 正在解和主线的冲突"
    packed = changed_files(there.package)
    if packed:  # 可能连卡都读不出来了，先不看它做到哪
        return "busy", f"{unit} 动了 package/{packed[0]}，要还原：包归主线改"
    inside = State(there)
    tasks = [inside.tasks[t] for t in state.units[unit]["tasks"] if t in inside.tasks]
    count, begun = f"{unit} 关了 {len([t for t in tasks if t.closed])}/{len(tasks)} 张卡", inside.begun((unit,))
    left = begun[2] if begun else next((t for t in tasks if not t.closed), None)
    if left:
        step = "写测试" if left.pending("none") else "写代码" if inside.due(left.pending("red")) else "整理和关卡"
        return "busy", f"{count}，正在 {left.id}「{left.card['title']}」" + (step if begun else "，还没动手")
    dirty = there.dirty()
    if dirty:
        return "busy", f"{count}，还有没提交的改动：{'、'.join(dirty[:3])}"
    why = behind(there, inside)
    if why:
        return "busy", f"{count}，可{why}：在那一路里运行 line"
    last = next((e for e in reversed(state.events) if e["event"] == "merge" and unit in (e.get("task"), e.get("what"))), None)
    since = max((e["time"] for e in inside.events if e.get("line") == unit), default="")
    if last and not last.get("ok") and last["time"] >= since:
        return "back", f"{unit} 合的时候退回来了，还没改：{'；'.join(last.get('why') or [])[:200]}"
    return "ready", f"{count}，可以合了"


def next_with_lines(project, state, back, also):
    """开路的计划，样板块清完以后主线上的下一步。不开路的、还没到那时候的，是空的。"""
    from state import guide, next_in_start, next_in_task, red_again, say
    plan, opened, cmd = lines_of_plan(state.package), open_lines(project, state), project.command
    if not opened and (plan.count < 2 or state.sample_left() or not all(state.unit_closed(state.units[u]) for u in plan.alone)):
        return ""
    rows = {u: whereabouts(project, state, u) for u in opened}
    can, held = ready_units(state, plan, opened)
    ready = [u for u in opened if rows[u][0] == "ready"]
    doing = [text for u, (_, text) in rows.items() if u != (ready or [""])[0]]
    also = [*also, *(["开着的路：" + "；".join(doing)] if doing else [])]
    if can:
        also.append(f"还能开 {'、'.join(can)}")
    also += [f"先不开 {u}：{why}" for u, why in list(held.items())[:4]]
    if ready:
        return say(f"{ready[0]} 写完了，{rows[ready[0]][1].split('，')[0].split(' ', 1)[1]}", "合进主线：先对事实，再在干净克隆里合好、从安装开始全跑", guide("7-lines", "合进来"), cmd(f"merge {ready[0]}"), also)
    for start in state.plan:
        found = "" if state.start_closed(start) else next_in_start(project, state, start, back, also, cards=False)
        if found and not (can and found.endswith(cmd(f"close {start['id']}"))):  # 收口要跑几分钟，先把能开的开出去
            return found
    also = [x for x in also if not x.startswith("还能开")]
    half = next((u for u in can if not opened and u not in state.closes and any(state.tasks[t].done_n for t in state.units[u]["tasks"])), None)
    first = half or (can[0] if can else None)
    if first:
        left = [state.tasks[t] for t in state.units[first]["tasks"] if not state.tasks[t].closed]
        task = next((t for t in left if all(state.tasks[d].closed for d in t.card["depends"])), left[0])
        if half:  # 开不了新会话的人，正在主线上一张一张做这一块
            start = next(s for s in state.plan if state.units[half] in s["units"])
            return next_in_task(project, state, start, state.units[half], task, also)
        what = "每块得到一份代码和一份派工单，派工单全文各发给一个新会话"
        if not opened:
            what += f"。开不了新会话，就不开路，在主线上一张一张做，从 {cmd('refactor ' + task.id if task.tidy else red_again(task))} 开始"
        return say(f"现在能开 {'、'.join(can)}" + ("（重开了，先开它）" if first in state.closes else ""), what, guide("7-lines", "开几路"), cmd("line " + " ".join(can)), also)
    if opened:
        stuck, gone = ([u for u in opened if rows[u][0] == kind] for kind in ("back", "gone"))
        if gone:
            return say(f"{'、'.join(gone)} 那份代码不见了，分支还在", "照分支再摆一份出来，接着做", guide("7-lines", "开几路"), cmd("line " + " ".join(gone)), also)
        what = f"把退回的原因告诉 {'、'.join(stuck)} 的会话，在那一路里改；要是跟代码没关系（比如 Docker 没开），修好了再合一次" if stuck else "等它们交回来；这中间主线只管派评审、改包，不写业务代码"
        return say(f"开着 {len(opened)} 路，在等 {'、'.join(opened)}", what, guide("7-lines", "合进来" if stuck else "开几路"), cmd(f"merge {stuck[0]}" if stuck else "next"), also)
    return ""


# ---- line ----

def line(project, units):
    if project.line:
        if units:
            raise Usage(f"开路要在主线上；这里是 {project.line} 这一路，line 后面不带编号，是把主线合进来")
        return follow(project)
    if not units:
        raise Usage("写上要开哪几块：line U-03 U-04。不带编号是在一路里用的")
    return start(project, list(dict.fromkeys(units)))


def start(project, units):
    from work import ready_to_test
    state = ready_to_test(project)
    project.need_clean()
    main = project.git("symbolic-ref", "-q", "--short", "HEAD", check=False).text.strip()
    if not main:
        raise Refuse("开不了路", "主线不在任何分支上", "git status", "先切回主线的分支，或者 git switch -c main")
    plan, opened = lines_of_plan(state.package), open_lines(project, state)
    allowed(state, plan, units, opened, project)
    fresh = [u for u in units if u not in opened]
    for unit in fresh:
        project.log("line", what=unit, branch=main, commit=project.head())
    if fresh:
        project.save_records("开路：" + "、".join(fresh))
    out = [open_one(project, unit) for unit in units]
    state = State(project)
    for unit in open_lines(project, state):  # 每一路的派工单都写着此刻还开着谁
        write_sheet(project, state, plan, unit)
    project.save_records("开路：" + "、".join(units))
    return "\n".join(out) + "\n每一份派工单全文发给一个新会话。它做完交回来，在主线上运行 " + project.command("merge U-…")


def ready_units(state, plan, opened):
    """(现在能开的，按先后；{开不了的: 为什么})。重开的先开；它被开着的路挡着时，会继续挡住它的新块也先不开。"""
    merged, good, held = [u for u in state.units if u in state.closes], [], {}
    again = [u for u in merged if u not in opened and any(not state.tasks[t].closed for t in state.units[u]["tasks"])]
    for u in again:
        busy = [o for o in [*opened, *good] if plan.told(u, o)]  # 谁等谁不用再看：它的代码早就在主线里了
        if busy:
            whole = " 的卡占着全部文件" if any(f in WHOLE for f in plan.files(u)) else "重开了"
            held[u] = f"{u}{whole}，要等 {'、'.join(busy)} 合完" + ("" if "全部" in whole else f"：{plan.told(u, busy[0])}")
        elif len(opened) + len(good) >= plan.count:
            held[u] = f"重开了，可最多同时 {plan.count} 路，满了，等 {'、'.join(opened)} 里有一路合完"
        else:
            good.append(u)
    stuck, left = [u for u in again if u in held], state.sample_left()
    new, more = plan.startable([u for u in merged if not (left and u == plan.sample)], [*opened, *good])
    for u in new:
        block = next((w for w in stuck if plan.told(u, w)), "")
        if block:
            held[u] = f"重开的 {block} 等着先开，再开它会接着挡住 {block}：{plan.told(u, block)}"
        elif u not in merged:
            good.append(u)
    for u, why in more.items():
        held.setdefault(u, f"样板块 {plan.sample} {left}，后面都照它抄，清完才开" if left and plan.sample in merged else why)
    return good, held


def allowed(state, plan, units, opened, project):
    """都能开才开，一块不行就一块都不开。"""
    problems = []
    if plan.count < 2 and any(u not in opened for u in units):
        raise Refuse("开不了路", "这个计划不开路，一张一张做", "package/plan.json", project.command("next"))
    begun, again = state.begun(but=opened), state.unclosed()
    if any(u not in opened for u in units):
        if begun:
            raise Refuse("开不了路", f"主线上 {begun[2].id} 做到一半", f"package/tasks/{begun[2].id}.md", "先在主线上做完它：带着红的测试开出去，哪一路都合不进来。" + project.command("next"))
        if again and plan.sample not in again:
            raise Refuse("开不了路", f"{'、'.join(again)} 重开过，还没再收口", "construction/PROGRESS.md", "先收口，看它有没有带坏别的块：" + project.command(f"close {again[0]}"))
    for unit in units:
        if unit not in state.units:
            raise Refuse("断链", f"计划里没有 {unit}", "package/plan.json", "写计划里有的 U-…：" + "、".join(state.units))
    good, held = ready_units(state, plan, opened)
    for unit in units:
        if unit not in good and unit not in opened:
            done = unit in state.closes and all(state.tasks[t].closed for t in state.units[unit]["tasks"])
            problems.append(Refuse("开不了路", f"{unit}：{'已经合完了，没有重开的卡' if done else held.get(unit) or '现在还不能开'}", "package/plan.json 和各卡的 files", "等它好了再开，先开别的。" + project.command("next")))
    if problems:
        raise Refusals(problems)


def open_one(project, unit):
    """备好这一路的代码：新开的从主线现在的提交开出；重开的用原来那一份，先跟上主线。断在中间，再运行一次接着来。"""
    path, name = home(project, unit), branch(unit)
    project.git("worktree", "prune")
    if name not in worktrees(project):
        if path.exists() and any(path.iterdir()):
            raise Refuse("开不了路", f"{unit} 那份代码要放的地方已经有东西了", str(path), "挪开它再开")
        project.git(*QUIET, "worktree", "add", "-q", *([str(path), name] if head_of(project, name) else ["-b", name, str(path), "HEAD"]))
    there = Project(worktrees(project)[name])
    if there.ancestor(there.head(), project.head()) and not there.dirty(["."]):
        there.git(*QUIET, "merge", "-q", "--ff-only", project.head())
    elif there.git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode == 0 or behind(there, State(there)):
        try:
            follow(there)
        except (Refuse, Refusals) as error:
            first = error if isinstance(error, Refuse) else error.items[0]
            return f"{unit} 的代码还没跟上主线：{first.what}（{first.where}）。它的会话先在 {there.root} 里解决：{first.fix}"
        for note in there.notes:
            project.remind(note)
    install(project, there, unit)
    return f"{unit} 开好了：代码在 {there.root}，派工单在 {there.root.with_suffix('.md')}"


def install(project, there, unit):
    command = there.package.is_dir() and State(there).package.commands().get("install")
    if command:
        recorder = Recorder(project, project.new_dir("runs", f"{unit}-install" if project is not there else "install"), cwd=there.root)
        recorder.must("install", command, "没通过", f"修好它，再运行 {project.command('line ' + unit if project is not there else 'line')}")


def write_sheet(project, state, plan, unit):
    path = home(project, unit)
    others = [u for u in open_lines(project, state) if u != unit]
    lines = [plan.sheet(unit).rstrip(), "", "## 现在", "", f"- 你的代码在 `{path}`，分支 `{branch(unit)}`，依赖装好了。主线在 `{project.root}`，不要动它",
             f"- 开工：`cd '{path}' && {project.command('next')}`"]
    lines += [f"- 还开着 {u}，它占着：{'、'.join(f'`{f}`' for f in sorted(plan.files(u)))}" for u in others] or ["- 现在没有别的路开着"]
    subjects = [s for s in (unit, next(s["id"] for s in state.plan if state.units[unit] in s["units"])) if s in state.reviews]
    found = [path for s in subjects for path in result_paths(state, s)]
    if found:
        lines.append("- 评审的结果，要改的都在里面：" + "、".join(f"`{f}`" for f in found))
    write_file(path.parent, path.with_suffix(".md"), "\n".join(lines) + "\n")


# ---- 在一路里跟上主线 ----

def follow(project):
    """把主线的新东西合进来。有冲突就停在那里，解好了再运行一次接着来。"""
    if landed(project):
        return f"{project.line} 已经合进主线了，这里没有事做，不用再跟上主线。"
    unit, halfway = project.line, project.git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).text.strip()
    state = State(project)
    main = main_branch(project)
    target = head_of(project, main)
    if not target:
        raise Usage(f"找不到主线的分支 {main or '（日志里没有开这一路的记录）'}")
    if not halfway:
        dirty = project.dirty()
        if dirty:
            raise Refuse("没提交", "合主线之前，这里不能有没提交的改动", "、".join(dirty[:8]), "做到一半的，跑过 red 或 green 就会提交；不想现在跑，自己 git commit；不要的就还原")
        keep_records(project)
        if not project.ancestor(target, "HEAD"):
            if project.ancestor("HEAD", target):
                project.git(*QUIET, "merge", "-q", "--ff-only", target)
                install(project, project, unit)
                project.save_records(f"{unit} 跟上主线")
                return "跟上主线了，这一路自己还没有新东西。"
            theirs, ours = project.blob(target, LOG) or b"", parse(project.blob("HEAD", LOG))
            bring(project, target, join_log(theirs, own_rows(ours, unit, parse(theirs))), f"{unit} 合进主线的新东西")
            halfway = target
        elif not unrecorded(project, state, target):
            install(project, project, unit)  # 上次可能断在装依赖
            return "主线的东西这里都有了。"
    if halfway:
        clash = unmerged(project)
        if clash:
            raise Refuse("合不进来", f"和主线冲突，{len(clash)} 个文件要手工解", "、".join(clash), "两边的意思都留下，改好以后 git add 它们，再运行 " + project.command("line") + "。日志不用管，工具合好了")
        left = [r.split(":")[0] for r in project.git("diff", "--cached", "--check", check=False).text.splitlines() if "leftover conflict marker" in r]
        if left:
            raise Refuse("合不进来", "冲突的记号还留在文件里", "、".join(dict.fromkeys(left)), "解好它，git add，再运行 " + project.command("line"))
        loose = [f for f in project.git("diff", "--name-only", "-z", "--", ".", ":(exclude)construction").text.split("\0") if f]
        if loose:
            raise Refuse("没提交", "有改动还没 git add", "、".join(loose[:8]), "解冲突改的就 git add；别的还原，再运行 " + project.command("line"))
        need_kept(project, unit, halfway, project.head(), "改好以后 git add")
        project.git("add", "-A", "--", "construction")  # 停在冲突里的时候，没过的那几次也记了日志
        conclude(project, f"{unit} 合进主线的新东西")
    done = unrecorded(project, State(project), target)
    ours, theirs, _ = span_of(project, done)  # 有人自己提交了合并，也在这里看
    marked = markers(project, done)
    if marked:
        raise Refuse("合不进来", "冲突的记号还留在文件里，就提交了", "、".join(marked), "解好它，git commit，再运行 " + project.command("line"))
    need_kept(project, unit, theirs, ours, "改好以后 git commit")
    install(project, project, unit)
    state = State(project, parse(project.blob(ours, LOG)))  # 合之前自己的日志：停在冲突里的，日志已经合好了
    waiting = joints_waiting(state)
    settled = record(project, unit, target)
    project.save_records(f"{unit} 跟上主线")
    now = State(project)
    for b in waiting:
        if not now.waits(b):
            project.remind(f"接头测试 {b} 等的 {'、'.join(state.waits(b))} 到了，合进主线时会跑它。先跑一遍看看；没接上就重开自己的卡（reopen {state.owner[b]}），用 red {state.owner[b]} {b} 看着它红，再改到通过")
    return "主线的新东西合进来了。" + (f"手工解过冲突的测试：{'、'.join(settled)}。" if settled else "")


def joints_waiting(state):
    """这一路卡都写到了、还在等对方的接头测试。"""
    return [b for t in state.units.get(state.project.line, {"tasks": []})["tasks"] for b in state.tasks[t].pending("red") if state.waits(b)]


def span_of(project, commits):
    """这几次合并：(合之前自己的提交, 合进来的主线, 两边分开的地方)。"""
    ours, theirs = project.git("rev-parse", commits[0] + "^1").text.strip(), project.git("rev-parse", commits[-1] + "^2").text.strip()
    return ours, theirs, project.git("merge-base", ours, theirs).text.strip()


def markers(project, commits):
    """这几次合并里两边都改过的文件，现在还留着冲突记号的。"""
    names = {f for c in commits for f in project.git("show", "--cc", "--name-only", "--format=", c, "--", ".", ":(exclude)construction").text.splitlines() if f}
    return sorted(f for f in names if (project.root / f).is_file() and re.search(rb"^(<{7}|>{7}) ", (project.root / f).read_bytes(), re.M))


def by_hand(project, name, digest, base, ours, theirs):
    """这个测试文件主线动过，而且现在的样子不是 git 自己能合出来的：手工解过。"""
    a, o, t = (data if data is None else sha(data) for data in (project.blob(c, name) for c in (base, ours, theirs)))
    return t != a and digest != (t if o == a else joined(project, name, base, ours, theirs))


def need_kept(project, unit, theirs, ours, then):
    """解冲突解松了，当场就拦：手工解过的测试和两边各比一次，少了有人守着的行，自己又没重新 red 过、没写过理由。"""
    from runner import layer_files
    from work import gone_rows
    log = project.blob(theirs, LOG) or b""
    state = State(project, parse(join_log(log, own_rows([*parse(project.blob(ours, LOG)), *project.events()], unit, parse(log)))))
    base, told = project.git("merge-base", ours, theirs).text.strip(), {row for e in own_rows(project.events(), unit) for row in e.get("weakened") or []}
    names = {f for side in (theirs, ours) for f in project.git("diff", "--name-only", "--no-renames", "-z", side, "--", ".", ":(exclude)construction").text.split("\0") if f}
    problems = []
    for name in sorted({f for layer in state.package.layers().values() for f in layer_files(names, layer)}):
        path = project.root / name
        now = path.read_bytes() if path.is_file() else None
        if not by_hand(project, name, now and sha(now), base, ours, theirs):
            continue
        was, main = ({row.strip() for row in (project.blob(c, name) or b"").decode("utf-8", "replace").splitlines()} for c in (base, theirs))
        gone = gone_rows(project, state, name, project.blob(theirs, name), now, "--all")
        gone += [r for r in gone_rows(project, state, name, project.blob(ours, name), now, "--all") if r[0] not in was - main]  # 主线自己去掉的不算
        rows = {row: whose for row, whose in gone if f"{name}: {row}" not in told}
        if rows:
            mine = all(whose in state.units.get(unit, {"tasks": []})["tasks"] for whose in rows.values())
            problems.append(Refuse("测试变了", f"解冲突的时候，{name} 少了{'自己关过的' if mine else '别的块的'}测试 {len(rows)} 行", f"{name}，少了这几行：" + "；".join(r[:120] for r in list(rows)[:6]) + ("…" if len(rows) > 6 else ""),
                                   f"把这几行照原样放回去，两边的都留下，{then}，再运行 {project.command('line')}。真该改的，先这样合好，再重开自己的一张卡去改：自己的测试重新 red 一次；别人的，done 的时候用 --tests-changed 写理由"))
    if problems:
        raise Refusals(problems)


def unrecorded(project, state, target):
    """自己的合并提交里还没记下来的，从早到晚：解完冲突有人直接 git commit，或者自己运行了 git merge。"""
    told = {e["commit"] for e in state.events if e["event"] == "synced"}
    rows = project.git("rev-list", "--reverse", "--merges", "--first-parent", f"{target}..HEAD").text.split()
    return [c for c in rows if c not in told and project.git("rev-parse", "-q", "--verify", f"{c}^2", check=False).returncode == 0]


def record(project, unit, target):
    """合完以后记一笔 synced：现在认可的测试是哪些；主线改过包的，对这一路已经做了的卡在这里生效。

    只在这一路里动过的测试，还认原来认可的样子：改了没再 red 的，合一次主线也洗不白。"""
    from work import closed_behaviors, every_test
    commits = unrecorded(project, State(project), target)
    ours, theirs, base = span_of(project, commits)
    main, before = project.blob(theirs, LOG) or b"", parse(project.blob(ours, LOG))
    own = own_rows([*before, *project.events()], unit, parse(main))
    project.write(project.log_file, join_log(main, own))
    was, state = State(project, before), State(project)
    known = {r.get("id") for r in parse(main) if r.get("id")}
    seen = len([r for r in before if r.get("line") != unit or r.get("id") in known])  # 主线的日志只追加：以前看过前面这么多条
    changes = [r for r in parse(main)[seen:] if r["event"] == "change-end" and r.get("ok")]
    mine = state.units.get(unit, {"tasks": []})["tasks"]
    files, settled = {}, []
    now = every_test(project, state.package, closed_behaviors(state, mine))
    for name, digest in now["files"].items():
        a, o, t = (data if data is None else sha(data) for data in (project.blob(c, name) for c in (base, ours, theirs)))
        sneaked = o is not None and o != a and was.accepted.get(name) != o   # 这一路改过，又没有红过
        if by_hand(project, name, digest, base, ours, theirs):
            settled.append(name)
        if t == a or sneaked:
            if o == a and digest == o:
                files[name] = digest
            elif name in was.accepted:
                files[name] = was.accepted[name]
            continue
        files[name] = digest
    project.log("synced", what=unit, main=theirs, commit=commits[-1], files=files, tests=now["tests"], settled=settled,
                reopened=[t for t in mine if state.tasks[t].closed and any(t in e["tasks"] for e in changes)],
                behaviors=[b for t in mine for b in state.tasks[t].behaviors if any(b in e["behaviors"] for e in changes)])
    return settled


def joined(project, name, base, ours, theirs):
    """git 自己会把这个文件合成什么样；合不拢是空的。"""
    with tempfile.TemporaryDirectory(prefix="ordexa-three-") as folder:
        paths = [Path(folder) / n for n in ("ours", "base", "theirs")]
        for path, commit in zip(paths, (ours, base, theirs)):
            path.write_bytes(project.blob(commit, name) or b"")
        done = project.git("merge-file", "-p", *map(str, paths), check=False)
        return sha(done.stdout) if done.returncode == 0 else ""


# ---- merge ----

def merge(project, unit):
    from work import ready_to_test
    with merging(project):
        state = ready_to_test(project)
        if unit not in state.units:
            raise Refuse("断链", f"计划里没有 {unit}", "package/plan.json", "写计划里有的 U-…：" + "、".join(state.units))
        project.need_clean()
        if unit not in open_lines(project, state):
            done = unit in state.closes
            raise Refuse("合不进来", f"{unit} " + ("已经合进来了" if done else "没有开着的路"), "construction/log.jsonl", project.command("next") if done else "先开路：" + project.command(f"line {unit}"))
        place = worktrees(project).get(branch(unit))
        if not place or not place.is_dir():
            raise Refuse("合不进来", f"{unit} 那份代码不见了，分支还在", str(home(project, unit)), f"运行 {project.command('line ' + unit)}，工具照分支再摆一份出来")
        there = Project(place)
        problems, strangers = facts(project, state, unit, there)
        if problems:
            raise Refusals(problems)
        keep_records(project)
        keep_records(there)
        return land(project, state, unit, there, strangers)


def facts(project, state, unit, there):
    """合之前先对事实，不听口头说完成。返回 (不行的, 动了的没人占着的文件)。"""
    from work import need_same_tests, red_commit
    problems, base = [], project.git("merge-base", "HEAD", branch(unit)).text.strip()

    def bad(what, where, fix):
        problems.append(Refuse("合不进来", what, where, fix))
    if there.git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode == 0:
        return [Refuse("合不进来", f"{unit} 那边把主线合进来，合到一半", str(there.root), "在那边解好冲突，运行 " + there.command("line"))], []
    broken = changed_files(there.package)
    if broken:  # 可能连卡都读不出来了，别的先不看
        bad(f"{unit} 那一路动了 package/", "、".join("package/" + f for f in broken[:5]), f"在 {there.root} 里 git checkout {base[:12]} -- package 还原，提交过就再提交一次。包真的不对，写进交回的话，在主线上走 change")
        return problems, []
    inside = State(there)
    why = behind(there, inside)
    if why:
        return [Refuse("合不进来", f"{unit} 那边：{why}", str(there.root), f"在那一路里运行 {there.command('line')}，照它说的做完再合")], []
    dirty = there.dirty()
    if dirty:
        bad(f"{unit} 那边还有没提交的改动", f"{there.root} 里的 " + "、".join(dirty[:8]), "在那边做完：重新运行 refactor 和 done，或者还原")
    touched = [f for f in there.git("diff", "--name-only", "--no-renames", "-z", base, "HEAD", "--", ".", ":(exclude)construction").text.split("\0") if f]
    packed = [f for f in touched if f.startswith("package/")]
    if packed:
        bad(f"{unit} 那一路动了 package/", "、".join(packed[:5]), f"在 {there.root} 里 git checkout {base[:12]} -- package 再提交。包真的不对，写进交回的话，在主线上走 change")
    elif project.git("diff", "--quiet", "HEAD", branch(unit), "--", "package", check=False).returncode:
        bad(f"主线改过包，{unit} 那边还是旧的", "package/", f"在 {there.root} 里运行 {there.command('line')}，照新的包改好")
    left = [t for t in state.units[unit]["tasks"] if t not in inside.tasks or not inside.tasks[t].closed]
    if left:
        bad(f"{unit} 还有卡没关：{'、'.join(left)}", f"{there.root} 里的 {LOG}", f"在那边做完：{there.command('next')}")
    known, span = project.events(), f"{base}..HEAD"
    for e in own_rows(inside.events, unit, known):
        if e["event"] == "red" and e.get("ok"):
            commit = red_commit(there, e, span) if there.ancestor(e["commit"], "HEAD") else ""
            if not commit:
                bad(f"{e['task']} 有一次 red（{e['run']}）的提交不在这一路的历史里", f"{there.root} 里的 git log", "历史被改写过。用 git reflog 找回原来的提交，git reset 回去；要合并、整理提交，等合进主线以后")
            else:
                wrong = [f for f, digest in e["files"].items() if sha(there.blob(commit, f) or b"") != digest]
                if wrong:
                    bad(f"{e['task']} 那次 red（{e['run']}）记的测试，和提交里的不一样", "、".join(wrong), "日志被改过，或者历史被改写过。用 git reflog 找回原来的提交")
    if not left:
        for t in state.units[unit]["tasks"]:
            try:
                need_same_tests(there, inside, inside.tasks[t], list(inside.tasks[t].behaviors))
            except Refuse as error:
                bad(f"{t} 关了以后，{error.what}", f"{there.root} 里的 {error.where}", f"还原它；真要改，在那边 {there.command('reopen ' + t + ' …')}，再走一遍")
    if not problems:
        try:
            if not inside.exam_ok() or inside.helpers_changed():
                bad(f"{unit} 那边的测试工具要再考一次", str(there.root), f"在那一路里运行 {there.command('line')}，再 {there.command('exam')}，再合")
        except Refuse as error:
            problems.append(error)
    plan = lines_of_plan(state.package)

    def fits(name, who):
        return matches(name, [f + "**" if f.endswith("/") else f for f in plan.files(who)])
    outside = [f for f in touched if not f.startswith("package/") and not fits(f, unit)]
    for other in open_lines(project, state):
        taken = [f for f in outside if other != unit and fits(f, other)]
        if taken:
            bad(f"{unit} 动了 {other} 正占着的文件", "、".join(taken[:8]), f"在 {there.root} 里还原它们；真要改，写进交回的话，等 {other} 合完再改")
    return problems, outside


def land(project, state, unit, there, strangers):
    """在干净克隆里合好、从安装开始全跑，全过了主线才往前走一步。断在哪里，主线都没动过。"""
    from work import closed_behaviors, every_test, finish, full_run, pages_line, ready_to_test, run_name, waiting_row, weakened_tests
    before, tip = project.head(), there.head()
    target = clone(project, before, scratch(project, f"merge-{unit}"))
    try:
        for key in ("user.name", "user.email"):
            value = project.git("config", key, check=False).text.strip()
            if value:
                project.git("config", key, value, cwd=target)
        fresh = Project(target)
        fresh.main = project
        main = fresh.blob("HEAD", LOG) or b""
        own = own_rows(parse(there.blob(tip, LOG)), unit, parse(main))
        clash = bring(fresh, tip, join_log(main, own), f"merge {unit}")
        if clash:
            raise Refuse("合不进来", f"{unit} 和主线冲突", "、".join(clash), f"在 {there.root} 里运行 {there.command('line')}，把主线合进来，改好，再回来 {project.command('merge ' + unit)}")
        merged = conclude(fresh, f"merge {unit}")
        now = State(fresh)
        if not now.exam_ok() or now.helpers_changed():
            raise Refuse("合不进来", f"两边都动过页面助手或测试命令，合起来的和 {unit} 考过的不一样", "、".join(now.helpers_changed()[:5]) or "package/commands.json 的 test", f"在那一路（{there.root}）里运行 {there.command('line')}，再 {there.command('exam')}，再合")
        now = ready_to_test(fresh)
        told = {row for e in own for row in e.get("weakened") or []}
        weak = [(n, r) for n, rows in weakened_tests(fresh, now, before) for r in rows if f"{n}: {r}" not in told]
        if weak:
            raise Refuse("合不进来", f"{unit} 改掉或删掉了关过的卡的旧测试（自己的，或者别的块的旧测试）{len(weak)} 行，没重新 red 过，也没写过理由", "；".join(f"{n}：{r[:80]}" for n, r in weak[:4]),
                         f"多半是解冲突时丢的。在 {there.root} 里还原它们；真该改，在那边重开一张卡：自己的测试重新 red 一次，别人的 done 的时候用 --tests-changed 写理由")
        expected, closed = now.due(closed_behaviors(now)), closed_behaviors(now)
        folder = fresh.new_dir("runs", f"{unit}-merge")
        try:
            recorder, results, axe, rules = full_run(fresh, now, folder, expected, main=project, name="合不进来")
        except (Refuse, Refusals):
            shutil.copytree(str(folder), str(project.construction / "runs" / folder.name), dirs_exist_ok=True)  # 主线上看得到为什么没过
            project.remind(f"主线一步没动。到 {there.root} 里运行 {there.command('line')}，把主线合进来，重开自己的卡，拿红的那条当红灯（red T-… B-…，测试不改），改好再回来合。红的是没有编号的老测试，重开的时候加 --tidy，改好直接 refactor、done")
            raise
        finally:
            for note in fresh.notes:
                project.remind(note)
        fresh.log("merge", what=unit, behaviors=results, axe=axe, rules=rules, **waiting_row(now, closed), **every_test(fresh, now.package, closed), others=strangers, tip=tip,
                  settled=[f for e in own if e["event"] == "synced" for f in e["settled"]], commit=merged, run=run_name(fresh, recorder))
        fresh.save_records(f"{unit} 合进主线")
        step(project, target, before, fresh.head())
        waits = [b for b in closed if now.waits(b)]
        later = [b for b in now.givers if now.loose(b) and not now.waits(b) and now.home[now.owner[b]] != unit]
    finally:
        discard(target)
    return f"{unit} 合进主线了，也收口了：合好的代码从安装开始跑，{len(results)} 条行为全过。" + pages_line(axe, rules) \
        + (f"\n接头测试 {waits_line(now, waits)}：等它合进来的时候再跑。" if waits else "") \
        + "".join(f"\n接头测试 {b} 归 {now.owner[b]}，那张卡重开着：由 {now.home[now.owner[b]]} 做完，它合进来的时候要过。" for b in later) \
        + (f"\n它还动了没有哪一路占着的文件：{'、'.join(strangers[:8])}" + ("…" if strangers[8:] else "") if strangers else "")


def step(project, source, before, after):
    """主线往前走一步。合的这几分钟里主线要是动过，就不走。"""
    project.git("checkout", "-q", "--", PAGE, check=False)  # status 随时会重写它
    rows = project.git("status", "--porcelain", "-z", "--untracked-files=all", "--", "construction").text.split("\0")
    moved = [r for r in rows if r and not r.startswith("?? construction/reviews/")]  # 评审在后台跑，结果就写在那里：新放的文件不碍事
    if project.head() != before or moved or project.dirty():
        raise Refuse("合不进来", "合的时候主线动过了，刚才跑的不算", str(project.root), "提交或还原主线上的改动，再合一次")
    project.git("fetch", "-q", "--no-tags", str(source), "HEAD")
    project.git(*QUIET, "merge", "-q", "--ff-only", after, alone=True)


def sweep_reviewed(project):
    """单独评过、没有要改的了：合完的那一路收走。"""
    state = State(project)
    sweep(project, [u for u in state.units if u in state.reviews and state.review_state(u, "") == "pass" and state.unit_closed(state.units[u])])


def sweep(project, units):
    """评审过了，或者 START 收口了：合完的那几路，代码和分支收走。里面还有没提交的东西就留着。"""
    state, places = State(project), worktrees(project)
    for unit in units:
        name = branch(unit)
        if head_of(project, name) and unit not in state.opened and project.ancestor(name, "HEAD"):
            if name in places and project.git("worktree", "remove", str(places[name]), check=False).returncode:
                project.remind(f"{unit} 合完了，可 {places[name]} 里还有没提交的东西，没有收走")
                continue
            project.git("branch", "-q", "-D", name)
            with contextlib.suppress(OSError):
                home(project, unit).with_suffix(".md").unlink()
    with contextlib.suppress(OSError):
        home(project, "x").parent.rmdir()
