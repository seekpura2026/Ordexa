"""施工的各步：考测试工具、red、green、refactor、proof、done、收口、最后的全量。"""
from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

import reports
from base import Refusals, Refuse, Usage, matches, sha
from plan import changed_files
from runner import Recorder, clone, discard, environment, files_with, layer_files, run_layer, scratch, start_services, turn
from state import HELPERS, State, axe_line, imported, latest_done, need_task, repair, rules_line, waits_line, way_back
from swap import mark, put_back, snapshot, swapped

EVERYTHING = [".", ":(exclude)construction"]
WORDS = {"passed": "通过", "failed:assertion": "断言失败", "failed:error": "出错（不是断言失败）", "skipped": "被跳过或没跑到",
         "flaky": "重试才过", "missing": "报告里找不到", "axe": "无障碍没过", "rules": "页面没过"}


def ready(project):
    """施工命令共同的前提：有仓库、包没被悄悄改过、没有改到一半的包。"""
    project.need_repo()
    if project.git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode == 0:
        raise Refuse("没提交", "这里有一次合并做到一半", "git status 列出来的文件", "解好冲突，git add 它们，再运行 " + project.command("line") if project.line else "收尾它，或者 git merge --abort")
    state = State(project)
    if state.change:
        raise Refuse("包被改了", f"正在改包：{state.change['why']}，还没收尾", "package/", "改完运行 " + project.command("change end"))
    changed = changed_files(project.package)
    if changed:
        raise Refuse("包被改了", "包和清单对不上，又没有走 change", "、".join("package/" + c for c in changed[:8]),
                     f"不该改：{way_back(project)}；" + ("真要改，写进交回的话，由主线改包" if project.line else "真要改：" + project.command('change begin "为什么"')))
    if state.package.pages():
        ignore_shots(project)
    return state


def ignore_shots(project):
    """截图不进 git。.gitignore 没写就补一行；那个文件本来没有别的改动，就单独提交，不让工作区变脏。"""
    if project.git("check-ignore", "-q", "construction/shots/x", check=False).returncode == 0:
        return
    path, clean = project.root / ".gitignore", not project.dirty([".gitignore"])
    old = path.read_text(encoding="utf-8") if path.is_file() else ""
    project.write(path, old + ("" if not old or old.endswith("\n") else "\n") + "construction/shots/\n")
    if clean:
        project.commit("截图不进 git", [".gitignore"])
    project.remind(".gitignore 里补了一行 construction/shots/：页面截图不进 git")


def ready_to_test(project):
    state = ready(project)
    if state.package.layers() and not state.exam_ok():
        raise Refuse("没通过", "测试工具还没考过，读出来的结果不能信", "package/commands.json 的 test", "先运行 " + project.command("exam"))
    loose = state.helpers_changed() if state.exam else []
    if loose:
        raise Refuse("没通过", state.loose_said(loose) + "，再考一次：考过以后改的，查出来的结果不能信", "、".join(loose), "运行 " + project.command("exam") + "。要是嫌它太严改松的，还原它，去改页面、改代码")
    return state


# ---- 判断结果 ----

def outcome(package, report, ident):
    """一条行为在这份报告里的结果：(结果, 说明)。几个测试要全过才算过。"""
    tests = report.of(ident)
    if not tests:
        return "missing", ""
    for status in ("failed:error", "skipped", "flaky", "failed:assertion"):
        for test in tests:
            if test["status"] == status:
                return status, test["message"]
    behavior = package.behaviors().get(ident, {})
    if behavior.get("states") and package.in_browser(behavior):
        problem, reminder = reports.axe_problem(tests, behavior["states"], package.pages().get(behavior.get("page"), {}).get("route"))
        if problem:
            return "axe", problem
        problem = reports.rules_problem(tests, behavior["states"], package.pages().get(behavior.get("page"), {}).get("route"), [s.name for s in package.sizes(behavior["layer"])])
        if problem:
            return "rules", problem
        if reminder:
            package.project.remind(f"{ident}：{reminder}")
    return "passed", ""


def first_lines(text, count=4):
    rows = [r.strip() for r in str(text).splitlines() if r.strip()]
    return "；".join(rows[:count])[:400]


def spot(recorder, layer, files):
    """测试文件，和真的写出来了的那份报告。"""
    saved = next((p for p in (recorder.folder / recorder.file(layer, f"report.{kind}.gz") for kind in ("json", "xml")) if p.is_file()), None)
    return f"{'、'.join(files[:3]) or '（没有测试文件）'}，" + (f"报告 {recorder.project.rel(saved)}" if saved else "没有报告")


def not_passed(recorder, layer, files, ident, status, message, name="没通过"):
    where = spot(recorder, layer, files)
    if status == "axe":
        return Refuse("无障碍", f"{ident} {message}", where, "有违规就改页面。少扫了、扫错了，就在走到那个状态、断言看到了它之后，调用 tests/support/axe.ts 的 expectNoA11yViolations(page, testInfo, '状态名')，状态名和 acceptance.json 的 states 一字不差；自己写的助手，要附上 axe 和 page 两份，里面都写 state")
    if status == "rules":
        return Refuse("页面没过", f"{ident} {message}", where, "有要改的就改页面。少查了、查错了，就在走到那个状态、断言看到了它之后，调用 tests/support/page.ts 的 checkState(page, testInfo, '状态名', {role: '谁在看'})，状态名和 acceptance.json 的 states 一字不差；每种宽度它自己会换，助手和 page_rules.js 都不要改")
    fixes = {"skipped": "去掉 skip、todo、only，让它真的跑", "flaky": "找出不稳定的原因，去掉重试，一次就要过",
             "missing": f"测试标题里要写 {ident}，并且确实被跑到", "failed:assertion": "改业务代码，让它满足断言；测试文件不要动",
             "failed:error": "先看报错：缺模块、连不上、钩子出错都要先修好"}
    detail = f"：{first_lines(message)}" if message else ""
    return Refuse(name, f"{ident} {WORDS[status]}{detail}", where, fixes[status])


def broken(recorder, layer, files, report, name="没通过"):
    where = f"{spot(recorder, layer, files)}，原始输出 {recorder.where(layer)}"
    return [Refuse(name, f"{layer} 这一层没跑好：{first_lines(p, 14)}", where, "先修好这个错误再跑；它不属于任何一条测试，但说明这次运行不可信")
            for p in report.problems[:3]]


def pick_files(package, root_files, root, idents):
    """每一层要跑哪些文件：{层: (行为, 文件)}；每条行为写在哪些文件里：{行为: 文件}。"""
    chosen, where, behaviors = {}, {}, package.behaviors()
    for layer, spec in package.layers().items():
        mine = [i for i in idents if behaviors[i]["layer"] == layer]
        if mine:
            found = files_with(root, layer_files(root_files, spec), mine)
            chosen[layer] = (mine, sorted(found))
            where.update(turn(found))
    return chosen, where


def need_files(package, idents, where, name):
    lost = [i for i in idents if i not in where]
    if lost:
        b = package.behaviors()[lost[0]]
        raise Refuse(name, f"没有哪个测试文件写着 {'、'.join(lost)}", f"{b['layer']} 层：{'、'.join(package.layers()[b['layer']]['files'])}",
                     f"测试标题写成 test('{lost[0]} {b['title']}', …)，文件放在这一层的目录里")


class Unchanged:
    """跑测试前后，工作区的内容必须一样。"""

    def __init__(self, project):
        self.project = project

    def __enter__(self):
        self.before = self.project.tree(scope=EVERYTHING)

    def __exit__(self, kind, *_):
        if kind is None and self.project.tree(scope=EVERYTHING) != self.before:
            raise Refuse("测试变了", "跑测试的时候工作区里的文件变了", "、".join(self.project.dirty()[:6]) or "工作区",
                         "测试产生的文件写进 .gitignore 或临时目录；快照要先提交再跑")


def run_behaviors(project, state, label, idents, only=None, keep_shots=True, check=""):
    """跑这些行为所在的测试文件。返回 (recorder, {层: (行为, 文件, 报告)})。keep_shots：代码是故意弄坏的，就不留它的截图。
    check：先跑 commands.json 的 check；写的是它没过时怎么改。"""
    package = state.package
    chosen, where = pick_files(package, project.files(), project.root, idents)
    need_files(package, idents, where, only or "没通过")
    recorder = Recorder(project, project.new_dir("runs", label), only_layer=next(iter(chosen)) if len(chosen) == 1 else None)
    with Unchanged(project):
        start_services(recorder, package.commands())
        if check and package.commands().get("check"):
            recorder.must("check", package.commands()["check"], "没通过", check)
        out = {layer: (mine, files, run_layer(recorder, layer, package.layers()[layer], files, package.sizes_for(layer))[0]) for layer, (mine, files) in chosen.items()}
    if keep_shots:
        save_shots(project, package, out)
    return recorder, out


