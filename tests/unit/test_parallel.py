"""几路同时写：开、各做各的、合。每一路真的是一份 worktree、一个进程。"""
import atexit
import itertools
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import unittest
from unittest import mock

import context  # noqa: F401
from support import Case, behavior, card, git, lines_package, write

import review
import settled
from base import Project
from runner import worker_count
from state import State, progress

NAMES = {"U-03": ("T-03", "B-013", "three"), "U-04": ("T-04", "B-014", "four"), "U-05": ("T-05", "B-015", "five"), "U-06": ("T-06", "B-016", "six")}
WALK = """set -e; cd {place}
printf 'v = 0\\n' > src/{name}.py
printf '%s\\n' "{b} 是 {want} | __import__('{name}').v == {want}" > tests/{name}.check
{tool} red {t} {b}
printf 'v = {want}\\n' > src/{name}.py
{tool} green {t}
{tool} refactor {t} --none 很短
{tool} done {t}
"""


class Several(Case):
    joint, saved, clean = "", "lines", True   # clean：样板块评过、演练过了，可以开路

    def files(self):
        return lines_package(self.joint)

    def setUp(self):
        super().setUp()
        if self.saved not in Case._saved:
            self.build(self.files())
            self.first_start()
            self.card_two()
            self.ordexa("close", "U-02")
            if self.clean:
                self.passed("U-02")
                self.ordexa("rehearse", says="第一次部署演练是试演")
            keep = self.box.parent / (self.box.name + "-lines-saved")  # 在 self.box 外面，要自己收
            shutil.copytree(str(self.root), str(keep), symlinks=True)
            atexit.register(shutil.rmtree, str(keep), True)  # addModuleCleanup 在 Python 3.9 里，没有 tearDownModule 就不跑
            Case._saved[self.saved] = keep
        else:
            shutil.copytree(str(Case._saved[self.saved]), str(self.root), symlinks=True)

    def place(self, unit):
        return self.root.resolve().parent / f"{self.root.name}-lines" / unit

    def at(self, unit, *args, **more):
        """在一路里运行。"""
        main, self.root = self.root, self.place(unit)
        try:
            return self.ordexa(*args, **more)
        finally:
            self.root = main

    def walk(self, unit, want=1, wait=True):
        """另开一个进程，把这一块的卡从 red 做到 done。"""
        task, b, name = NAMES[unit]
        script = WALK.format(place=f"'{self.place(unit)}'", tool=f"'{sys.executable}' package/tool/ordexa.py", t=task, b=b, name=name, want=want)
        process = subprocess.Popen(["/bin/sh", "-c", script], env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        return self.over(process) if wait else process

    def walk_here(self, unit):
        """不开路，在主线上做。"""
        kept, self.place = self.place, lambda _: self.root
        try:
            self.walk(unit)
        finally:
            self.place = kept

    def over(self, process):
        text = process.communicate()[0]
        self.assertEqual(process.returncode, 0, text)
        return text

    def both(self, *units):
        self.ordexa("line", *units)
        for process in [self.walk(u, wait=False) for u in units]:
            self.over(process)

    def rows(self, unit=None):
        path = (self.place(unit) if unit else self.root) / "construction/log.jsonl"
        return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]

    def shape(self):
        """重放日志以后的样子：每张卡、每块、认可的测试。提交号、时间、运行记录的编号不比。"""
        state = State(Project(self.root))
        return {"cards": {t.id: (dict(t.behaviors), t.closed, t.reopened, t.base, bool(t.refactor)) for t in state.tasks.values() if t.closed or t.last},
                "closes": sorted(state.closes), "opened": sorted(state.opened), "accepted": state.accepted, "where": state.where}

    def still(self):
        """主线的提交、文件，和 worktree 有几份。"""
        return git(self.root, "rev-parse", "HEAD"), git(self.root, "status", "--porcelain", "--", ".", ":(exclude)construction"), git(self.root, "worktree", "list").count("\n")

    def one_log(self):
        """n 从 1 排到头，编号不重，没有读不出来的行。"""
        rows = self.rows()
        self.assertEqual([r["n"] for r in rows], list(range(1, len(rows) + 1)))
        ids = [r["id"] for r in rows if r.get("id")]
        self.assertEqual(len(ids), len(set(ids)))
        runs = [r["run"] for r in rows if r.get("run")]
        for run in runs:
            json.loads((self.root / "construction" / run / "record.json").read_text(encoding="utf-8"))
        self.assertEqual(len(runs), len(set(runs)), "运行记录的目录撞了")
        return rows