# ---- 页面规则：截图和提醒 ----

def page_of(package, test, rules):
    """这份 rules 是哪一页的：先看这条测试的行为写着哪一页，再看 checkState 自己认的。"""
    for ident, b in package.behaviors().items():
        page = package.pages().get(b.get("page"))
        if page and rules.get("state") in (b.get("states") or []) and reports.mentions(test["title"], ident) \
                and reports.on_route(page["route"], str(rules.get("url") or "")):
            return b["page"]
    return str(rules.get("page") or "别的页")


def file_name(text):
    """状态名里不能当文件名的字换成 -。"""
    return re.sub(r'[\\/:*?"<>|\s\x00-\x1f]+', "-", str(text)).strip("-.")[:60] or "没写状态名"


def shot_name(rules, width):
    """没写角色的不带那一截。"""
    return "-".join([file_name(rules.get("state")), *([file_name(rules["role"])] if rules.get("role") else []), str(width)]) + ".jpg"


def save_shots(project, package, runs, fresh=False):
    """每页每个状态每个角色一种宽度一张图，只留最近一次。fresh：跑的是全部，先清掉旧的，改了名的状态就不会留下来。"""
    folder = project.construction / "shots"
    found = [(test, *one) for _, _, report in runs.values() for test in report.tests for one in reports.shots(test)]
    if fresh and found and folder.is_dir() and not folder.is_symlink():
        shutil.rmtree(str(folder))
    for test, rules, width, data in found:
        project.write(folder / file_name(page_of(package, test, rules)) / shot_name(rules, width), data)


def rules_count(package, runs):
    """都过了以后，数查了几页几个状态、有几条提醒。同一页同一个元素的同一条，在几个状态里都有，也只数一条。"""
    checked, rows, notes = set(), {}, set()
    for mine, _, report in runs.values():
        for ident in mine:
            b = package.behaviors()[ident]
            if not package.in_browser(b):
                continue
            checked |= {(b["page"], s) for s in b.get("states") or []}
            for note in reports.rules_notes(report.of(ident), b["states"]) if b.get("states") else ():
                notes.add((b["page"], note["rule"], note["element"]))
                rows.setdefault((b["page"], note["state"], note["rule"]), {})[note["element"]] = note["what"]
    if not checked:
        return None
    counts = {len(package.sizes(package.behaviors()[i]["layer"])) for mine, _, _ in runs.values() for i in mine if package.in_browser(package.behaviors()[i])}
    return {"pages": len({p for p, _ in checked}), "states": len(checked), "widths": counts.pop() if len(counts) == 1 else 0, "stop": 0, "notes": len(notes), "checked": sorted(map(list, checked)),
            "rows": [{"page": p, "state": s, "rule": r, "count": len(found), "what": next(iter(found.values()))} for (p, s, r), found in rows.items()]}


def evidence(runs):
    """测试自己交代的，写进日志。phone：替手机答了什么，扫码、付款这些浏览器里只能由测试说；speed：量到的数。没有就不写。"""
    out = {}
    for kind in ("phone", "speed"):
        found = {i: list(dict.fromkeys(x for t in report.of(i) for x in t[kind])) for mine, _, report in runs.values() for i in mine}
        out.update({kind: {i: said for i, said in found.items() if said}} if any(found.values()) else {})
    return out


def results_of(package, runs):
    return {i: outcome(package, report, i) for mine, _, report in runs.values() for i in mine}


def finish(recorder, problems, **extra):
    recorder.save(problems=[p.text() for p in problems], **extra)
    if problems:
        raise Refusals(problems)


def run_name(project, recorder):
    return recorder.folder.relative_to(project.construction).as_posix()


def seen_tests(project, runs):
    """这次跑到的测试文件的指纹，和每条行为写在哪几个里。red、proof、done 记下它，以后拿来比。"""
    names = sorted({f for _, files, _ in runs.values() for f in files})
    return {"files": {f: sha((project.root / f).read_bytes()) for f in names},
            "tests": turn({f: ids for mine, files, _ in runs.values() for f, ids in files_with(project.root, files, mine).items()})}


def own_behaviors(task, idents, default):
    wrong = [i for i in idents if i not in task.all()]
    if wrong:
        raise Refuse("断链", f"{'、'.join(wrong)} 不归 {task.id} 管", f"package/tasks/{task.id}.md", "写这张卡自己的行为：" + "、".join(task.behaviors))
    return list(dict.fromkeys(idents)) or default


def to_borrow(project, state, task, idents):
    """要借来当红灯的：重开的卡，借别的已关的卡的测试，一个字不许改。"""
    wanted = [i for i in dict.fromkeys(idents) if i not in task.behaviors and i in state.owner]
    if not wanted or not task.done_n:
        return []
    busy = [i for i in wanted if not state.tasks[state.owner[i]].closed and not (state.tasks[state.owner[i]].done_n and state.green(i))]
    if busy:
        raise Refuse("断链", f"{'、'.join(busy)} 归 {state.owner[busy[0]]} 管，那张卡还没关，不能借", f"package/tasks/{state.owner[busy[0]]}.md", "它自己会做；要借的是做成过、现在又红了的")
    early = [i for i in wanted if state.waits(i, task.id)]
    if early:
        raise Refuse("没先失败", f"接头测试 {waits_line(state, early, task.id)}，本来就红着，借来证明不了这张卡的毛病", "package/plan.json 的 handoffs", "用这张卡自己的行为写一条能重现毛病的测试")
    need_same_tests(project, state, task, wanted, f"借来的红灯，测试一个字不改。测试本身错了，就重开 {state.owner[wanted[0]]} 去改它")
    return wanted


def need_open(task, project):
    if task.closed:
        raise Refuse("测试变了", f"{task.id} 已经关了", "construction/log.jsonl", "有毛病就 " + project.command(f'reopen {task.id} "为什么"'))


# ---- 考测试工具 ----

VITEST_EXAM = """import { expect, test } from 'vitest'
let tries = 0
test('B-9901 会过', () => { expect(1).toBe(1) })
test('B-9902 会失败', () => { expect(1).toBe(2) })
test.skip('B-9903 跳过', () => { expect(1).toBe(1) })
test('B-9904 重试才过', { retry: 2 }, () => { tries += 1; expect(tries).toBe(2) })
"""
PLAYWRIGHT_EXAM = """import { expect, test } from '%s'
const open = async (page: any) => { if (test.info().project.use.baseURL) await page.goto('/') }
test('B-9901 会过', async ({ page }) => { await open(page); expect(1).toBe(1) })
test('B-9902 会失败', async ({ page }) => { await open(page); await expect(page.locator('#ordexa-not-there')).toBeVisible({ timeout: 300 }) })
test.skip('B-9903 跳过', async () => { expect(1).toBe(1) })
test.describe('重试', () => {
  test.describe.configure({ retries: 2 })
  test('B-9904 重试才过', async ({}, info) => { expect(info.retry).toBe(1) })
})
"""
PYTEST_EXAM = """import pytest
def test_pass(record_xml_attribute): record_xml_attribute('name', 'B-9901 会过')
def test_fail(record_xml_attribute): record_xml_attribute('name', 'B-9902 会失败'); assert 1 == 2
@pytest.fixture
def skipped(record_xml_attribute): record_xml_attribute('name', 'B-9903 跳过'); pytest.skip('x')
def test_skip(skipped): pass
def test_crash(record_xml_attribute): record_xml_attribute('name', 'B-9904 崩掉'); raise ConnectionRefusedError('x')
"""
AXE_EXAM = """import OrdexaAxe from '@axe-core/playwright'
%s
const page1 = '<!doctype html><html lang="zh"><head><title>小测试</title></head><body><main><h1>小测试</h1><button>批准</button></main></body></html>'
for (const [ident, scan] of [%s] as [string, any][]) for (const [n, html] of [[1, page1], [2, page1.replace('批准</button>', '批准</button><button></button>')]] as [number, string][])
  test(`${ident}-${n} axe 助手`, async ({ page }, info) => {
    await page.route('**/ordexa-exam-*', (route) => route.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body: html }))
    await page.goto(`http://ordexa.invalid/ordexa-exam-${n}`)
    const own = await new OrdexaAxe({ page }).setLegacyMode(await page.evaluate(() => navigator.userAgent.includes('Electron/'))).analyze()
    await info.attach('ordexa-rules', { body: JSON.stringify([own.violations, own.passes, own.incomplete, own.inapplicable].flat().map((r) => r.id)), contentType: 'application/json' })
    await scan(page, info, n === 1 ? '没毛病' : '有毛病')
  })
"""
RULES_EXAM = """%s
test.describe.configure({ mode: 'parallel' })
const page3 = (text: string) => `<!doctype html><html lang="zh-CN"><head><meta name="viewport" content="width=device-width"><title>小测试</title></head><body><main data-main><h1>小测试</h1><p>${text}</p></main></body></html>`
for (const [ident, own] of [%s] as [string, any][]) for (const [n, text] of [[1, '一切正常'], [2, '申领人：undefined']] as [number, string][])
  (own.test ?? test)(`${ident}-${n} checkState`, async ({ page }: any, info: any) => {
    if (info.timeout) info.setTimeout(Math.max(info.timeout, 30_000))
    await page.route('**/ordexa-exam-*', (route: any) => route.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body: page3(text) }))
    await page.goto(`http://ordexa.invalid/ordexa-exam-${n}`)
    await own.checkState(page, info, n === 1 ? '没毛病' : '有毛病', { role: '考试' })
  })
"""
EXPECTED = {"B-9901": "passed", "B-9902": "failed:assertion", "B-9903": "skipped", "B-9904": "flaky"}
JUNIT_EXAM = {"B-9901": ("会过", ("passed",)), "B-9902": ("会失败", ("failed:assertion",)), "B-9903": ("跳过", ("skipped", "missing")), "B-9904": ("崩掉", ("failed:error", "missing"))}


def exam_file(pattern):
    """按这一层的文件规则起一个名字：tests/api/**/*.test.ts → tests/api/ordexa-exam.test.ts"""
    name = re.sub(r"\{([^,}]*)[^}]*\}", r"\1", pattern).replace("**/", "")
    folder, _, last = name.rpartition("/")
    last = last.replace("**", "*").replace("*", "ordexa-exam", 1).replace("*", "")
    return f"{folder.replace('*', 'exam')}/{last}".lstrip("/")


def beside(target, helper):
    """target 那个测试文件里，引 helper 该怎么写。"""
    path = os.path.relpath(helper, os.path.dirname(target) or ".").replace(os.sep, "/")
    return re.sub(r"\.tsx?$", "", path if path.startswith(".") else "./" + path)


def helper_exam(target, scans, checks):
    """接在小测试后面，考两种助手，一次跑完。返回 ({编号: axe 助手}, {编号: checkState 的文件}, 代码)。"""
    def part(code, helpers, first, how):
        names = {f"B-99{first + i}": helper for i, helper in enumerate(helpers)}
        imports = "\n".join(how.format(i=i, path=beside(target, h)) for i, h in enumerate(helpers))
        return names, code % (imports, ", ".join(f"['{ident}', own{first}_{i}]" for i, ident in enumerate(names))) if helpers else ""
    axe, one = part(AXE_EXAM, scans, 10, "import {{ expectNoA11yViolations as own10_{i} }} from '{path}'")
    rules, two = part(RULES_EXAM, checks, 50, "import * as own50_{i} from '{path}'")
    return axe, rules, one + two


def exam_places(state):
    """每一层考哪几份助手：{层: (axe 助手, checkState)}。只考在它那个目录里的；同一个目录、同一组尺寸的几层，考第一层就够。

    checkState 转手导出来的，只考测试真的在用的那一份：另一份的 test 可能开不了页面。"""
    package, out, seen = state.package, {}, set()
    if not state.has_pages():
        return out
    walks = {package.surface_of(p).get("walk") for p in package.browser_pages()} if package.has_surfaces() else set(package.layers())
    places = {n: x.get("in", "") for n, x in package.layers().items() if x["kind"] == "playwright" and n in walks}
    every = {x.get("in", "") for x in package.layers().values()}
    for name, place in places.items():
        key = place, package.sizes_for(name)
        if key in seen:
            continue
        seen.add(key)
        scans, checks = ([f for f in state.helpers_with(n) if max((p for p in every if not p or f.startswith(p + "/")), key=len, default="") == place] for n in HELPERS)
        used = {g for f in checks for g in imported(package.project.root, f, (package.project.root / f).read_text(encoding="utf-8", errors="replace"))}
        out[name] = scans, [f for f in checks if f not in used] or checks
    return out


def own_exam(project, state, recorder, name, layer, quiet):
    """工具不会写的语言：跑项目自己写的四个小测试，看读得对不对。文件留在仓库里，不算哪一层的测试。"""
    path, spot_in = layer["exam"], f"package/commands.json 的 test.{name}.exam"
    how = "写四个小测试，标题带上编号：" + "、".join(f"{i} {word}" for i, (word, _) in JUNIT_EXAM.items()) + "。会失败的那个断言 1 等于 2，崩掉的那个在断言之前就抛错或者让程序退出"
    text = (project.root / path).read_text(encoding="utf-8", errors="replace") if (project.root / path).is_file() else ""
    lost = [f"{i} {word}" for i, (word, _) in JUNIT_EXAM.items() if not reports.mentions(text, i)]
    if lost:
        return [Refuse("没通过", f"{name} 层的小测试" + (f"里没有 {'、'.join(lost)}" if text else f"还没写：没有 {path}"), spot_in, f"在 {path} 里" + how)]
    report, code = run_layer(recorder, name, layer, [path], state.package.sizes_for(name))
    problems, where = broken(recorder, name, [path], report), spot(recorder, name, [path])
    said = recorder.said(name)
    for ident, (word, fine) in JUNIT_EXAM.items():
        got = outcome(state.package, report, ident)[0]
        if got == "missing" and got in fine and not reports.mentions(said, ident):
            only_said = all(re.match(r"\s*(#|//|--|/?\*|;|<!--)", x) for x in text.splitlines() if reports.mentions(x, ident))
            if word == "跳过" and not only_said:
                quiet.append(name)  # 有的测试工具跳过了连名字都不打印
                project.remind(f"{name} 层跳过的那个小测试，报告和这一次的输出里都没有它：跳过读得对不对没考过。测试工具能打印跳过的名字，就在 run 里打开")
                continue
            problems.append(Refuse("没通过", f"{name} 层的小测试 {ident} {word}，报告里没有它，这一次的输出里也没有：没真跑过，不算考过", where, f"在 {path} 里真写一个，标题带上 {ident}，不能只在注释里提一句。报告里不写它的，让 run 把测试工具的输出原样打印出来，里面要看得到它的名字"))
        elif got not in fine and not (got == "missing" and problems):
            problems.append(Refuse("没通过", f"{name} 层的小测试 {ident} {word}，应该读成“{WORDS[fine[0]]}”，读出来是“{WORDS[got]}”", where, "看原始输出和报告：崩掉、起不来的要写成 <error>，断言失败的写成 <failure>，跳过的写成 <skipped>；转报告的那一步写错了就改它"))
    if code == 0:
        problems.append(Refuse("没通过", f"{name} 层有测试失败，命令却返回 0", where, "去掉 run 命令里 || true 之类吞掉退出码的写法"))
    return problems