class Together(Several):
    def test_two_at_once(self):
        """两个进程同时做，先后合进来；每一路自己写的一条不多一条不少，主线原来的一字不动。"""
        said = self.ordexa("line", "U-03", "U-04", says=["U-03 开好了", "U-04 开好了"])
        self.assertIn(str(self.place("U-03")), said)
        sheet = self.place("U-03").with_suffix(".md").read_text(encoding="utf-8")
        for text in ("派工单", "还开着 U-04，它占着：`src/four.py`", str(self.place("U-03"))):
            self.assertIn(text, sheet)
        for unit in ("U-03", "U-04"):  # 两边取到同一个号，目录也不撞
            self.at(unit, "exam")
        for process in [self.walk(u, wait=False) for u in ("U-03", "U-04")]:
            self.over(process)
        old = (self.root / "construction/log.jsonl").read_bytes()
        own = {u: [r["id"] for r in self.rows(u) if r.get("line") == u] for u in ("U-03", "U-04")}
        self.assertIn("交回主线的会话", self.at("U-03", "next"))
        self.ordexa("merge", "U-03", says=["U-03 合进主线了", "从安装开始跑"])
        self.ordexa("merge", "U-04", says="U-04 合进主线了")
        self.assertTrue((self.root / "construction/log.jsonl").read_bytes().startswith(old))
        rows = self.one_log()
        for unit, ids in own.items():
            self.assertEqual([r["id"] for r in rows if r.get("line") == unit], ids)
            self.assertEqual([r["event"] for r in rows if r.get("line") == unit], ["exam", "red", "green", "refactor", "done"])
        self.assertEqual(self.still()[1:], ("", 3))
        self.ordexa("merge", "U-03", ok=1, says="已经合进来了")
        import work
        project = Project(self.root)
        for row in rows:
            if row["event"] == "red" and row["ok"]:
                self.assertTrue(work.red_commit(project, row), row["run"])

    def test_conflict_goes_back(self):
        """两路都改了没人占着的同一个文件：第二路退回，说出文件；在那一路里合好，再合得进来。"""
        write(self.root, {"src/shared.py": "a = 1\n"})
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "共用的")
        self.both("U-03", "U-04")
        for unit, value in (("U-03", 3), ("U-04", 4)):
            two = (self.place(unit) / "tests/two.check").read_text(encoding="utf-8")
            write(self.place(unit), {"src/shared.py": f"a = {value}\n", "tests/two.check": two + f"B-002 第 {value} 组 | app.take({value}) == {5 - value}\n"})
            git(self.place(unit), "commit", "-qam", "顺手改了共用的")
        self.ordexa("merge", "U-03", says=["没有哪一路占着的文件", "src/shared.py"])
        before = self.still()
        said = self.ordexa("merge", "U-04", ok=1, says=["U-04 和主线冲突（合不进来）", "src/shared.py", "line"])
        self.assertNotIn("log.jsonl", said)
        self.assertEqual(self.still(), before)
        self.at("U-04", "line", ok=1, says=["2 个文件要手工解", "src/shared.py", "tests/two.check"])
        self.at("U-04", "red", "T-04", "B-014", ok=1, says="合并做到一半")
        self.ordexa("merge", "U-04", ok=1, says="合到一半")
        self.at("U-04", "line", ok=1, says="要手工解")
        git(self.place("U-04"), "add", "src/shared.py")
        write(self.place("U-04"), {"src/shared.py": "a = 7\n", "tests/two.check": two + "B-002 第 3 组 | app.take(3) == 2\nB-002 第 4 组 | app.take(4) == 1\n"})
        git(self.place("U-04"), "add", "src/shared.py", "tests/two.check")
        self.at("U-04", "line", says=["合进来了", "手工解过冲突的测试：tests/two.check"])
        self.assertEqual(git(self.place("U-04"), "status", "--porcelain"), "")
        self.assertIn("交回主线的会话", self.at("U-04", "next"))
        self.ordexa("merge", "U-04", says="合进主线了")
        self.assertEqual((self.root / "src/shared.py").read_text(), "a = 7\n")
        self.assertEqual([r["event"] for r in self.one_log() if r.get("line") == "U-04" and r["ok"]], ["red", "green", "refactor", "done", "synced"])

    def test_reviewers_see_what_was_settled_by_hand(self):
        """解冲突时手工改的只在合并提交里：请求里列出来，丢掉的测试旧行也算；git 自己合上的不列。"""
        near = "a = 1\nb = 1\nc = 1\nd = 1\n"
        write(self.root, {"src/shared.py": "a = 1\n", "src/side.py": "a = 1\n", "src/near.py": near, "tests/rules.txt": "数要对\n单子不动\n库存 1\n"})
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "共用的")
        self.both("U-03", "U-04", "U-05")
        for unit, n in (("U-03", 3), ("U-04", 4)):
            write(self.place(unit), {"src/shared.py": f"a = {n}\n", "src/side.py": f"a = {n}\n", "tests/rules.txt": f"数要对\n单子不动\n库存 {n}\n"})
            git(self.place(unit), "commit", "-qam", "T-0%d 顺手改了共用的" % n)
        for unit, new in (("U-03", near.replace("a = 1", "a = 3")), ("U-05", near.replace("c = 1", "c = 5"))):
            write(self.place(unit), {"src/near.py": new})
            git(self.place(unit), "commit", "-qam", f"T-0{unit[-1]} 挨着改")
        self.ordexa("merge", "U-03")
        self.at("U-04", "line", ok=1, says="3 个文件要手工解")
        write(self.place("U-04"), {"src/shared.py": "a = 7\nsneaked = 1\n", "src/side.py": "a = 4\n", "tests/rules.txt": "数要对\n库存 4\n"})
        git(self.place("U-04"), "add", "-A", "src", "tests")
        self.at("U-04", "line")
        hand = git(self.place("U-04"), "log", "--merges", "-1", "--format=%H").strip()
        self.ordexa("merge", "U-04")
        self.at("U-05", "line", says="合进来了")
        auto = git(self.place("U-05"), "log", "--merges", "--first-parent", "-1", "--format=%H").strip()
        self.ordexa("merge", "U-05")
        self.ordexa("review", "S-1")
        request = self.request("reviews/S-1/1-engineering")
        show = f"`git show --cc {hand[:12]} -- . ':(exclude)construction'` U-04 合进主线时解冲突，手工改的"
        dropped = f"`git diff {hand[:12]}^2 {hand[:12]} -- src/side.py` U-04 解冲突时丢了主线的几行，上一条里看不到"
        for text in (show, dropped, "tests/rules.txt: 单子不动\n", "tests/rules.txt: 库存 3\n"):
            self.assertIn(text, request)
        self.assertNotIn(auto[:12], request)
        self.assertIn("+sneaked = 1", git(self.root, "show", "--cc", "--format=", hand, "--", ".", ":(exclude)construction").replace("++", "+"))

        project = Project(self.root)
        state, head = State(project), project.head()
        four, five = ("\n".join(review.unit_lines(project, state, [u], head)) for u in ("U-04", "U-05"))
        for text in ("要看的是这些：", "  - " + show, "  - " + dropped, "`src/shared.py`", "tests/rules.txt: 单子不动"):
            self.assertIn(text, four)
        for text in ("解冲突", "单子不动", auto[:12]):
            self.assertNotIn(text, five)
        state.looked["U-04"] = state.reviews["U-02"]["asked"]
        late = "\n".join(review.later_lines(project, state, head, "又改过的", ["U-04"]))
        for text in (show, "测试里没了的旧行：`tests/rules.txt: 单子不动`"):
            self.assertIn(text, late)

        real = Project.git
        with mock.patch.object(Project, "git", lambda self, *args, **more: real(self, "no-such-command" if args[0] == "merge-tree" else args[0], *args[1:], **more)):
            old = settled.Hand(project, "U-04", hand, ["tests/rules.txt"])  # 旧的 git：看得见的加上日志里记的
        self.assertEqual(old.files, ["src/shared.py", "tests/rules.txt"])
        self.assertIn(("tests/rules.txt", "单子不动"), old.lost)

    def test_broken_together(self):
        """两块各自都好，合在一起别的块的测试坏了：主线一步没动，日志只多一条没过的；修好再合。"""
        write(self.root, {"src/shared.py": "a = 1\n"})
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "共用的")
        self.ordexa("line", "U-03", "U-04")
        for unit in ("U-03", "U-04"):
            write(self.place(unit), {"tests/%s.check" % NAMES[unit][2]: ""})
        self.walk("U-03")
        write(self.place("U-03"), {"src/three.py": "import shared\nv = shared.a\n"})
        git(self.place("U-03"), "commit", "-qam", "三用共用的")
        self.walk("U-04")
        write(self.place("U-04"), {"src/shared.py": "a = 2\n"})
        git(self.place("U-04"), "commit", "-qam", "四改了共用的")
        self.ordexa("merge", "U-03")
        before, log = self.still(), self.rows()
        self.ordexa("merge", "U-04", ok=1, says=["B-013 断言失败", "合不进来", "主线一步没动", "U-04-merge"])
        self.assertEqual(self.still(), before)
        self.assertEqual([(r["event"], r["ok"]) for r in self.rows()[len(log):]], [("merge", False)])
        self.assertEqual(len(list((self.root / "construction/runs").glob("*-U-04-merge/record.json"))), 1)
        self.at("U-04", "line")
        self.at("U-04", "reopen", "T-04", "带坏了 B-013", "--tidy")
        write(self.place("U-04"), {"src/shared.py": "a = 1\n"})
        self.at("U-04", "refactor", "T-04")
        self.at("U-04", "done", "T-04")
        self.ordexa("merge", "U-04", says="合进主线了")
        self.one_log()

    def test_killed_in_the_middle(self):
        """merge 正在合好的代码上跑测试，真的 kill -9：主线一步没动，再运行一次合得完。"""
        flag = self.box / "停住了"
        self.ordexa("line", "U-03", "U-04")
        self.walk("U-04")
        task, b, name = NAMES["U-03"]
        write(self.place("U-03"), {"src/three.py": "v = 0\n", "tests/three.check": f"{b} 是 1 | (os.path.exists({str(flag)!r}) and not os.path.exists({str(flag) + '2'!r}) and [open({str(flag) + '2'!r}, 'w').write(str(os.getpid())), time.sleep(60)]) or __import__('three').v == 1\n"})
        self.at("U-03", "red", task)
        write(self.place("U-03"), {"src/three.py": "v = 1\n"})
        for args in (("green", task), ("refactor", task, "--none", "短"), ("done", task)):
            self.at("U-03", *args)
        flag.write_text("")
        before, log = self.still(), (self.root / "construction/log.jsonl").read_bytes()
        process = subprocess.Popen([sys.executable, "package/tool/ordexa.py", "merge", "U-03"], cwd=str(self.root), env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        second, end = self.box / "停住了2", time.monotonic() + 60
        while not (second.exists() and second.read_text()):
            self.assertTrue(process.poll() is None and time.monotonic() < end, "没有停在跑测试的时候")
            time.sleep(0.05)
        self.ordexa("merge", "U-04", ok=2, says="正在合一路")
        self.ordexa("close", "U-02", ok=2, says="正在合一路")
        self.ordexa("next")
        process.kill()  # SIGKILL
        process.wait()
        os.kill(int(second.read_text()), signal.SIGKILL)
        self.assertEqual(self.still(), before)
        self.assertEqual((self.root / "construction/log.jsonl").read_bytes(), log)
        self.assertEqual(git(self.root, "status", "--porcelain"), "")
        self.ordexa("merge", "U-03", says="合进主线了")
        self.ordexa("merge", "U-04", says="合进主线了")
        self.one_log()
        self.assertEqual(self.still()[1:], ("", 3))
        self.assertEqual(list((self.box / "tmp").glob("ordexa-*/merge-*")), [], "干净克隆收走了")

    def test_facts_first(self):
        """不听口头说完成：每一种对不上的都拦，说清怎么办；照做了就合得进来。"""
        self.ordexa("line", "U-03", "U-04")
        there = self.place("U-03")
        before = self.still()

        def refused(*says):
            self.ordexa("merge", "U-03", ok=1, says=["合不进来", *says])
            self.assertEqual(self.still(), before)
        refused("还有卡没关：T-03", "next")
        self.walk("U-03")
        good = git(there, "rev-parse", "HEAD").strip()
        write(there, {"src/three.py": "v = 1\nx = 2\n"})
        refused("没提交的改动", "src/three.py")
        git(there, "checkout", "--", "src")
        write(there, {"src/four.py": "v = 9\n"})
        git(there, "add", "-A")
        git(there, "commit", "-qm", "动了别人的")
        refused("动了 U-04 正占着的文件", "src/four.py", "还原")
        git(there, "reset", "-q", "--hard", good)
        write(there, {"package/spec.md": "改了规格\n"})
        git(there, "commit", "-qam", "动了包")
        refused("动了 package/", "package/spec.md", "change")
        self.at("U-03", "next", says="包被改了")
        git(there, "reset", "-q", "--hard", good)
        write(there, {"tests/three.check": "B-013 是 1 | True\n"})
        git(there, "commit", "-qam", "关了以后改松测试")
        refused("T-03 关了以后", "tests/three.check", "reopen")
        git(there, "reset", "-q", "--hard", git(self.root, "merge-base", "HEAD", "line/U-03").strip())
        git(there, "merge", "-q", "--squash", good)
        git(there, "commit", "-qm", "压成一个")
        refused("不在这一路的历史里", "git reflog")
        git(there, "reset", "-q", "--hard", good)
        self.ordexa("merge", "U-03", says="合进主线了")

    def test_right_place(self):
        """主线的命令在一路里不能用，开着的那块主线不碰；一路里只认自己的卡。"""
        self.ordexa("line", "U-06", ok=1, says=["开不了路", "U-06", "U-03"])
        self.ordexa("line", "U-03", "U-06", ok=1, says="开不了路")
        self.assertFalse(self.place("U-03").exists(), "一块不行就一块都不开")
        self.ordexa("line", "U-03")
        for args in (("close", "U-03"), ("review", "S-1"), ("merge", "U-03"), ("verify",), ("change", "begin", "x")):
            self.at("U-03", *args, ok=2, says=["是主线的命令", f"到 {self.root.resolve()} 去运行"])
        self.at("U-03", "line", "U-04", ok=2, says="开路要在主线上")
        self.at("U-03", "red", "T-04", ok=1, says=["这里是 U-03 这一路", "只做这一块的卡：T-03"])
        self.at("U-03", "next", says=["U-03 › T-03", "red T-03"])
        self.ordexa("red", "T-03", ok=2, says=["T-03 在 U-03 那一路里做", str(self.place("U-03"))])
        self.ordexa("merge", "U-04", ok=1, says=["没有开着的路", "line U-04"])
        self.ordexa("line", "U-03", says="开好了")  # 再运行一次没有坏处
        self.assertEqual(self.still()[2], 2)


class Catching(Several):
    def test_package_changed_while_open(self):
        """主线改了包：那一路要先合进来，意思变了的行为在那里从头来；测试没再红过的改动，合一次主线也洗不白。"""
        self.both("U-03", "U-04")

        def edit(package):
            path = package / "acceptance.json"
            path.write_text(path.read_text(encoding="utf-8").replace('"id": "B-013",\n  "title": "行为 B-013"', '"id": "B-013",\n  "title": "改过意思的 B-013"'), encoding="utf-8")
        self.change("意思改了", edit)
        self.assertIn("改过意思的", (self.root / "package/acceptance.json").read_text(encoding="utf-8"))
        self.ordexa("merge", "U-03", ok=1, says=["主线改过包", "line"])
        self.at("U-03", "line", says="合进来了")
        self.at("U-03", "next", says=["T-03", "先写测试", "改过意思的"])
        self.ordexa("merge", "U-03", ok=1, says="还有卡没关：T-03")
        self.walk("U-03", want=2)
        write(self.place("U-04"), {"tests/four.check": "B-014 是 1 | True\n"})
        git(self.place("U-04"), "commit", "-qam", "偷偷改松")
        self.at("U-04", "line")
        self.ordexa("merge", "U-04", ok=1, says=["T-04 关了以后", "tests/four.check"])
        git(self.place("U-04"), "checkout", "-q", "HEAD^{/偷偷}~1", "--", "tests/four.check")
        git(self.place("U-04"), "commit", "-qm", "还原")
        self.ordexa("merge", "U-03")
        self.ordexa("merge", "U-04")
        state = State(Project(self.root))
        self.assertTrue(all(state.tasks[t].closed for t in ("T-03", "T-04")))
        self.one_log()

    def test_reopened_after_merge(self):
        """合完以后重开卡，还用原来那一份；重复合进来不会记两遍；后面的块等的代码合进来了，就能开。"""
        self.both("U-03")
        self.ordexa("merge", "U-03")
        first = [r["id"] for r in self.rows() if r.get("line") == "U-03"]
        self.ordexa("line", "U-03", ok=1, says="没有重开的卡")
        self.ordexa("line", "U-06", says="U-06 开好了")
        self.ordexa("reopen", "T-03", "F1 少了一种情形")
        self.ordexa("line", "U-03", says="开好了")
        self.assertEqual(git(self.place("U-03"), "log", "-1", "--format=%s", "HEAD").strip()[:2], "开路")
        self.walk("U-03", want=5)
        self.ordexa("merge", "U-03", says="合进主线了")
        rows = [r["id"] for r in self.one_log() if r.get("line") == "U-03"]
        self.assertEqual(rows[:len(first)], first)
        self.assertEqual(len(rows), 2 * len(first))

    def test_new_card_after_catching_up(self):
        """跟上主线以后，主线的代码不是这张卡写的：早就成立的行为用 proof 照样过，代码先写了照样拦。"""
        self.both("U-03", "U-04")
        self.ordexa("merge", "U-03")

        def edit(package):
            path = package / "acceptance.json"
            path.write_text(path.read_text(encoding="utf-8").replace("行为 B-014", "换了说法的 B-014"), encoding="utf-8")
        self.change("意思改了", edit)
        self.at("U-04", "line")
        there = self.place("U-04")
        for name in ("break", "break2"):
            more = "w = 1\n" if name == "break" else ""
            write(self.box, {f"{name}.patch": f"--- a/src/four.py\n+++ b/src/four.py\n@@ -1{',2' if more else ''} +1{',2' if more else ''} @@\n-v = 1\n+v = 0\n" + (" " + more if more else "")})
        write(there, {"src/four.py": "v = 1\nw = 1\n", "tests/four.check": "B-014 是 1 | __import__('four').v == 1 and __import__('four').w == 1\n"})
        self.at("U-04", "proof", "B-014", "--break", str(self.box / "break.patch"), ok=1, says=["代码先写了", "这张卡动过的业务代码：src/four.py"])
        write(there, {"src/four.py": "v = 1\n", "tests/four.check": "B-014 是 1 | __import__('four').v == 1 and True\n"})
        self.at("U-04", "proof", "B-014", "--break", str(self.box / "break2.patch"), says="代码弄坏时测试会失败")
        self.assertEqual(len(list((there / "construction/runs").glob("*-T-04-proof-before"))), 1, "第二次只多了主线的代码，不用换回去")
        self.at("U-04", "refactor", "T-04", "--none", "没有")
        self.at("U-04", "done", "T-04")
        self.ordexa("merge", "U-04")
        self.one_log()


    def test_weakened_and_already_true(self):
        """改松别的块的旧测试又没写理由，合的时候拦。合完接着在主线做：以前别的路做成的，算早就成立。"""
        self.both("U-03", "U-04")
        there = self.place("U-03")
        two = (there / "tests/two.check").read_text(encoding="utf-8")
        write(there, {"tests/two.check": two.replace("app.take(2) == 3", "app.take(2) is not None")})
        git(there, "commit", "-qam", "改松了别人的")
        before = self.still()
        self.ordexa("merge", "U-03", ok=1, says=["合不进来", "别的块的旧测试", "tests/two.check", "--tests-changed"])
        self.assertEqual(self.still(), before)
        write(there, {"tests/two.check": two})
        git(there, "commit", "-qam", "还原")
        self.ordexa("merge", "U-03")
        self.ordexa("merge", "U-04")
        write(self.root, {"tests/six.check": "B-016 是 1 | __import__('three').v == 1\n"})
        write(self.box, {"b.patch": "--- a/src/three.py\n+++ b/src/three.py\n@@ -1 +1 @@\n-v = 1\n+v = 0\n"})
        self.ordexa("proof", "B-016", "--break", str(self.box / "b.patch"), says="代码弄坏时测试会失败")


    def shared(self):
        """两路都新建了 tests/共用.check，U-03 先合进去；U-04 那边把主线合进来，正停在冲突里。返回主线那一行。"""
        self.ordexa("line", "U-03", "U-04")
        for unit in ("U-03", "U-04"):
            task, b, name = NAMES[unit]
            there = self.place(unit)
            write(there, {f"src/{name}.py": "v = 0\n", "tests/共用.check": f"{b} 共用的 | __import__('{name}').v == 1\n"})
            self.at(unit, "red", task)
            write(there, {f"src/{name}.py": "v = 1\n"})
            for args in (("green", task), ("refactor", task, "--none", "短"), ("done", task)):
                self.at(unit, *args)
        self.ordexa("merge", "U-03")
        self.at("U-04", "line", ok=1, says=["要手工解", "tests/共用.check"])
        return "B-013 共用的 | __import__('three').v == 1", "B-014 共用的 | __import__('four').v == 1"

    def test_weakened_while_solving(self):
        """解冲突时把别人那条改松：line 当场拦，说出是哪一行；照它说的放回去，就转得出来、合得进去。"""
        three, four = self.shared()
        there = self.place("U-04")
        head = git(there, "rev-parse", "HEAD")
        for text in (f"B-013 共用的 | True\n{four}\n", f"{four}\n"):
            write(there, {"tests/共用.check": text})
            git(there, "add", "-A")
            self.at("U-04", "line", ok=1, says=["解冲突的时候", "tests/共用.check", three, "放回去", "--tests-changed"])
            self.assertEqual(git(there, "rev-parse", "HEAD"), head, "合并还没提交")
        write(there, {"tests/共用.check": f"{three}\n{four}\n"})
        git(there, "add", "-A")
        self.at("U-04", "line", says="合进来了")
        self.ordexa("merge", "U-04", says="合进主线了")

    def test_weakened_and_committed(self):
        """改松了以后自己 git commit 了合并：line 一样拦，放回去再提交就好。"""
        three, four = self.shared()
        there = self.place("U-04")
        write(there, {"tests/共用.check": f"B-013 共用的 | True\n{four}\n"})
        git(there, "add", "-A")
        git(there, "commit", "-qm", "自己合")
        self.at("U-04", "line", ok=1, says=["少了别的块的测试 1 行", three, "git commit"])
        write(there, {"tests/共用.check": f"{three}\n{four}\n"})
        git(there, "commit", "-qam", "放回去")
        self.at("U-04", "line", says="合进来了")
        self.ordexa("merge", "U-04", says="合进主线了")

    def test_nothing_left_after_merge(self):
        """合完的那一路：说清已经合进去了，没有事做；主线重开卡、再开这一路，又能接着做。"""
        self.both("U-03", "U-04")
        self.ordexa("merge", "U-03")
        root = str(self.root.resolve())
        self.assertNotIn("merge U-03", self.at("U-03", "next", says=["已经合进主线了", "没有事做", "由主线重开", root]))
        self.at("U-03", "line", says=["已经合进主线了", "没有事做"])
        self.at("U-03", "reopen", "T-03", "想改", ok=2, says=["已经合进主线了", root])
        self.at("U-03", "review", "S-1", ok=2, says=f"到 {root} 去运行")
        self.assertIn("merge U-04", self.at("U-04", "next"))
        self.ordexa("reopen", "T-03", "F1 少了一种情形")
        self.at("U-03", "next", says="已经合进主线了")
        self.ordexa("line", "U-03")
        self.at("U-03", "next", says=["T-03 重开了", "F1 少了一种情形"])

    def test_one_line_tells_all(self):
        """PROGRESS.md 最上面一行：关了几张卡、需求做到几条、开着几路、合进几块、在等谁。测试的进程数按开着几路平分。"""
        def top():
            return (self.root / "construction/PROGRESS.md").read_text(encoding="utf-8").splitlines()[2]
        self.ordexa("line", "U-03", "U-04")
        self.assertEqual(top(), "**卡关了 2/6 张，需求做到 0/1 条，开着 2 路，合进 2/6 块。在等：U-03、U-04 写完。**")
        for unit in ("U-03", "U-04"):
            self.walk(unit)
        for cores, want in ((16, 4), (8, 2), (2, 1)):
            with mock.patch.dict(os.environ), mock.patch("os.cpu_count", return_value=cores):
                os.environ.pop("ORDEXA_WORKERS", None)
                for place in (self.root, self.place("U-03")):
                    self.assertEqual(worker_count(Project(place)), want)
        self.ordexa("merge", "U-03")
        self.assertEqual(top(), "**卡关了 3/6 张，需求做到 0/1 条，开着 1 路，合进 3/6 块。在等：U-04 写完。**")
        self.assertEqual(git(self.root, "status", "--porcelain"), "")
        self.ordexa("merge", "U-04")
        self.walk_here("U-05")
        self.ordexa("close", "U-05")
        self.ordexa("review", "S-1")
        self.assertIn("在等：S-1 的评审（engineering", top())
        self.answer()
        self.ordexa("review", "S-1")
        self.ordexa("close", "S-1")
        self.walk_here("U-06")
        self.assertEqual(top(), "**卡关了 6/6 张，需求做到 1/1 条，开着 0 路，合进 5/6 块。在等：没有。**")

    def test_done_runs_its_own(self):
        """done 只跑这块业务的；close U-… 跑全部，带坏了谁在这里拦，重开卡，借那条红的当红灯。"""
        self.walk_here("U-03")
        self.ordexa("close", "U-03")
        write(self.root, {"src/four.py": "v = 0\n", "tests/four.check": "B-014 是 1 | __import__('four').v == 1\n"})
        self.ordexa("red", "T-04", "B-002", ok=1, says=["B-002 不归 T-04 管"])
        self.ordexa("red", "T-04")
        good = (self.root / "src/app.py").read_text(encoding="utf-8")
        write(self.root, {"src/four.py": "v = 1\n", "src/app.py": good.replace("stock - n", "stock - n + 1")})
        for args in (("green", "T-04"), ("refactor", "T-04")):
            self.ordexa(*args)
        self.ordexa("done", "T-04", says="这块业务的 1 条行为")
        self.assertEqual(self.log_rows("done")[-1]["behaviors"], {"B-014": "passed"})
        self.ordexa("close", "U-04", ok=1, says=["B-002 断言失败", "B-003 断言失败"])
        self.ordexa("reopen", "T-04", "带坏了 B-002")
        self.ordexa("next", says="借来当红灯")
        self.ordexa("red", "T-04", "B-013", ok=1, says=["B-013 现在是过的", "没先失败"])
        self.ordexa("red", "T-04", "B-015", ok=1, says="那张卡还没关，不能借")
        two = (self.root / "tests/two.check").read_text(encoding="utf-8")
        write(self.root, {"tests/two.check": two.replace("== 3", "== 9")})
        self.ordexa("red", "T-04", "B-002", ok=1, says=["测试变了", "一个字不改", "重开 T-02"])
        write(self.root, {"tests/two.check": two})
        self.ordexa("red", "T-04", "B-002", says="B-002 借来当 T-04 的红灯了")
        self.ordexa("refactor", "T-04", ok=1, says="还有行为没做完：B-002")
        write(self.root, {"tests/two.check": two.replace("== 3", "== 4")})
        self.ordexa("green", "T-04", ok=1, says=["测试变了", "tests/two.check"])
        write(self.root, {"tests/two.check": two, "src/app.py": good})
        self.ordexa("green", "T-04", says="B-002 通过了")
        self.ordexa("refactor", "T-04", "--none", "短")
        self.ordexa("done", "T-04", says="这块业务的 2 条行为")
        self.ordexa("close", "U-04", says="收口了")
        self.assertEqual(sorted(self.log_rows("close")[-1]["behaviors"]), ["B-001", "B-002", "B-003", "B-013", "B-014"])
        state = State(Project(self.root))
        self.assertEqual((state.tasks["T-04"].all(), state.tasks["T-02"].closed), (["B-014"], True))


class Joints(Several):
    """T-04 要 T-03 写进库的 w：B-017 是接头测试。"""
    joint, saved = "T-03", "joints"
    TEST = "B-014 是 1 | __import__('four').v == 1\nB-017 三交给四 | os.path.exists('src/three.py') and getattr(__import__('three'), 'w', 0) == 1\n"

    def four(self):
        there = self.place("U-04")
        write(there, {"src/four.py": "v = 0\n", "tests/four.check": self.TEST.replace("os.path.exists('src/three.py') and getattr(__import__('three'), 'w', 0)", "1")})
        self.at("U-04", "next", says=["B-017 是接头测试", "走 U-03 真的入口", "现在失败是对的"])
        self.at("U-04", "red", "T-04", ok=1, says=["U-03 还没合进来它就过了", "不许拿样例顶"])
        write(there, {"tests/four.check": self.TEST.replace("os.path.exists('src/three.py') and ", "")})
        self.at("U-04", "red", "T-04", ok=1, says=["B-017 是接头测试", "没走到断言", "404"])
        write(there, {"tests/four.check": self.TEST})
        self.at("U-04", "red", "T-04", says="B-017 等 U-03")
        self.assertEqual([r for r in self.rows("U-04") if r["event"] == "red"][-1]["waiting"], {"B-017": ["U-03"]})
        write(there, {"src/four.py": "v = 1\n"})
        self.at("U-04", "green", "T-04", "B-017", ok=1, says=["B-017 等 U-03", "现在过不了"])
        self.at("U-04", "green", "T-04", says="B-014 通过了")
        self.at("U-04", "green", "T-04", ok=1, says="refactor T-04")
        self.at("U-04", "next", says=["整理", "B-017 等 U-03"])
        self.at("U-04", "refactor", "T-04", "--none", "短")
        self.at("U-04", "done", "T-04", says="关了")

    def three(self, w):
        there = self.place("U-03")
        write(there, {"src/three.py": "v = 0\n", "tests/three.check": "B-013 是 1 | __import__('three').v == 1\n"})
        self.at("U-03", "red", "T-03")
        write(there, {"src/three.py": f"v = 1\nw = {w}\n"})
        for args in (("green", "T-03"), ("refactor", "T-03", "--none", "短"), ("done", "T-03")):
            self.at("U-03", *args)

    def test_taker_first(self):
        """要数据的先合：不催它，说清在等谁；出数据的后合，合好的代码上它必须过，接得上就一次合完。"""
        self.ordexa("line", "U-03", "U-04")
        self.four()
        self.ordexa("merge", "U-04", says=["合进主线了", "接头测试 B-017 等 U-03"])
        page = (self.root / "construction/PROGRESS.md").read_text(encoding="utf-8")
        self.assertIn("在等：U-03 写完；接头测试 B-017 等 U-03", page)
        self.assertIn("| 1/2 通过，B-017 等 U-03 | 已关 |", page)
        self.three(1)
        self.ordexa("merge", "U-03", says="合进主线了")
        state = State(Project(self.root))
        self.assertEqual(state.tasks["T-04"].behaviors["B-017"], "green")
        self.assertNotIn("B-017", self.log_rows("merge")[0]["behaviors"])
        self.assertEqual(self.log_rows("merge")[1]["behaviors"]["B-017"], "passed")

    def test_taker_first_does_not_meet(self):
        """要数据的先合，出数据的写错了：退回出数据的那一路，借别人的接头测试当红灯，改到通过。"""
        self.ordexa("line", "U-03", "U-04")
        self.four()
        self.ordexa("merge", "U-04")
        self.three(2)
        before = self.still()
        self.ordexa("merge", "U-03", ok=1, says=["接头没接上：B-017", "合不进来", "由后合的那一块接上", "line"])
        self.assertEqual(self.still(), before)
        self.at("U-03", "line", says="合进来了")
        self.at("U-03", "reopen", "T-03", "接头 B-017 没接上")
        self.at("U-03", "red", "T-03", "B-017", says="借来当 T-03 的红灯了")
        write(self.place("U-03"), {"src/three.py": "v = 1\nw = 1\n"})
        self.at("U-03", "green", "T-03", says="B-017 通过了")
        self.at("U-03", "refactor", "T-03", "--none", "短")
        self.at("U-03", "done", "T-03")
        self.ordexa("merge", "U-03", says="合进主线了")
        self.assertEqual(State(Project(self.root)).tasks["T-04"].behaviors["B-017"], "green")
        self.one_log()

    def test_giver_first(self):
        """出数据的先合，接得上：要数据的那一路不用做什么，合的时候跑到它过了。"""
        self.ordexa("line", "U-03", "U-04")
        self.three(1)
        self.four()
        self.ordexa("merge", "U-03")
        self.ordexa("merge", "U-04", says="合进主线了")
        self.assertEqual(self.log_rows("merge")[1]["behaviors"]["B-017"], "passed")

    def test_giver_first_does_not_meet(self):
        """出数据的先合，接不上：退回要数据的那一路，重开自己的卡；对方的文件没人占着，这时可以改，会列出来。"""
        self.ordexa("line", "U-03", "U-04")
        self.three(2)
        self.four()
        self.ordexa("merge", "U-03")
        self.ordexa("merge", "U-04", ok=1, says=["接头没接上：B-017", "合不进来"])
        self.at("U-04", "line", says=["接头测试 B-017 等的 U-03 到了", "red T-04 B-017"])
        self.at("U-04", "reopen", "T-04", "接头没接上")
        self.at("U-04", "next", says="B-017")
        self.at("U-04", "red", "T-04", "B-017", says="因为断言失败了")
        write(self.place("U-04"), {"src/three.py": "v = 1\nw = 1\n"})
        self.at("U-04", "green", "T-04", says="B-017 通过了")
        self.at("U-04", "refactor", "T-04", "--none", "短")
        self.at("U-04", "done", "T-04", says="2 条行为")
        self.ordexa("merge", "U-04", says=["合进主线了", "没有哪一路占着的文件：src/three.py"])
        self.one_log()


class Late(Several):
    """接头测试等的那块排在后一个 START：查漏不许这样排，真走到了收口也要拦。"""
    joint, saved = "T-06", "late"

    def test_start_with_open_joint(self):
        self.walk_here("U-03")
        write(self.root, {"src/four.py": "v = 0\n", "tests/four.check": Joints.TEST.replace("three", "six")})
        self.ordexa("red", "T-04", says="B-017 等 U-06")
        write(self.root, {"src/four.py": "v = 1\n"})
        for args in (("green", "T-04"), ("refactor", "T-04"), ("done", "T-04"), ("close", "U-04")):
            self.ordexa(*args)
        self.walk_here("U-05")
        self.ordexa("close", "U-03")
        self.ordexa("close", "U-05")
        self.passed("S-1")
        self.ordexa("close", "S-1", ok=1, says=["没接上", "S-1 还有接头测试在等：B-017 等 U-06"])


class Sample(Several):
    saved, clean = "sample", False

    def test_sample_comes_first(self):
        """样板块评审没清、演练没过，line 拦，next 也不叫开；两样都过了才开。"""
        def shut(why):
            self.ordexa("line", "U-03", ok=1, says=["开不了路", f"样板块 U-02 {why}"])
        self.ordexa("next", says="review U-02")
        shut("还没评审")
        self.ordexa("review", "U-02")
        self.ordexa("next", says=["第一次部署演练", "U-02 在等评审", "ordexa.py rehearse"])
        shut("在等评审")
        self.ordexa("rehearse")
        self.assertNotIn("red T-03", self.ordexa("next", says=["样板块 U-02 在等评审", "等它的评审没有必须改的了，才开"]))
        self.answer({"id": "F1", "level": "must", "where": "src/app.py:2", "what": "名字看不懂", "repro": "看代码", "expected": "改个名字"}, only="engineering")
        self.answer()
        self.ordexa("next", says=["交回来了", "review U-02"])
        self.ordexa("review", "U-02", ok=1)
        shut("的评审还有要改的")
        self.tidy("T-02", "F1 名字看不懂", {"src/app.py": self.T2[1]["src/app.py"].replace("take(n): return stock - n", "take(count): return stock - count")})
        shut("改过了，要再评一轮")
        self.passed("U-02")
        self.ordexa("next", says=["现在能开 U-03、U-04、U-05", "发给一个新会话", "开不了新会话", "red T-03", "line U-03 U-04 U-05"])
        self.ordexa("line", "U-03", says="开好了")

    def test_rehearsed_too(self):
        """评审过了，演练还没做，一样不开路。"""
        self.assertIn("ordexa.py rehearse", self.passed("U-02"))
        self.ordexa("line", "U-03", ok=1, says=["开不了路", "样板块 U-02 还没做第一次部署演练"])
        self.assertIn("line U-03 U-04 U-05", self.ordexa("rehearse"))


class NoLines(Several):
    saved, clean = "no-lines", False

    def files(self):
        files = lines_package()
        del files["plan.json"]["lines"]
        return files

    def test_no_waiting(self):
        """不开路的计划：样板块一样先送评审、先演练，可不等评审。"""
        self.ordexa("next", says="review U-02")
        self.ordexa("review", "U-02")
        self.ordexa("next", says="ordexa.py rehearse")
        self.ordexa("rehearse")
        self.ordexa("next", says=["red T-03", "U-02 在等评审"])


class SlowLayer(Several):
    saved = "lines-slow"

    def files(self):
        """B-013 是量快慢的，放在平时不跑的那种层。"""
        files = lines_package()
        files["commands.json"]["test"]["unit"]["files"] = [f"tests/{n}.check" for n in ("one", "two", "four", "five", "six")]
        files["commands.json"]["test"]["slow"] = {**files["commands.json"]["test"]["unit"], "files": ["tests/three.check"], "when": "stage"}
        next(b for b in files["acceptance.json"] if b["id"] == "B-013")["layer"] = "slow"
        return files

    def test_merge_leaves_it_for_the_stage(self):
        """合并的时候不跑量快慢的层；阶段收口最后单独跑。"""
        def ran(what):
            folder = sorted((self.root / "construction/runs").glob(f"*{what}*"))[-1]
            return [r["name"] for r in json.loads((folder / "record.json").read_text(encoding="utf-8"))["commands"] if r["name"] in ("unit", "slow")]
        self.ordexa("line", "U-03")
        self.walk("U-03")
        self.ordexa("merge", "U-03", says=["U-03 合进主线了", "量快慢的 1 条没跑，等 S-1 收口时单独跑"])
        self.assertEqual(ran("U-03-merge"), ["unit"])
        for unit in ("U-04", "U-05"):
            self.walk_here(unit)
            self.ordexa("close", unit)
        self.passed("S-1")
        self.ordexa("close", "S-1")
        self.assertEqual(ran("S-1-close"), ["unit", "slow"])


class Watched(Several):
    """U-03 有动钱的卡：合进来就单独评，评过了那份代码就收走。"""
    saved = "watched"

    def files(self):
        files = lines_package()
        files["tasks/T-03.md"] = card("T-03", "B-013", "T-02", files="src/three.py, tests/three.check", risk="money")
        return files

    def test_swept_after_review(self):
        self.both("U-03", "U-04")
        self.ordexa("next", says="merge U-03")
        self.ordexa("merge", "U-03")
        self.ordexa("next", says=["merge U-04"])
        self.ordexa("merge", "U-04")
        self.ordexa("next", says=["review U-03"])
        self.assertTrue(self.place("U-03").is_dir())
        self.passed("U-03")
        self.assertFalse(self.place("U-03").exists(), "评过了就收走")
        self.assertTrue(self.place("U-04").is_dir(), "没单独评的，等 START 收口")
        self.ordexa("reopen", "T-03", "又有毛病")
        self.ordexa("line", "U-03", says="开好了")
        self.walk("U-03", want=5)
        self.ordexa("merge", "U-03", says="合进主线了")
        self.one_log()


class Next(Several):
    def test_main_only_directs(self):
        """主线的 next 从开到合一路说得清：能开谁、在等谁、各做到哪、合哪块、先不开谁；主线不写业务代码。"""
        self.ordexa("next", says=["现在能开 U-03、U-04、U-05", "先不开 U-06：等 U-03 的代码合进来"])
        self.ordexa("line", "U-03", "U-04")
        self.ordexa("next", says=["现在能开 U-05", "U-03 关了 0/1 张卡，正在 T-03「卡 T-03」，还没动手", "line U-05"])
        for args in (("red", "T-05"), ("green", "T-05"), ("done", "T-05")):
            self.ordexa(*args, ok=2, says=["还开着 U-03、U-04", "主线不写业务代码", "U-05"])
        self.ordexa("line", "U-05")
        write(self.place("U-05"), {"src/five.py": "v = 0\n", "tests/five.check": "B-015 是 1 | __import__('five').v == 1\n"})
        self.at("U-05", "red", "T-05")
        self.ordexa("next", says=["开着 3 路，在等 U-03、U-04、U-05", "正在 T-05「卡 T-05」写代码", "ordexa.py next"])
        self.walk("U-04")
        self.ordexa("next", says=["U-04 写完了", "merge U-04", "正在 T-05「卡 T-05」写代码"])
        self.walk("U-03")
        write(self.place("U-03"), {"tests/six.check": "B-016 是 1 | False\n"})
        self.ordexa("next", says="merge U-04")
        git(self.place("U-03"), "add", "-A")
        git(self.place("U-03"), "commit", "-qm", "多了一个会失败的")
        self.ordexa("merge", "U-04")
        self.ordexa("next", says="merge U-03")
        self.ordexa("merge", "U-03", ok=1, says="别的测试红了")
        self.ordexa("next", says=["U-03 合的时候退回来了", "把退回的原因告诉 U-03", "merge U-03"])
        git(self.place("U-03"), "rm", "-q", "tests/six.check")
        git(self.place("U-03"), "commit", "-qm", "去掉")
        self.ordexa("merge", "U-03")
        self.ordexa("next", says=["现在能开 U-06", "line U-06"])

    def test_reopened_goes_first(self):
        """重开的块先开；S-0 的卡占着全部文件，重开它就不再开新的，说清在等谁；都合完了在主线上做它。"""
        self.both("U-03", "U-04")
        self.ordexa("merge", "U-03")
        self.ordexa("reopen", "T-03", "少了一种情形")
        self.ordexa("next", says="merge U-04")
        self.ordexa("reopen", "T-01", "骨架错了")
        waits = "U-01 的卡占着全部文件，要等 U-04 合完"
        self.ordexa("next", says=["merge U-04", waits, "先不开 U-05：重开的 U-01 等着先开"])
        self.ordexa("line", "U-01", ok=1, says=waits)
        self.ordexa("line", "U-05", ok=1, says=["重开的 U-01 等着先开"])
        self.ordexa("merge", "U-04")
        self.ordexa("next", says=["T-01 重开了", "red T-01"])
        self.tidy_done("T-01")
        self.ordexa("next", says="close U-01")
        self.ordexa("close", "U-01")
        self.ordexa("next", says=["现在能开 U-03、U-05", "重开了，先开它", "line U-03 U-05"])

    def tidy_done(self, task):
        write(self.root, {"tests/one.check": "B-001 库存是 5 | app.stock == 5 and app.name == 'x'\n", "src/app.py": (self.root / "src/app.py").read_text() + "name = ''\n"})
        self.ordexa("red", task, "B-001")
        write(self.root, {"src/app.py": (self.root / "src/app.py").read_text().replace("name = ''", "name = 'x'")})
        for args in (("green", task), ("refactor", task, "--none", "短"), ("done", task)):
            self.ordexa(*args)

    def test_one_by_one(self):
        """开不了新会话的人：同一份计划，在主线上照 next 一张一张做，一路都走得通。"""
        def edit(package):
            plan = json.loads((package / "plan.json").read_text(encoding="utf-8"))
            plan["starts"][1]["units"][1]["tasks"].append("T-07")
            rows = json.loads((package / "acceptance.json").read_text(encoding="utf-8")) + [behavior("B-018")]
            write(package, {"plan.json": plan, "acceptance.json": rows, "tasks/T-07.md": card("T-07", "B-018", "T-03", files="src/seven.py, tests/seven.check")})
        self.change("多一张卡", edit)
        names = {**{t: (b, n) for t, b, n in NAMES.values()}, "T-07": ("B-018", "seven")}
        done = []
        for _ in range(40):
            said = self.ordexa("next")
            if done == ["T-03"]:
                self.assertIn("red T-07", said.splitlines()[-1], "这一块做到一半，接着做它，不再叫开路")
            if "开不了新会话" in said:
                task = said.split("red ")[1][:4]
            elif "red T-" in said:
                task = said.rsplit("red ", 1)[1][:4]
            elif "review S-1" in said:
                self.passed("S-1")
                continue
            elif "verify" in said:
                break
            else:
                self.ordexa(*said.strip().rsplit("ordexa.py ", 1)[1].split())
                continue
            b, name = names[task]
            with mock.patch.dict(NAMES, {"这里": (task, b, name)}):
                self.walk_here("这里")
            done.append(task)
        self.assertEqual(done, ["T-03", "T-07", "T-04", "T-05", "T-06"])
        self.ordexa("verify", says="S-2 也收口了")


class Orders(Several):
    def test_every_order(self):
        """三路按六种先后合，重放出来都一样，也和一张一张做出来的一样。"""
        self.both("U-03", "U-04", "U-05")
        ready, seen = self.box / "都写好了", []
        shutil.copytree(str(self.root.resolve().parent), str(ready), symlinks=True)
        for order in itertools.permutations(("U-03", "U-04", "U-05")):
            shutil.rmtree(str(self.root.resolve().parent))
            shutil.copytree(str(ready), str(self.root.resolve().parent), symlinks=True)
            for unit in order:
                self.ordexa("merge", unit)
            rows = self.one_log()
            seen.append((self.shape(), self.ordexa("next"), progress(Project(self.root)), sorted((r["event"], r.get("task") or r.get("what") or "", r["ok"]) for r in rows)))
            self.assertIn("review S-1", seen[-1][1])
        self.passed("S-1")
        self.assertTrue(self.place("U-03").is_dir(), "START 收口之前先留着")
        self.ordexa("close", "S-1")
        self.assertFalse(self.place("U-03").parent.exists(), "收口了就收走")
        self.assertNotIn("line/", git(self.root, "branch"))
        for one in seen[1:]:
            for mine, first in zip(one, seen[0]):
                self.assertEqual(self.without_base(mine), self.without_base(first))
        shutil.rmtree(str(self.root.resolve().parent))
        shutil.copytree(str(Case._saved["lines"]), str(self.root.resolve()), symlinks=True)
        for unit in ("U-03", "U-04", "U-05"):  # 不开路，一张一张做
            self.walk_here(unit)
            self.ordexa("close", unit)
        self.assertEqual(self.without_base(self.shape()), self.without_base(seen[0][0]))
        self.assertEqual(self.ordexa("next"), seen[0][1])

    @staticmethod
    def without_base(shape):
        """卡从哪个提交开始，先后不同本来就不同。"""
        return {**shape, "cards": {t: row[:3] + row[4:] for t, row in shape["cards"].items()}} if isinstance(shape, dict) else shape


if __name__ == "__main__":
    unittest.main()