def exam(project):
    state = ready(project)
    layers, problems = state.package.layers(), []
    if state.package.problems:
        raise Refusals(state.package.problems)
    helpers, places = state.examined(), exam_places(state)  # 开考前的指纹：考的是这一份
    for name, (scans, checks) in places.items():
        place = layers[name].get("in", "")
        folder, whose = f"{place + '/' if place else ''}tests/support/", f"{name} 层看的页面，{place + '/ 的' if place else ''}测试目录里"
        if not checks:
            problems.append(Refuse("没通过", f"有页面，可{whose if len(places) > 1 else '测试目录里'}没有哪个文件导出 checkState，页面没法照规则查", folder + "page.ts",
                                   "从起步模板里抄 tests/support/page.ts 和 axe.ts：export async function checkState(page, testInfo, state, { role, fails })"))
        if not scans:
            problems.append(Refuse("没通过", f"有页面，可{whose if len(places) > 1 else '测试目录里'}没有哪个文件导出 expectNoA11yViolations，页面没法扫 axe", folder + "axe.ts",
                                   "照 package/guide/0-setup.md 的“搭骨架”写一个，或从起步模板里抄：export async function expectNoA11yViolations(page, testInfo, state)"))
    when = {f: (project.root / f).stat().st_mtime_ns for f in state.turners()}
    recorder = Recorder(project, project.new_dir("runs", "exam"))
    start_services(recorder, state.package.commands())
    skipped, quiet = [], []  # 工具不会写小测试、项目也没写的；跳过了连名字都看不到的
    for name, layer in layers.items():
        target = exam_file(layer["files"][0])
        content = {"vitest": VITEST_EXAM, "playwright": PLAYWRIGHT_EXAM}.get(layer["kind"])
        expected = dict(EXPECTED)
        if layer["kind"] == "junit":
            if layer.get("exam"):
                problems += own_exam(project, state, recorder, name, layer, quiet)
                continue
            if not target.endswith(".py"):
                project.remind(f"{name} 层：这种语言的小测试工具不会写，没有考。请自己放一个会失败的测试，看 red 认不认")
                skipped.append(name)
                continue
            content, expected["B-9904"] = PYTEST_EXAM, "failed:error"
            project.remind(f"{name} 层读的是 JUnit，它看不出重试过：不要给测试开重试")
        axe, rules, (scans, checks) = {}, {}, places.get(name, ([], []))
        if layer["kind"] == "playwright":  # test 从测试真的在用的那个文件引：桌面程序的 page 不是浏览器开的
            own = next((f for f in checks if {f} <= set(state.helpers_with("test")) & set(state.helpers_with("expect"))), "")
            content = content.replace("%s", beside(target, own) if own else "@playwright/test")
            axe, rules, more = helper_exam(target, scans, checks)
            content += more
        path = project.root / target
        if path.exists():
            raise Refuse("测试变了", "要放小测试的位置已经有文件了", target, "挪开这个文件再考")
        project.write(path, content)
        try:
            report, code = run_layer(recorder, name, layer, [target], state.package.sizes_for(name))
        finally:
            path.unlink()
        if layer["kind"] == "junit" and re.search("No module named '?pytest", "\n".join([recorder.said(name), *report.problems])):
            problems.append(Refuse("没通过", f"{name} 层没写 exam，工具放了 pytest 写法的小测试，可这里没有 pytest", spot(recorder, name, [target]), f"不是用 pytest 跑的：在 package/commands.json 的 test.{name} 里加 exam，写一个文件，里面是会过、会失败、跳过、崩掉四个小测试（" + project.command('change begin "加 exam"') + "）。是用 pytest 跑的，把它装上"))
            continue
        if report.problems and not report.tests:
            problems += broken(recorder, name, [target], report)
            continue
        problems += broken(recorder, name, [target], report)
        for ident, want in expected.items():
            got = outcome(state.package, report, ident)[0]
            if got != want:
                problems.append(Refuse("没通过", f"{name} 层的小测试 {ident} 应该读成“{WORDS[want]}”，读出来是“{WORDS.get(got, got)}”", spot(recorder, name, [target]),
                                       "看原始输出：多半是 run 命令没把后面加的参数传给测试工具，或者配置改了报告"))
        problems += [Refuse("无障碍", what, spot(recorder, name, [target]), fix) for what, fix in reports.exam_axe(report, axe)]
        problems += [Refuse("页面没过", what, spot(recorder, name, [target]), fix) for what, fix in reports.exam_rules(report, rules, [s.name for s in state.package.sizes(name)])]
        if code == 0:
            problems.append(Refuse("没通过", f"{name} 层有测试失败，命令却返回 0", spot(recorder, name, [target]), "去掉 run 命令里 || true 之类吞掉退出码的写法"))
    problems += [Refuse("没通过", f"{f} 是跑测试时写出来的，却没写进 .gitignore：留着它，以后每条命令都会说转报告的脚本改过了", f, f"把 {f} 写进 .gitignore（已经提交了的，先 git rm --cached），再考一次")
                 for f in state.turners() if when.get(f) != (project.root / f).stat().st_mtime_ns]
    finish(recorder, problems)
    project.log("exam", layers=state.exam_key(), helpers=helpers, commit=project.head(), run=run_name(project, recorder))
    own = [n for n, x in layers.items() if x["kind"] == "junit"]
    groups = ([n for n in layers if n not in own], "跳过、重试"), ([n for n in own if n not in skipped + quiet], "跳过、崩掉"), (quiet, "崩掉")
    told = [f"{'、'.join(rows)} {'各层' if rows[1:] else '层'}的通过、失败、{last}都读得对" for rows, last in groups if rows]
    told += [f"{'、'.join(rows)} 层没有考{what}" for rows, what in ((quiet, "跳过"), (skipped, "")) if rows]
    return f"测试工具考过了：{'；'.join(told)}。" + (f"axe 助手也考过了：{'、'.join(f for a, _ in places.values() for f in a)}。checkState 也考过了：{'、'.join(f for _, c in places.values() for f in c)}。" if places else "")


# ---- red / green / refactor ----

def red(project, ident, idents):
    state = ready_to_test(project)
    task = need_task(state, ident)
    need_open(task, project)
    borrowed = to_borrow(project, state, task, idents)
    idents = [*borrowed, *own_behaviors(task, [i for i in idents if i not in borrowed], [] if borrowed else task.pending("none"))]
    if not idents:
        raise Refuse("没先失败", f"{ident} 的行为都已经先失败过了", f"package/tasks/{ident}.md", "要重做某一条，就在命令后面写上它的编号")
    if task.reopened and not borrowed and not state.due(idents):
        raise Refuse("没先失败", f"接头测试 {waits_line(state, idents)}，本来就红着，证明不了 {ident} 重开的毛病（{task.reopened}）", "package/plan.json 的 handoffs", "写一条能重现毛病的测试：已有这条行为就加强它的测试，没有就加一条行为；和这条接头测试一起 red 也行")
    for d in task.card["depends"]:
        if not state.tasks[d].closed:
            project.remind(f"{ident} 依赖的 {d} 还没关")
    base = project.head()
    recorder, runs = run_behaviors(project, state, f"{ident}-red", idents, "没先失败")
    problems, behaviors = [], state.package.behaviors()
    results = results_of(state.package, runs)
    for layer, (mine, files, report) in runs.items():
        problems += broken(recorder, layer, files, report, "没先失败")
        for i in mine:
            status, message = results[i]
            where, waits = spot(recorder, layer, files), "、".join(state.waits(i))
            if i in borrowed:
                if status == "passed":
                    problems.append(Refuse("没先失败", f"{i} 现在是过的，借不来当红灯", where, "要借的是现在真的红着的；这张卡的毛病，用它自己的行为写一条能重现的测试"))
                elif status not in ("failed:assertion", "failed:error", "axe", "rules") and not (status == "missing" and report.problems):
                    problems.append(not_passed(recorder, layer, files, i, status, message, "没先失败"))
            elif status == "passed" and waits:
                problems.append(Refuse("没先失败", f"{i} 是接头测试，{waits} 还没合进来它就过了，那它没走 {waits} 的入口", where, f"走 {waits} 真的入口做出数据，不许拿样例顶"))
            elif status == "failed:error" and waits:
                problems.append(Refuse("没先失败", f"{i} 是接头测试，在等 {waits}，可它没走到断言，是{WORDS[status]}：{first_lines(message)}", where,
                                       f"从接口或页面走进去，不要引用 {waits} 还没有的文件：对方没做好时它回 404，断言就会失败"))
            elif status in ("passed", "axe", "rules"):
                problems.append(Refuse("没先失败", f"{i} 的测试一上来就过了，没证明它能抓住问题", where,
                                       f"测试写错了就改测试；行为真的早就成立，就用 {project.command(f'proof {i} --break <弄坏它的补丁>')}"))
            elif status != "failed:assertion" and not (status == "missing" and report.problems):
                fix = "先写一个空的实现（比如返回 undefined），让测试走到断言，再运行 red" if status == "failed:error" else \
                    f"测试标题里要写“{i} {behaviors[i]['title']}”，去掉 skip、only、重试"
                problems.append(Refuse("没先失败", f"{i} 的测试没有因为断言失败，是{WORDS[status]}" + (f"：{first_lines(message)}" if message else ""), where, fix))
    finish(recorder, problems)
    cases, said = {}, {}
    for layer, (mine, _, report) in runs.items():
        for i in mine:
            tests = report.of(i)
            cases[i] = {"failed": len([t for t in tests if t["status"] != "passed"]), "of": len(tests), "passed": [t["title"] for t in tests if t["status"] == "passed"]}
            if cases[i]["passed"]:
                project.remind(f"{i} 的 {len(tests)} 个情形里有 {len(cases[i]['passed'])} 个一上来就过了，看它们测没测到东西：" + "、".join(cases[i]["passed"]))
            if results[i][0] == "failed:assertion" and state.package.layers()[layer]["kind"] == "junit":
                said[i] = cases[i]["said"] = reports.one_line(reports.said_line(results[i][1]))
    rows = [r.split("\t") for r in project.git("diff", "--numstat", "--no-renames", "-z", "HEAD", "--", *EVERYTHING).text.split("\0") if r]
    added = {name: int(plus) if plus.isdigit() else 0 for plus, _, name in rows}
    for name in filter(None, project.git("ls-files", "-o", "--exclude-standard", "-z").text.split("\0")):
        added[name] = len((project.root / name).read_bytes().splitlines())
    touched = {f: added[f] for f in code_files(state.package, added)}  # 写进评审请求
    if sum(touched.values()) > 60:
        project.remind(f"红灯的时候业务代码加了 {sum(touched.values())} 行。空壳只要能让测试走到断言就行；真写了功能的，撤掉，看着测试失败再写")
    start = start_commit(project, state, task)
    project.log("red", task=ident, behaviors={i: results[i][0] for i in idents}, cases=cases, **seen_tests(project, runs), touched_code=touched,
                **({"borrowed": borrowed} if borrowed else {}), **waiting_row(state, idents, ident), base=base, start=start, commit=base, run=run_name(project, recorder))
    project.commit(f"{ident} red: {' '.join(idents)}")
    waits = waiting_row(state, idents, ident).get("waiting")
    return (f"{'、'.join(borrowed)} 借来当 {ident} 的红灯了：测试不动，把它做绿才算完。" if borrowed else "") \
        + (f"{'、'.join(i for i in idents if i not in borrowed)} {'都' if idents[1:] else ''}因为断言失败了，测试已提交。" if len(idents) > len(borrowed) else "") \
        + (f"{waits_line(state, waits)}：对方没合进来以前不催它。" if waits else "") \
        + ("\n工具靠字认的，看一眼是不是真停在断言上：" + "".join(f"\n  {i}：{x}" for i, x in said.items()) if said else "")


def waiting_row(state, idents, me=""):
    """还在等对方的接头测试，日志里写明等谁。"""
    found = {i: state.waits(i, me) for i in idents if state.waits(i, me)}
    return {"waiting": found} if found else {}


def need_same_tests(project, state, task, idents, again=""):
    """这些行为的测试文件，和最近一次认可（red、proof 或 done）时一字不差。"""
    _, where = pick_files(state.package, project.files(), project.root, idents)
    again = again or f"真要改测试，改完重新运行 {project.command('red ' + task.id + ' B-…')}（看不到失败就用 proof）"
    for ident in idents:
        for name in dict.fromkeys(state.where.get(ident, []) + where.get(ident, [])):
            path = project.root / name
            if name not in state.accepted:
                raise Refuse("测试变了", f"red 之后多出了带 {ident} 的测试文件：{name}", name, "先对它运行 " + project.command(f"red {task.id} {ident}"))
            if not path.is_file():
                raise Refuse("测试变了", f"{name} 不见了，它里面有 {ident} 的测试", name, "还原它；" + again)
            if sha(path.read_bytes()) != state.accepted[name]:
                raise Refuse("测试变了", f"{name} 在 red 之后又改过", name, "还原它；" + again)
    need_files(state.package, idents, where, "测试变了")


def judge_pass(state, recorder, runs, may_fail=(), name="没通过", closing=None):
    """点名的行为都要过；别的测试不能红，除了 may_fail 里的行为，和两边还没都做好的接头测试。
    closing：正在收口哪一块、哪个 START；最后的全量和合并是空的。这时没有开着的卡，修要先重开。"""
    def later(reds):
        return repair(recorder.project, "" if name == "合不进来" else latest_done(state, closing), reds)
    problems, results = [], results_of(state.package, runs)
    may_fail = {*may_fail, *(b for b in state.givers if state.loose(b))}
    for layer, (mine, files, report) in runs.items():
        problems += broken(recorder, layer, files, report, name)
        for i in mine:
            status, message = results[i]
            if status != "passed" and not (status == "missing" and report.problems):
                bad = not_passed(recorder, layer, files, i, status, message, name)
                if closing is not None and status == "failed:assertion" and i not in state.joints:
                    bad.fix = later([i])
                if i in state.joints and closing is not None:
                    bad = Refuse(name if name == "合不进来" else "没接上", f"接头没接上：{bad.what}", bad.where, f"两边都在了，它必须过，由后合的那一块接上：重开它自己的一张卡，用 red T-… {i} 拿它当红灯，测试不改，改到通过")
                problems.append(bad)
        for test in report.failed():
            ids = re.findall(r"(?<![A-Za-z0-9-])B-\d{2,}", test["title"])
            if not any(i in mine for i in ids) and not (ids and all(i in may_fail for i in ids)):
                problems.append(Refuse(name, f"别的测试红了：{test['title']}：{first_lines(test['message'], 2)}", spot(recorder, layer, files), later([i for i in ids if i in state.owner]) if closing is not None else "修好它；不许用改弱旧测试的办法"))
    return problems, {i: s for i, (s, _) in results.items()}


def green(project, ident, idents):
    state = ready_to_test(project)
    task = need_task(state, ident)
    need_open(task, project)
    idents = own_behaviors(task, idents, state.due(task.pending("red")))
    waits = [i for i in idents or task.pending("red") if state.waits(i)]
    if waits and (idents or not task.pending("none")):
        raise Refuse("没通过", f"接头测试 {waits_line(state, waits)}，现在过不了", "package/plan.json 的 handoffs", "不用 green 它，" + ("命令后面别写它的编号" if state.due(idents) else "接着做：" + project.command(f"refactor {ident}")))
    early = [i for i in idents if task.behaviors.get(i) == "none"]
    if early or not idents:
        raise Refuse("没先失败", f"{'、'.join(early) or ident} 还没有先失败过", f"package/tasks/{ident}.md", "先运行 " + project.command(f"red {ident}"))
    need_same_tests(project, state, task, idents)
    commit = project.head()
    recorder, runs = run_behaviors(project, state, f"{ident}-green", idents)
    waiting = [i for i in task.pending("none", "red") if i not in idents]
    problems, results = judge_pass(state, recorder, runs, waiting)
    finish(recorder, problems)
    project.log("green", task=ident, behaviors=results, tree=project.tree(), commit=commit, run=run_name(project, recorder))
    project.commit(f"{ident} green: {' '.join(idents)}")
    return f"{'、'.join(idents)} 通过了，已提交。"


def need_all_green(state, task, project):
    left = task.pending("none") + state.due(task.pending("red"))
    if left:
        raise Refuse("没通过", f"{task.id} 还有行为没做完：{'、'.join(left)}", f"package/tasks/{task.id}.md", "先走完 red 和 green。" + project.command("next"))
    if task.reopened:
        raise Refuse("没先失败", f"{task.id} 重开之后还没有能重现问题的测试（{task.reopened}）", f"package/tasks/{task.id}.md",
                     f"用 change 加一条行为，再运行 red；或者改强旧测试后重新运行 {project.command('red ' + task.id + ' B-…')}")


def refactor(project, ident, reason=None):
    state = ready_to_test(project)
    task = need_task(state, ident)
    need_open(task, project)
    need_all_green(state, task, project)
    need_same_tests(project, state, task, task.all())
    idents = state.due(task.all())
    if not project.dirty() and not reason and not task.refactor:
        project.remind("代码没有改动。真没什么可整理的，下次写上 --none \"理由\"")
    commit = project.head()
    recorder, runs = run_behaviors(project, state, f"{ident}-refactor", idents)
    problems, results = judge_pass(state, recorder, runs)
    finish(recorder, problems)
    rules = rules_count(state.package, runs)
    project.log("refactor", task=ident, behaviors=results, rules=rules, **evidence(runs), tree=project.tree(), none=reason, commit=commit, run=run_name(project, recorder))
    project.commit(f"{ident} refactor" + (f": 没有整理，{reason}" if reason else ""))
    return f"{ident} 的全部测试都过，已提交。" + (rules_line(rules) + "。" if rules else "")


def code_files(package, names):
    """这些文件里的业务代码；和代码放在一起的测试不算。"""
    tests = {f for layer in package.layers().values() for f in layer_files(names, layer)}
    return sorted(f for f in names if f not in tests and matches(f, package.commands().get("code") or []))


def start_commit(project, state, task):
    """这张卡开始时的代码在哪个提交：它第一次 red 或 proof 之前，最近一次 done；还没有卡关过，就是收到的包。"""
    from review import first_commit
    return (state.last_done if task.base is None else task.base) or first_commit(project)


def broken_by(project, patch, ours, names):
    """这些文件打上补丁以后的样子。在临时目录里打，不动工作区。打不上返回 None。"""
    with tempfile.TemporaryDirectory(prefix="ordexa-patch-") as folder:
        folder = Path(folder).resolve()
        put_back(folder, snapshot(project.root, names))
        done = project.git("apply", ours, "-", data=patch, check=False, cwd=folder, env={"GIT_CEILING_DIRECTORIES": str(folder.parent)})
        return None if done.returncode else snapshot(folder, names)


def try_old_code(project, state, task, ident, commit):
    """业务代码换回那个提交的样子，拿现在的测试跑一次。返回 (为什么不过, 在哪, 换了哪些文件, recorder)；过了，第一样是空的。"""
    names = project.git("diff", "--name-only", "--no-renames", "-z", commit).text + project.git("ls-files", "-o", "--exclude-standard", "-z").text
    moved = code_files(state.package, {f for f in names.split("\0") if f})
    if not moved:
        return "", "", [], None  # 和现在一样，现在的刚跑过
    with tempfile.TemporaryDirectory(prefix="ordexa-before-") as folder:
        env = {"GIT_INDEX_FILE": os.path.join(folder, "index")}
        project.git("read-tree", commit, env=env)
        there = set(project.git("ls-files", "-z", env=env).text.split("\0"))
        project.git("checkout-index", "-z", "--stdin", f"--prefix={folder}/old/", env=env, data="".join(f + "\0" for f in moved if f in there).encode())
        before = snapshot(Path(folder) / "old", moved)
    for name, data in with_main(project, state, commit, moved).items():
        before[name] = None if data is None else (data, before[name][1] if before[name] and before[name][1] is not None else 0o644)
    now = snapshot(project.root, moved)
    before = {f: item for f, item in before.items() if mark(item) != mark(now[f])}
    moved = sorted(before)
    if not moved:
        return "", "", [], None
    with swapped(project, before):
        recorder, runs = run_behaviors(project, state, f"{task.id}-proof-before", [ident], keep_shots=False)
    (layer, (_, files, report)), = runs.items()
    status, message = results_of(state.package, runs)[ident]
    if status == "passed" and not report.problems:
        return "", spot(recorder, layer, files), moved, recorder
    return f"{WORDS.get(status, status)}：{first_lines(message or ' '.join(report.problems))}", spot(recorder, layer, files), moved, recorder


def with_main(project, state, commit, names):
    """在一路里：commit 之后才合进来的主线改动，不是这张卡写的，要算在“以前”里。返回 {文件: 以前加上主线改动的内容}，只有主线动过的。"""
    if not state.theirs or project.ancestor(state.theirs, commit):
        return {}
    base = project.git("merge-base", commit, state.theirs).text.strip()
    theirs = set(project.git("diff", "--name-only", "--no-renames", "-z", base, state.theirs).text.split("\0"))
    out = {}
    for name in (n for n in names if n in theirs):
        was, old, new = (project.blob(c, name) for c in (base, commit, state.theirs))
        if old != was and old is not None and new is not None:  # 两边都改过：合一次，合不拢就用主线的
            with tempfile.TemporaryDirectory(prefix="ordexa-three-") as folder:
                paths = [Path(folder) / n for n in ("old", "was", "new")]
                for path, data in zip(paths, (old, was or b"", new)):
                    path.write_bytes(data)
                done = project.git("merge-file", "-p", *map(str, paths), check=False)
                new = done.stdout if done.returncode == 0 else new
        out[name] = new
    return out


def red_commit(project, event, span="HEAD"):
    """那次 red（或 proof）之后工具自己做的提交：第一个带着这行记录的。合并过、改写过历史，找不到就是空的。"""
    rows = project.git("log", "--reverse", "--format=%H %s", "-S" + json.dumps(event["run"]), span, "--", "construction/log.jsonl").text.splitlines()
    commit, _, subject = (rows or [" "])[0].partition(" ")
    return commit if subject.startswith(f"{event['task']} {event['event']}: ") else ""


def need_code_after_test(project, state, task, ident):
    """早就成立，还是代码先写了：拿现在的测试去跑以前的业务代码。

    先失败过的，跑那次 red 时的代码：不过，说明当时真的还没做；都过，说明那次只是测试写错了。只有过 proof 的不用再查。
    从没先失败过的，和失败都不算数的，跑这张卡开始时的代码：过，才是早就成立。"""
    void = ""
    if ident in state.failed_once:
        reds = []
        for event in state.failed_once[ident]:
            commit = red_commit(project, event)
            if not commit:
                project.remind(f"找不到 {event['run']} 那次 red 的提交（历史合并过或改写过），没法核对 {ident} 当时是不是真的没做")
                return
            if try_old_code(project, state, task, ident, commit)[0]:
                return
            reds.append(f"{event['run']}（{commit[:12]}）")
        if not reds:
            return
        void = f"{ident} 以前那次 red 不算数：{'、'.join(reds)}，拿现在的测试跑当时的业务代码，已经过了，那次失败只是测试写错了。"
    base = start_commit(project, state, task)
    why, where, moved, recorder = try_old_code(project, state, task, ident, base)
    if why:
        finish(recorder, [Refuse("没先失败", f"{void}代码先写了：业务代码换回 {task.id} 开始时的样子（{base[:12]}），{ident} 就不过（{why}）。它不是早就成立，是这张卡里先写了代码、后补的测试",
                                 f"{where}；这张卡动过的业务代码：{'、'.join(moved[:6])}" + ("…" if len(moved) > 6 else ""),
                                 f"撤掉让它成立的那段代码，运行 {project.command(f'red {task.id} {ident}')} 看到断言失败，再写回来。同一段代码会一起做出来的行为，下次放进同一次 red")])


def proof(project, ident, patch_file):
    state = ready_to_test(project)
    owner = state.package.owner(ident)
    if not owner:
        raise Refuse("断链", f"没有卡负责 {ident}", "package/tasks/", "写对编号")
    task = state.tasks[owner]
    need_open(task, project)
    try:
        with open(patch_file, "rb") as stream:
            patch = stream.read()
    except OSError as error:
        raise Usage(f"补丁读不了：{error}")
    ours = "--exclude=construction/*"  # git diff 会把工具自己的日志也带进补丁，跳过它
    listing = project.git("apply", ours, "--numstat", "-z", "-", data=patch, check=False)
    touched = [row.split("\t")[2] for row in listing.text.split("\0") if row.count("\t") >= 2]
    tests = [f for layer in state.package.layers().values() for f in layer_files(touched, layer)]
    bad = tests + [f for f in touched if f.startswith("package/")]
    if bad:
        raise Refuse("测试变了", "弄坏它的补丁只能改业务代码", "、".join(bad), "把补丁改成只动业务代码")
    spoiled = broken_by(project, patch, ours, touched) if touched else None
    if not spoiled:
        raise Refuse("没先失败", "这个补丁打不上", str(patch_file), "在当前代码上改坏它，运行 git diff --no-renames -- 改的文件 > 补丁文件，再 git checkout -- 改的文件 还原")
    commit = project.head()
    recorder, runs = run_behaviors(project, state, f"{owner}-proof", [ident])
    problems, _ = judge_pass(state, recorder, runs, [i for i, s in task.behaviors.items() if s != "green"])
    finish(recorder, problems)
    need_code_after_test(project, state, task, ident)
    project.write(recorder.folder / "break.patch", patch)
    with swapped(project, spoiled):
        recorder2, broken_runs = run_behaviors(project, state, f"{owner}-proof-broken", [ident], keep_shots=False)
    status, message = results_of(state.package, broken_runs)[ident]
    (layer, (_, files, _)), = broken_runs.items()
    if status not in ("failed:assertion", "axe", "rules"):
        finish(recorder2, [Refuse("没先失败", f"打上补丁后，{ident} 不是断言失败，是{WORDS[status]}：{first_lines(message)}", spot(recorder2, layer, files),
                                  "测试抓不住这个毛病：改强测试，或者换一个真正弄坏这条行为的补丁")])
    project.log("proof", task=owner, behaviors={ident: status}, **seen_tests(project, runs), base=commit, start=start_commit(project, state, task), commit=commit, run=run_name(project, recorder2))
    project.commit(f"{owner} proof: {ident}")
    return f"{ident}：代码弄坏时测试会失败，还原后通过。已提交。"


# ---- 关卡 ----

def weakened_tests(project, state, since):
    """since 这个提交以来，有人守着的测试（卡关着、重开着都算，别人的、自己的都算）里被改掉或删掉的行：[(文件, 行)]。"""
    if not since:
        return []
    names = [n for n in project.git("diff", "--name-only", "--no-renames", "-z", since, "HEAD").text.split("\0") if n]
    names = sorted({f for layer in state.package.layers().values() for f in layer_files(names, layer)})
    main, out = with_main(project, state, since, names), []
    for name in names:
        removed = [row for row, _ in gone_rows(project, state, name, main[name] if name in main else project.blob(since, name), project.blob("HEAD", name))]
        if removed:
            out.append((name, removed))
    return out


TEST_LINE = re.compile(r"\s*(?:(?:test|it|describe)\b[\w.]*\s*\(|(?:async\s+)?def\s+test)")


def gone_rows(project, state, name, old, new, span="HEAD"):
    """这个测试文件从 old 变成 new，有人守着的测试少了哪几行：[(行, 哪张卡的)]。

    一行归它上面最近一条写着编号的测试；在那以前的（引用、共用的准备）和没有编号的测试，归全文件。
    自己重新 red 过、那时就已经没有了的，是自己改的，不算少。span：到哪些提交里找那次 red。"""
    old, new = ([row for row in (data or b"").decode("utf-8", "replace").splitlines()] for data in (old, new))
    marks = [re.findall(r"(?<![A-Za-z0-9-])B-\d{2,}(?![0-9])", row) or ([""] if TEST_LINE.match(row) else None) for row in old]
    guard = state.guarded()
    here = {b for ids in marks for b in ids or () if b in guard}
    if not here:
        return []
    texts, out = {}, []

    def redone(b, row):
        """b 最近一次 red 或 proof 认的这个文件里，已经没有这一行了。"""
        if b not in texts:
            e = next((e for e in reversed(state.events) if e.get("ok") and e["event"] in ("red", "proof") and b in e["behaviors"] and b not in (e.get("borrowed") or ()) and name in e["files"]), None)
            commit = e and red_commit(project, e, span)
            texts[b] = {x.strip() for x in (project.blob(commit, name) or b"").decode("utf-8", "replace").splitlines()} if commit else None
        return texts[b] is not None and row not in texts[b]
    for tag, start, end, _, _ in difflib.SequenceMatcher(None, old, new).get_opcodes():
        for at in range(start, end) if tag in ("delete", "replace") else ():
            row, ids = old[at].strip(), next((ids for ids in reversed(marks[:at + 1]) if ids), [""])
            mine = [b for b in ids if b in here]
            if not row or (not mine and "" not in ids):
                continue
            cards = {state.owner[b] for b in here}
            ok = all(redone(b, row) for b in mine) if mine else len(cards) == 1 and any(redone(b, row) for b in here)
            if not ok:
                out.append((row, state.owner[(mine or sorted(here))[0]]))
    return out


def closed_behaviors(state, but=()):
    return [b for t in state.tasks.values() if t.closed and t.id not in but for b in t.behaviors]


def every_test(project, package, expected):
    """此刻全部测试文件的指纹，和 expected 这些行为写在哪几个里。done 和 merge 记下它。"""
    every = {name: sha((project.root / name).read_bytes()) for layer in package.layers().values() for name in layer_files(project.files(), layer)}
    return {"files": every, "tests": pick_files(package, list(every), project.root, expected)[1]}


def extra_files(project, task):
    """这张卡自己的提交里，动了表头 files 没写的文件。重开的卡只看上次关了以后的。"""
    from review import changed, commits_of, first_commit
    allowed = [f + "**" if f.endswith("/") else f for f in task.card["files"]]
    if not allowed:
        return []
    names = [f for c, _ in commits_of(project, task.done_commit or first_commit(project), "HEAD", [task.id], only=True) for f in changed(project, c + "^", c)]
    return sorted({f for f in names if not matches(f, allowed)})


def in_browser(package, ident):
    return package.layers()[package.behaviors()[ident]["layer"]]["kind"] == "playwright"


JS_TOKEN = re.compile(r"""(//[^\n]*|/\*.*?\*/)|'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`(?:\\.|[^`\\])*`""", re.S)


def tries_roles(text, name):
    """这份测试里，tryEveryRole 点了这个接口的名。名单放在变量里的，看文件里有没有写着它。"""
    text = JS_TOKEN.sub(lambda m: "" if m.group(1) else m.group(), text)
    quoted = re.compile(rf"""(['"`]){re.escape(name)}\1""")
    calls = re.findall(r"\btryEveryRole\s*\(([^)]*)\)", text)
    return any(quoted.search(c) for c in calls) or bool(quoted.search(text)) and any(re.search(r"[A-Za-z_$]", re.sub(r"""(['"`]).*?\1""", "", c)) for c in calls)


def need_every_role(project, state, task, idents):
    """covers 写了“接口:roles”的，它的测试要真的拿每个角色试过这个接口。没有 tryEveryRole 的项目（别的语言），至少写着接口的名字或路径。"""
    package, lost = state.package, []
    where, helper = pick_files(package, project.files(), project.root, idents)[1], state.helpers_with("tryEveryRole")
    for ident in idents:
        texts = {f: (project.root / f).read_text(encoding="utf-8", errors="replace") for f in where.get(ident, [])}
        for name in [c[:-len(":roles")] for c in package.behaviors()[ident].get("covers") or [] if c.endswith(":roles")]:
            route = re.sub(r"\\\{[^/]*?\\\}", r"[^/\\s]+", re.escape(package.operations()[name]["route"])) + r"(?![\w/-])"
            if not any(tries_roles(t, name) if helper and re.search(r"\.[cm]?[jt]sx?$", f) else re.search(rf"\b{re.escape(name)}\b|{route}", t) for f, t in texts.items()):
                lost.append((ident, name, "、".join(texts)))
    if lost:
        ident = lost[0][0]
        how = f"在 {ident} 的测试里写 await tryEveryRole([{', '.join(repr(n) for i, n, _ in lost if i == ident)}])" if helper else "在这条行为的测试里拿每个角色和没登录的各调它一次，接口的名字或路径写在测试文件里"
        raise Refuse("没通过", "covers 说拿每个角色试过，测试里却没有试：" + "、".join(f"{i} 的 {n}" for i, n, _ in lost), lost[0][2],
                     f"{how}，再重新运行 {project.command('red ' + task.id + ' ' + ident)}（看不到失败就用 proof）。不该归它试的，用 change 改 acceptance.json 的 covers")


CHECK_FIRST = "类型错误、lint 报的都改好再 done。改了业务代码，先再跑 refactor；改了测试文件，先对它的行为重新 red（看不到失败就用 proof）"


def done(project, ident, reason=None):
    state = ready_to_test(project)
    task = need_task(state, ident)
    need_open(task, project)
    need_all_green(state, task, project)
    project.need_clean()
    due = state.due(task.all())
    if not task.refactor or task.refactor["tree"] != project.tree() or any(b not in task.refactor["behaviors"] for b in due):
        raise Refuse("没通过", f"{ident} 的代码在最近一次 refactor 之后又变了，或者还没跑过 refactor", "construction/log.jsonl", "先运行 " + project.command(f"refactor {ident}"))
    need_same_tests(project, state, task, task.all())
    need_every_role(project, state, task, due)
    weak = weakened_tests(project, state, state.last_done)
    if weak and not reason:
        raise Refuse("测试变了", "关过的任务的旧测试被改掉或删掉了 " + str(sum(len(r) for _, r in weak)) + " 行",
                     "；".join(f"{n}：{r[0][:80]}" for n, r in weak[:4]), f"还原它们；是这张卡自己的，就重新 red 那一条；真该改别人的，就写理由：{project.command(f'done {ident} --tests-changed 理由')}")
    package, commit = state.package, project.head()
    # 只跑这块业务的：全部的在收口时跑，合并时从安装开始跑
    unit = [b for t in state.units[state.home[ident]]["tasks"] if state.tasks[t].closed for b in state.tasks[t].behaviors]
    mine = [b for b in dict.fromkeys([*state.due(unit), *due]) if not in_browser(package, b) and not package.staged(b)]
    recorder, runs = run_behaviors(project, state, f"{ident}-done", mine, check=CHECK_FIRST)
    problems, results = judge_pass(state, recorder, runs)
    # 浏览器的、量快慢的不重跑：代码和刚才那次 refactor 一字不差，那次跑过这张卡的全部测试
    browser = {b: task.refactor["behaviors"][b] for b in due if in_browser(package, b) or package.staged(b)}
    kinds = "、".join(word for word, some in (("浏览器", any(in_browser(package, b) for b in browser)), ("量快慢", any(package.staged(b) for b in browser))) if some)
    finish(recorder, problems)
    extra = extra_files(project, task)
    if extra:
        project.remind(f"{ident} 还动了卡里 files 没写的文件：{'、'.join(extra[:8])}" + ("…" if len(extra) > 8 else "") + "。不拦，会写进评审请求")
    project.log("done", task=ident, behaviors={**results, **browser}, browser_from=task.refactor["run"] if browser else None, extra_files=extra, **waiting_row(state, task.behaviors), **every_test(project, package, [*closed_behaviors(state), *task.behaviors]),
                tree=project.tree(), tests_changed=reason, weakened=[f"{n}: {line}" for n, rows in weak for line in rows], commit=commit, run=run_name(project, recorder))
    project.save_records(f"{ident} done")
    return f"{ident} 关了。这次跑了这块业务的 {len(results)} 条行为" + (f"，另外 {len(browser)} 条{kinds}的结果引用 construction/{task.refactor['run']}。" if browser else "。")


# ---- 收口和最后的全量 ----

def full_run(project, state, folder, expected, main=None, name="复验不一致", what=""):
    """干净克隆里：安装、起服务、检查、构建、全部测试。返回 (recorder, 结果, axe, 页面规则)。

    量快慢的层放最后，等别的都跑完，一条一条来；合并的时候不跑它。
    合并的时候 project 自己就是那份干净克隆，直接在里面跑；main 是主线，容器和截图用它的。what：收口哪个 START。"""
    refusal, merging, main = name, main is not None, main or project
    package, commands = state.package, state.package.commands()
    layers = sorted(((n, x) for n, x in package.layers().items() if not merging or x.get("when") != "stage"), key=lambda row: row[1].get("when") == "stage")
    target = clone(project, project.head(), scratch(project, f"full-{folder.parent.name}-{folder.name}")) if main is project else project.root
    recorder = Recorder(project, folder, cwd=target, env=environment(main, lending=False))
    try:
        for name in ("install", "services", "check", "build"):
            if commands.get(name):
                recorder.must(name, commands[name], refusal, "干净克隆里没有你机器上的现成东西：把缺的文件提交，把缺的步骤写进命令")
        tracked = [f for f in project.git("ls-files", "-z", cwd=target).text.split("\0") if f]
        runs = {}
        for name, layer in layers:
            mine = [b for b in expected if package.behaviors()[b]["layer"] == name]
            files = layer_files(tracked, layer)
            if files or mine:
                runs[name] = (mine, files, run_layer(recorder, name, layer, files, package.sizes_for(name))[0])
        save_shots(main, package, runs, fresh=True)
        problems, results = judge_pass(state, recorder, runs, name=refusal, closing=what)
        for name, (_, files, report) in runs.items():
            quiet = [t["title"] for t in report.tests if t["status"] == "skipped"]
            if quiet:
                project.remind(f"{name} 层有 {len(quiet)} 条测试被跳过：{quiet[0]}")
        axe = axe_count(package, results)
        rules = None if problems else rules_count(package, runs)
        recorder.evidence = evidence(runs)
        finish(recorder, problems, commit=project.head(), behaviors=results, axe=axe, rules=rules, **recorder.evidence)
        return recorder, results, axe, rules
    finally:
        if main is project:
            discard(target)


def axe_count(package, results):
    """这次扫了几页几个状态；有一个不过，前面就拦住了。"""
    rows = {(b["page"], s) for i, b in package.behaviors().items() if i in results and package.in_browser(b) and b.get("page") for s in b.get("states") or []}
    return {"pages": len({page for page, _ in rows}), "states": len(rows), "violations": 0} if rows else None


def close(project, ident):
    state = ready_to_test(project)
    project.need_clean()
    package, commit = state.package, project.head()
    for start in state.plan:
        if start["id"] == ident:
            return close_start(project, state, start, commit)
        for unit in start["units"]:
            if unit["id"] == ident:
                return close_unit(project, state, unit, commit)
    raise Refuse("断链", f"计划里没有 {ident}", "package/plan.json", "写计划里有的 U-… 或 S-…")


def close_unit(project, state, unit, commit):
    left = [t for t in unit["tasks"] if not state.tasks[t].closed]
    if left:
        raise Refuse("没通过", f"{unit['id']} 还有卡没关：{'、'.join(left)}", "construction/PROGRESS.md", "先关掉它们。" + project.command("next"))
    package, closed = state.package, [b for b in state.due(closed_behaviors(state)) if not state.package.staged(b)]  # 量快慢的等阶段收口再跑
    own = {b for t in unit["tasks"] for b in state.tasks[t].behaviors}
    pages = [b for b in closed if in_browser(package, b)
             and (b in own or package.behaviors()[b].get("journey") in (unit.get("journeys") or []) or unit["id"] in state.joints.get(b, ()))]
    recorder, runs = Recorder(project, project.new_dir("runs", f"{unit['id']}-close")), {}
    with Unchanged(project):
        start_services(recorder, package.commands())
        for name, layer in ((n, x) for n, x in package.layers().items() if x.get("when") != "stage"):
            mine = [b for b in (pages if layer["kind"] == "playwright" else closed) if package.behaviors()[b]["layer"] == name]
            files = layer_files(project.files(), layer)
            files = sorted(files_with(project.root, files, mine)) if layer["kind"] == "playwright" else files
            if files or mine:
                runs[name] = (mine, files, run_layer(recorder, name, layer, files, package.sizes_for(name))[0])
    save_shots(project, package, runs)
    problems, results = judge_pass(state, recorder, runs, closing=unit["id"])
    finish(recorder, problems)
    project.log("close", what=unit["id"], behaviors=results, **evidence(runs), commit=commit, run=run_name(project, recorder))
    project.save_records(f"{unit['id']} close")
    return f"{unit['id']} 收口了：全部非浏览器测试，和这块的页面测试、旅程，{len(results)} 条行为全过。" + slow_line(state, unit["id"], own)


def slow_line(state, unit, behaviors):
    slow = [b for b in behaviors if state.package.staged(b)]
    return f"量快慢的 {len(slow)} 条没跑，等 {state.start_of(unit)['id']} 收口时单独跑。" if slow else ""


def need_units(project, state, start):
    left = [u["id"] for u in start["units"] if not state.unit_closed(u)]
    if left:
        raise Refuse("没通过", f"{start['id']} 还有没收口的块：{'、'.join(left)}", "construction/PROGRESS.md", "先收口它们。" + project.command("next"))
    from review import need_review
    for unit in start["units"]:
        if state.alone(unit["id"]):  # 收口就评的块，自己那次要先过
            need_review(project, state, unit["id"])


def close_start(project, state, start, commit):
    from review import need_review
    if start is state.plan[-1]:
        raise Refuse("没通过", f"{start['id']} 是最后一个 START，由 verify 收口", "package/plan.json", "每块都收口以后运行 " + project.command("verify"))
    need_units(project, state, start)
    if state.reviewed_alone(start):
        need_review(project, state, start["id"])
    seams = [b for u in start["units"] for t in u["tasks"] for b in state.tasks[t].behaviors if state.waits(b)]
    if seams:
        raise Refuse("没接上", f"{start['id']} 还有接头测试在等：{waits_line(state, seams)}", "package/plan.json 的 handoffs", "先把等的那几块做完、合进来。" + project.command("next"))
    expected = state.due(closed_behaviors(state))
    recorder, results, axe, rules = full_run(project, state, project.new_dir("runs", f"{start['id']}-close"), expected, what=start["id"])
    tag = free_tag(project, start["id"])
    project.log("close", what=start["id"], behaviors=results, axe=axe, rules=rules, **recorder.evidence, tag=tag, commit=commit, run=run_name(project, recorder))
    project.save_records(f"{start['id']} close")
    project.git("tag", tag)
    from parallel import sweep
    sweep(project, [u["id"] for u in start["units"]])
    return f"{start['id']} 收口了：干净克隆里 {len(results)} 条行为全过，打了标签 {tag}。" + pages_line(axe, rules)


def pages_line(axe, rules):
    return "".join(line + "。" for line in (axe and axe_line(axe), rules and rules_line(rules)) if line)


def free_tag(project, name):
    tag, number = name, 1
    while project.git("rev-parse", "-q", "--verify", f"refs/tags/{tag}", check=False).returncode == 0:
        number += 1
        tag = f"{name}.{number}"
    return tag


def verify(project):
    """最后的全量。它跑的就是收口要跑的，所以顺便替最后一个 START 收口。"""
    state = ready_to_test(project)
    project.need_clean()
    early, last = [s["id"] for s in state.plan[:-1] if not state.start_closed(s)], state.plan[-1]
    if early:
        raise Refuse("没通过", f"前面的 START 还没收口：{'、'.join(early)}", "construction/PROGRESS.md", project.command("next"))
    need_units(project, state, last)
    folder, commit = project.new_dir("verify"), project.head()
    recorder, results, axe, rules = full_run(project, state, folder, list(state.package.behaviors()))
    tag = "" if state.start_closed(last) else free_tag(project, last["id"])
    if tag:
        project.log("close", what=last["id"], by="verify", tag=tag, commit=commit, run=run_name(project, recorder))
    project.log("verify", behaviors=results, axe=axe, rules=rules, **recorder.evidence, tree=project.tree(), commit=commit, run=run_name(project, recorder))
    project.save_records("verify")
    if tag:
        project.git("tag", tag)
        from parallel import sweep
        sweep(project, [u["id"] for u in last["units"]])
    return f"最后的全量过了：干净克隆里 {len(results)} 条行为全过，记录在 {project.rel(folder)}。" + pages_line(axe, rules) \
        + (f"\n{last['id']} 也收口了，打了标签 {tag}。" if tag else "") + state.package.not_run_lines()
