"""设计第 8 节的表：每一行先被拦，照说的做了就放行。（查漏的几行在 test_checks.py，无障碍在 tests/tools。）"""
import difflib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

import context  # noqa: F401
import work
from support import Case, REPO, behavior, card, deploy_plan, git, package_files, three_starts, write

STUB = {"src/app.py": "stock = 5\ndef take(n): return None\n"}
MUST = {"id": "F1", "level": "must", "where": "src/app.py:2", "what": "会变负数", "repro": "take(9)", "expected": "拒绝"}


class Red(Case):
    def test_not_failing_by_assertion(self):
        self.load("s0")
        write(self.root, self.T2[0])
        self.ordexa("red", "T-02", ok=1, says=["没先失败", "出错（不是断言失败）", "空的实现"])
        write(self.root, STUB)
        self.ordexa("red", "T-02", says="B-002、B-003 都因为断言失败了")
        self.ordexa("red", "T-02", "B-002", says="B-002 因为断言失败了")

    def early(self):
        """前面的卡 T-01 就把 take 做好了：T-02 的 B-002 早就成立。"""
        self.build()
        self.card_done("T-01", self.T1[0], self.T2[1])
        self.ordexa("close", "U-01")
        self.ordexa("close", "S-0")

    def patch(self, change, name="break.patch"):
        """在现在的代码上改坏它的补丁。"""
        text = ""
        for f, new in change.items():
            old = (self.root / f).read_text(encoding="utf-8")
            text += "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), f"a/{f}", f"b/{f}"))
        write(self.box, {name: text})
        return str(self.box / name)

    def everything(self):
        """工作区每个文件的内容和权限、每个目录，不看记录。"""
        out = {}
        for path in sorted(self.root.rglob("*")):
            name = path.relative_to(self.root).as_posix()
            if not name.startswith((".git/", "construction", "report.xml")):
                out[name] = os.readlink(path) if path.is_symlink() else (path.read_bytes(), path.stat().st_mode) if path.is_file() else "目录"
        return out

    BROKEN = {"src/app.py": "stock = 5\ndef take(n): return stock\n"}

    def test_code_first_is_not_already_true(self):
        """先写代码后补测试：提交过、没提交、新建、删掉、可执行、链接、目录换成文件，拒绝以后都一字不差。"""
        self.load("s0")
        write(self.root, {"src/old/a.py": "x = 1\n", "src/box/b.py": "x = 1\n"})
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "以前就有的")
        write(self.root, {"tests/three.check": "B-003 走一遍 | app.take(5) == 0\n"})
        write(self.root, STUB)
        self.ordexa("red", "T-02", "B-003")
        write(self.root, {"src/app.py": "from new.rule import take\nstock = 5\n", "src/new/rule.py": "def take(n): return 5 - n\n", "tests/two.check": "B-002 拿走 2 剩 3 | app.take(2) == 3\n"})
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "先写了代码")
        write(self.root, {"src/中 文/run.sh": "#!/bin/sh\n"})
        (self.root / "src/中 文/run.sh").chmod(0o755)
        shutil.rmtree(self.root / "src/old")
        shutil.rmtree(self.root / "src/box")
        write(self.root, {"src/box": "目录换成了文件\n"})
        (self.root / "src/link").symlink_to("app.py")
        patch = self.patch({"src/new/rule.py": "def take(n): return 5\n"})
        before = self.everything()
        said = self.ordexa("proof", "B-002", "--break", patch, ok=1, says=["没先失败", "代码先写了", "red T-02 B-002", "同一次 red", "src/new/rule.py"])
        self.assertEqual(self.everything(), before)
        self.assertEqual(self.log_rows("proof"), [])
        write(self.root, {"src/new/rule.py": "def take(n): return 5\n"})
        self.ordexa("red", "T-02", "B-002")
        write(self.root, {"src/new/rule.py": "def take(n): return 5 - n\n"})
        self.ordexa("green", "T-02")

    def test_code_first_in_the_very_first_card(self):
        self.load("fresh")
        write(self.root, {**self.T1[0], **self.T1[1]})
        self.ordexa("proof", "B-001", "--break", self.patch({"src/app.py": "stock = 4\n"}), ok=1, says="代码先写了")

    def test_code_first_only_in_a_new_file(self):
        """动过的代码只有一个还没进 git 的新文件；换回去以后是找不到模块，也算没过。"""
        self.load("fresh")
        write(self.root, {"src/extra.py": "stock = 5\n", "tests/one.check": "B-001 库存是 5 | __import__('extra').stock == 5\n"})
        self.ordexa("proof", "B-001", "--break", self.patch({"src/extra.py": "stock = 4\n"}), ok=1, says=["代码先写了", "src/extra.py"])
        self.assertEqual((self.root / "src/extra.py").read_text(), "stock = 5\n")

    def test_red_only_because_the_test_was_wrong(self):
        """代码先写好，期望值故意写错骗一次 red，再改回来：那次不算数。撤掉代码真的失败一次，才放行。"""
        self.load("s0")
        right, wrong = ({"tests/two.check": f"B-002 拿走 2 剩 3 | app.take(2) == {n}\n"} for n in (3, 4))
        write(self.root, {**self.T2[1], **wrong})
        self.ordexa("red", "T-02", "B-002")
        write(self.root, right)
        self.ordexa("green", "T-02", "B-002", ok=1, says="测试变了")
        said = ["没先失败", "以前那次 red 不算数", "T-02-red", "撤掉让它成立的那段代码"]
        self.ordexa("proof", "B-002", "--break", self.patch(self.BROKEN), ok=1, says=said)
        write(self.root, {"src/app.py": self.T2[1]["src/app.py"] + "low = 0\n"})  # 后来又动过别的代码：要真的换回去跑
        before, patch = self.everything(), self.patch({"src/app.py": self.BROKEN["src/app.py"] + "low = 0\n"})
        self.ordexa("proof", "B-002", "--break", patch, ok=1, says=said)
        self.assertEqual(self.everything(), before)
        self.assertEqual(self.log_rows("proof"), [])
        write(self.root, STUB)
        self.ordexa("red", "T-02", "B-002")
        write(self.root, self.T2[1])
        self.ordexa("green", "T-02", "B-002")
        write(self.root, {"tests/two.check": right["tests/two.check"] + "B-002 拿走 1 剩 4 | app.take(1) == 4\n"})
        self.ordexa("proof", "B-002", "--break", self.patch(self.BROKEN), says="代码弄坏时测试会失败")  # 有一次是真的就行

    def test_wrong_test_on_something_already_true(self):
        """前面的卡就做成了，这张卡第一次把期望值写错，red 过了；改对以后 proof 放行，这张卡动过别的代码也一样。"""
        self.early()
        right, wrong = ({"tests/two.check": f"B-002 拿走 2 剩 3 | app.take(2) == {n}\n"} for n in (3, 4))
        write(self.root, wrong)
        self.ordexa("red", "T-02", "B-002")
        write(self.root, {**right, "src/app.py": self.T2[1]["src/app.py"] + "low = 0\n"})
        before = self.everything()
        self.ordexa("proof", "B-002", "--break", self.patch({"src/app.py": self.BROKEN["src/app.py"] + "low = 0\n"}), says="代码弄坏时测试会失败")
        self.assertEqual(self.everything(), before)

    def test_files_come_back_newer_than_the_broken_ones(self):
        """tsc -b、make 靠时间认改动：放回来的比弄坏的那份旧，它们就留着照弄坏的代码编译出来的东西。"""
        self.early()
        app, seen = self.root / "src/app.py", self.box / "时间"
        write(self.root, {"tests/two.check": f"B-002 拿走 2 剩 3 | open({str(seen)!r}, 'a').write(str(os.stat('src/app.py').st_mtime_ns) + ' ') and app.take(2) == 3\n"})
        os.utime(app, (1, 1))
        started = time.time_ns()
        self.ordexa("proof", "B-002", "--break", self.patch(self.BROKEN), says="代码弄坏时测试会失败")
        first, broken = map(int, seen.read_text().split())
        self.assertEqual(first, 10 ** 9)
        self.assertGreaterEqual(broken, started)
        self.assertGreaterEqual(app.stat().st_mtime_ns, broken)

    def test_one_more_case_after_an_honest_red(self):
        """先红后绿，再给同一条行为加一组数据，一上来就过：放行。关了又重开、代码早已改了很多，也放行。"""
        self.load("carded")
        self.ordexa("reopen", "T-02", "再加一组数据")
        more = self.T2[0]["tests/two.check"] + "B-002 拿走 1 剩 4 | app.take(1) == 4\n"
        write(self.root, {"tests/two.check": more})
        self.ordexa("red", "T-02", "B-002", ok=1, says="一上来就过了")
        self.ordexa("proof", "B-002", "--break", self.patch(self.BROKEN), says="代码弄坏时测试会失败")
        write(self.root, {"tests/two.check": more.replace("== 4", "== 5")})  # 后来有一次是测试写错了；头一次是真的，还算数
        self.ordexa("red", "T-02", "B-002")
        write(self.root, {"tests/two.check": more})
        self.ordexa("proof", "B-002", "--break", self.patch(self.BROKEN), says="代码弄坏时测试会失败")
        write(self.root, {"src/app.py": "from rule import take\nstock = 5\n", "src/rule.py": "def take(n): return 5 - n\n", "tests/two.check": more + "B-002 拿走 0 剩 5 | app.take(0) == 5\n"})
        self.ordexa("proof", "B-002", "--break", self.patch({"src/rule.py": "def take(n): return 5\n"}), says="代码弄坏时测试会失败")

    def test_red_commit_is_gone(self):
        """历史压成了一个提交，找不到那次 red 的代码：不拦，说一声。"""
        self.load("carded")
        self.ordexa("reopen", "T-02", "再加一组数据")
        git(self.root, "reset", "-q", "--soft", git(self.root, "rev-list", "--max-parents=0", "HEAD").strip())
        git(self.root, "commit", "-qm", "压成一个")
        write(self.root, {"tests/two.check": self.T2[0]["tests/two.check"] + "B-002 拿走 1 剩 4 | app.take(1) == 4\n"})
        self.ordexa("proof", "B-002", "--break", self.patch(self.BROKEN), says=["代码弄坏时测试会失败", "找不到", "历史合并过或改写过"])

    def test_new_meaning_needs_a_new_failure(self):
        """改包改了一条行为的意思，旧的那次失败不再算数：代码先写了，照样拦；代码没动过就已经成立，照样放行。"""
        self.load("carded")

        def mean(then):
            def edit(package):
                rows = json.loads((package / "acceptance.json").read_text(encoding="utf-8"))
                rows[1]["then"] = then
                write(package, {"acceptance.json": rows})
            return self.change("意思改了", edit)
        mean("剩 3，写清楚一点")
        code = self.T2[1]["src/app.py"]
        write(self.root, {"src/app.py": code + "low = 1\n", "tests/two.check": self.T2[0]["tests/two.check"].replace("== 3", "== 3 and app.low == 1")})
        self.ordexa("proof", "B-002", "--break", self.patch({"src/app.py": code.replace("- n", "* 0")}), ok=1, says=["没先失败", "代码先写了"])
        write(self.root, {"src/app.py": code, "tests/two.check": self.T2[0]["tests/two.check"].replace("== 3", "== 3 and True")})
        self.ordexa("proof", "B-002", "--break", self.patch({"src/app.py": code.replace("- n", "* 0")}), says="代码弄坏时测试会失败")

    def cut(self, when, change):
        """跑 proof，业务代码换掉以后（when 成立的那一次）停住，真的 kill -9。返回换掉以前工作区的样子。"""
        self.early()
        write(self.root, {"src/old.py": "x = 1\n", "tests/three.check": "B-003 走一遍 | app.take(5) == 0\n"})
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "以前就有的")
        code = (self.root / "src/app.py").read_text(encoding="utf-8")
        flag = self.box / "停住了"
        write(self.root, {"src/app.py": code + "low = 0\n", "src/新 的/run.sh": "#!/bin/sh\n", "src/extra.py": "x = 1\n",
                          "tests/two.check": f"B-002 拿走 2 剩 3 | [open({str(flag)!r}, 'w').write(str(os.getpid())), time.sleep(60)] if {when} else app.take(2) == 3\n"})
        (self.root / "src/新 的/run.sh").chmod(0o755)
        (self.root / "src/link").symlink_to("app.py")
        (self.root / "src/old.py").unlink()
        patch, before = self.patch(change), self.everything()
        process = subprocess.Popen([sys.executable, "package/tool/ordexa.py", "proof", "B-002", "--break", patch], cwd=str(self.root), env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.monotonic() + 60
        while not (flag.exists() and flag.read_text()):
            self.assertTrue(process.poll() is None and time.monotonic() < end, "没有停在换掉业务代码的时候")
            time.sleep(0.05)
        self.assertNotEqual(self.everything(), before)
        self.swapped_at = (self.root / "src/app.py").stat().st_mtime_ns
        self.ordexa("status", ok=2, says="另一条 proof 正在跑")
        process.kill()  # SIGKILL
        process.wait()
        os.kill(int(flag.read_text()), signal.SIGKILL)
        self.assertNotEqual(self.everything(), before)
        self.assertTrue(self.stored().is_dir())
        return before

    def stored(self):
        return self.root / git(self.root, "rev-parse", "--git-path", "ordexa-swap").strip()

    PUT_BACK = "上次跑到一半断了，业务代码已经放回原样"

    def test_killed_while_the_old_code_is_in_place(self):
        before = self.cut("not hasattr(app, 'low')", self.BROKEN)
        self.assertFalse((self.root / "src/新 的").exists())
        write(self.root, {"src/.ordexa-swap-7": "写了一半"})  # 再早一点断：旧的刚拿开，新的写了一半
        (self.root / "src/app.py").unlink()
        self.assertNotIn("又改过", self.ordexa("next", says=self.PUT_BACK))
        self.assertEqual(self.everything(), before)
        self.assertFalse(self.stored().exists())
        self.assertNotIn("断了", self.ordexa("next"))

    def test_killed_while_the_patch_is_applied(self):
        """在 git worktree 里：.git 是一个文件，存的地方要问 git。"""
        self.box.joinpath("主").mkdir()
        git(self.box / "主", "init", "-q")
        git(self.box / "主", "commit", "-qm", "空的", "--allow-empty")
        git(self.box / "主", "worktree", "add", "-q", "-b", "card", str(self.root))
        real, init = git, ("init", "-q")
        with mock.patch("support.git", lambda root, *args: "" if args == init else real(root, *args)):
            before = self.cut("app.take(2) == 5", {"src/app.py": "stock = 5\ndef take(n): return stock\nlow = 0\n"})
        self.assertTrue((self.root / ".git").is_file())
        self.ordexa("next", says=self.PUT_BACK)
        self.assertEqual(self.everything(), before)
        self.assertGreaterEqual((self.root / "src/app.py").stat().st_mtime_ns, self.swapped_at)
        self.assertFalse(self.stored().exists())

    def test_edited_after_the_kill(self):
        before = self.cut("app.take(2) == 5", {"src/app.py": "stock = 5\ndef take(n): return stock\nlow = 0\n", "src/extra.py": "x = 2\n"})
        write(self.root, {"src/app.py": "人改的\n"})
        said = self.ordexa("next", says=[self.PUT_BACK, "又改过", "src/app.py → "])
        after = self.everything()
        self.assertEqual(after.pop("src/app.py")[0].decode(), "人改的\n")
        kept = before.pop("src/app.py")[0]
        self.assertEqual(after, before)
        self.assertEqual(Path(re.search(r"src/app\.py → (.*)", said).group(1)).read_bytes(), kept)
        self.assertNotIn("断了", self.ordexa("next"))

    def test_true_since_an_earlier_card_while_other_code_changed(self):
        self.early()
        code = self.T2[1]["src/app.py"]
        write(self.root, {"src/app.py": code + "low = 0\n", "src/more.py": "x = 1\n", "tests/two.check": "B-002 拿走 2 剩 3 | app.take(2) == 3\n"})
        self.ordexa("proof", "B-002", "--break", self.patch({"src/app.py": self.BROKEN["src/app.py"] + "low = 0\n"}), says="代码弄坏时测试会失败")
        self.assertEqual((self.root / "src/app.py").read_text(), code + "low = 0\n")
        self.assertEqual(len(list((self.root / "construction/runs").glob("*-T-02-proof-before"))), 1)

    def test_failed_before_then_only_the_test_changed(self):
        self.load("s0")
        write(self.root, STUB)
        self.to_done("T-02", *self.T2)
        write(self.root, {"tests/two.check": self.T2[0]["tests/two.check"] + "B-002 拿走 1 剩 4 | app.take(1) == 4\n"})
        self.ordexa("proof", "B-002", "--break", self.patch(self.BROKEN))
        self.assertEqual(len(list((self.root / "construction/runs").glob("*-proof-before"))), 1, "拿现在的测试跑过那次 red 的代码")

    def test_a_reopened_card_starts_again(self):
        """重开以后，上次关上时的代码才是“开始时的样子”；重开之后先写的代码不算早就成立。"""
        self.build()
        git(self.root, "tag", "包")
        self.card_done("T-01", self.T1[0], self.T2[1])
        self.ordexa("close", "U-01")
        self.ordexa("close", "S-0")
        write(self.root, {"tests/two.check": "B-002 拿走 2 剩 3 | app.take(2) == 3\n"})
        self.ordexa("proof", "B-002", "--break", self.patch(self.BROKEN))
        write(self.root, {"tests/more.check": "B-003 走一遍 | app.take(5) == 0 and app.low == 1\n", "src/app.py": self.T2[1]["src/app.py"] + "low = 0\n"})
        self.ordexa("red", "T-02", "B-003")
        write(self.root, {"src/app.py": self.T2[1]["src/app.py"] + "low = 1\n"})
        self.ordexa("green", "T-02")
        self.ordexa("refactor", "T-02")
        self.ordexa("done", "T-02")
        import work
        from base import Project
        from state import State

        def start():
            project = Project(self.root)
            state = State(project)
            return work.start_commit(project, state, state.tasks["T-02"])
        dones = [e["commit"] for e in self.log_rows("done")]
        self.assertEqual(start(), dones[0])
        self.ordexa("reopen", "T-02", "有个毛病")
        self.assertEqual(start(), dones[1])

    def test_many_lines_of_code_at_red(self):
        for count in (60, 61):
            with self.subTest(count):
                box = Case("setUp")
                box.setUp()
                self.addCleanup(box.doCleanups)
                box.load("s0")
                write(box.root, {**self.T2[0], "src/app.py": STUB["src/app.py"], "src/many.py": "x = 1\n" * (count - 1), "tests/helper.py": "x = 1\n" * 99})
                self.assertEqual(f"业务代码加了 {count} 行" in box.ordexa("red", "T-02"), count > 60)

    def test_already_true_needs_proof(self):
        self.early()
        write(self.root, {"tests/two.check": "B-002 拿走 2 剩 3 | app.take(2) == 3\n"})
        self.ordexa("red", "T-02", "B-002", ok=1, says=["一上来就过了", "proof B-002"])
        write(self.box, {"bad.patch": "不是补丁"})
        self.patch(self.BROKEN)
        self.ordexa("proof", "B-002", "--break", str(self.box / "bad.patch"), ok=1, says="打不上")
        before = (self.root / "src/app.py").read_text()
        self.ordexa("proof", "B-002", "--break", str(self.box / "break.patch"), says="代码弄坏时测试会失败")
        self.assertEqual((self.root / "src/app.py").read_text(), before)
        self.assertIn("red T-02", self.ordexa("next"))

    def test_patch_may_not_touch_tests_and_must_break(self):
        self.early()
        write(self.root, {"tests/two.check": "B-002 拿走 2 剩 3 | app.take(2) == 3\n"})
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "x")
        for name, change in (("test", {"tests/two.check": "B-002 | 1 == 2\n"}), ("harmless", {"src/app.py": self.T2[1]["src/app.py"] + "# 没坏\n"})):
            write(self.root, change)
            write(self.box, {name: git(self.root, "diff")})
            git(self.root, "checkout", "-q", ".")
        self.ordexa("proof", "B-002", "--break", str(self.box / "test"), ok=1, says="只能改业务代码")
        self.ordexa("proof", "B-002", "--break", str(self.box / "harmless"), ok=1, says="测试抓不住")

    def test_no_test_has_the_number(self):
        self.load("s0")
        write(self.root, {**STUB, "tests/two.check": "B-0021 别的编号 | 1 == 2\nSUB-002 | 1 == 2\n"})
        self.ordexa("red", "T-02", "B-002", ok=1, says=["没有哪个测试文件写着 B-002"])

    def test_code_touched_and_early_passes_are_told_to_the_reviewer(self):
        self.load("s0", three_starts())
        write(self.root, STUB)
        write(self.root, {"tests/two.check": self.T2[0]["tests/two.check"] + "B-002 一直就对 | app.stock == 5\n"})
        said = self.ordexa("red", "T-02", says="B-002 的 2 个情形里有 1 个一上来就过了")
        self.assertNotIn("业务代码也", said, "几乎每张卡都有，屏幕上说了也没人看")
        cases = self.log_rows("red")[-1]["cases"]
        self.assertEqual((cases["B-002"]["failed"], cases["B-002"]["of"], cases["B-003"]["failed"], cases["B-003"]["of"]), (1, 2, 1, 1))
        write(self.root, self.T2[1])
        for step in ("green", "refactor", "done"):
            self.ordexa(step, "T-02")
        self.ordexa("close", "U-02")
        self.ordexa("review", "U-02")
        request = self.request("reviews/U-02/1-engineering")
        self.assertIn("业务代码也动了：`src/app.py`（加了", request)
        self.assertRegex(request, "B-002 有 1 个情形在红灯时一上来就过了.*一直就对")

    def test_staged_secret_file_is_not_committed(self):
        self.load("s0")
        write(self.root, {**STUB, **self.T2[0], ".env": "DB_PASSWORD=realpass1234\n"})
        git(self.root, "add", ".env")
        self.ordexa("red", "T-02")
        self.assertNotIn(".env", git(self.root, "ls-tree", "-r", "--name-only", "HEAD").split())
        self.assertTrue((self.root / ".env").is_file())

    def test_before_exam(self):
        self.build(exam=False)
        write(self.root, self.T1[0])
        self.ordexa("red", "T-01", ok=1, says="还没考过")


class Green(Case):
    def red_two(self):
        self.load("s0")
        write(self.root, {**STUB, **self.T2[0]})
        self.ordexa("red", "T-02")

    def test_edited_after_red(self):
        self.red_two()
        good = self.T2[0]["tests/two.check"]
        write(self.root, {**self.T2[1], "tests/two.check": good.replace("== 3", "== 3 or True")})
        self.ordexa("green", "T-02", ok=1, says=["测试变了", "在 red 之后又改过"])
        write(self.root, {"tests/two.check": good})
        self.ordexa("green", "T-02")

    def test_one_by_one(self):
        self.red_two()
        write(self.root, {"src/app.py": "stock = 5\ndef take(n): return 3\n"})
        self.ordexa("green", "T-02", ok=1, says="B-003 断言失败")
        self.ordexa("green", "T-02", "B-002", says="B-002 通过了")
        self.ordexa("refactor", "T-02", ok=1, says="还有行为没做完：B-003")
        write(self.root, self.T2[1])
        self.ordexa("green", "T-02")

    def test_kinds_of_not_passed(self):
        self.load("s0")
        write(self.root, {**STUB, "tests/two.check": "B-002 甲 | app.take(2) == 3 if not os.path.exists('../开关') else 1\n"})
        self.ordexa("red", "T-02", "B-002")
        write(self.root, self.T2[1])
        self.ordexa("green", "T-02", "B-003", ok=1, says="还没有先失败过")
        write(self.root, {"exit-3": ""})
        self.ordexa("green", "T-02", ok=1, says=["退出码是 3", "没有哪条测试失败"])
        os.unlink(self.root / "exit-3")
        write(self.root, {"no-report": ""})
        self.ordexa("green", "T-02", ok=1, says="没有写出报告")
        os.unlink(self.root / "no-report")
        self.ordexa("green", "T-02")

    def test_run_must_not_change_files(self):
        self.load("s0")
        write(self.root, {**STUB, "tests/two.check": "B-002 甲 | bool(open('掉下来的.txt', 'w').write('x')) and app.take(2) == 3\n"})
        self.ordexa("red", "T-02", "B-002", ok=1, says=["工作区里的文件变了", ".gitignore"])
        write(self.root, {".gitignore": "report.xml\n掉下来的.txt\n"})
        self.ordexa("red", "T-02", "B-002")

    def test_skipped_and_flaky(self):
        for word, says in (("skip", "被跳过"), ("flaky", "重试才过")):
            with self.subTest(word):
                box = Case("setUp")
                box.setUp()
                self.addCleanup(box.doCleanups)
                box.load("s0")
                write(box.root, {**STUB, "tests/two.check": f"B-002 甲 | {word}\n"})
                box.ordexa("red", "T-02", "B-002", ok=1, says=says)


class TestFiles(Case):
    """哪些文件算一条行为的测试，看它最近一次 red；认可的内容整个项目只有一份。"""

    def test_renamed_then_red_again(self):
        self.load("s0")
        write(self.root, {**STUB, **self.T2[0]})
        self.ordexa("red", "T-02")
        os.rename(self.root / "tests/two.check", self.root / "tests/take.check")
        self.ordexa("green", "T-02", ok=1, says="测试变了")
        self.ordexa("red", "T-02", "B-002", "B-003")
        write(self.root, self.T2[1])
        self.ordexa("green", "T-02")
        self.ordexa("refactor", "T-02")

    def test_shared_file(self):
        self.load("s0")
        shared = (self.root / "tests/one.check").read_text(encoding="utf-8") + self.T2[0]["tests/two.check"]
        write(self.root, {**STUB, "tests/one.check": shared})
        self.ordexa("red", "T-02")
        write(self.root, {**self.T2[1], "tests/one.check": shared.replace("app.stock == 5", "app.stock > 0")})
        self.ordexa("green", "T-02", ok=1, says=["测试变了", "tests/one.check"])
        write(self.root, {"tests/one.check": shared})
        self.ordexa("green", "T-02")
        self.ordexa("refactor", "T-02")
        self.ordexa("done", "T-02")
        self.explain_card("T-01")
        write(self.root, {"tests/one.check": shared.replace("app.stock == 5", "app.stock > 0")})
        self.ordexa("refactor", "T-01", ok=1, says="测试变了")
        write(self.root, {"tests/one.check": shared})
        self.ordexa("refactor", "T-01", "--none", "只改了说明")

    def test_old_test_moved_and_changed_with_a_reason(self):
        self.load("s0")
        os.unlink(self.root / "tests/one.check")
        write(self.root, STUB)
        self.card_done("T-02", {**self.T2[0], "tests/uno.check": "B-001 库存是五 | app.stock == 5\n"}, self.T2[1], "--tests-changed", "标题写错字")
        self.explain_card("T-01")
        self.ordexa("refactor", "T-01", "--none", "只改了说明")
        os.unlink(self.root / "tests/uno.check")
        self.ordexa("refactor", "T-01", ok=1, says="tests/uno.check 不见了")

    def test_one_of_two_files_removed_after_red(self):
        self.load("s0")
        write(self.root, {**STUB, **self.T2[0], "tests/more.check": "B-002 拿走 1 剩 4 | app.take(1) == 4\n"})
        self.ordexa("red", "T-02")
        os.unlink(self.root / "tests/more.check")
        write(self.root, self.T2[1])
        self.ordexa("green", "T-02", ok=1, says=["测试变了", "tests/more.check"])


class Package(Case):
    def test_change_voids_verify_and_rehearse(self):
        self.load("all")
        self.ordexa("verify")
        self.assertIn("ordexa.py audit", self.ordexa("rehearse"))
        plan = deploy_plan()
        plan["steps"]["restore"] = "exit 1"
        said = self.change("部署步骤写错了", lambda package: write(package, {"deploy.json": plan}))
        self.assertIn("ordexa.py verify", said)
        self.ordexa("audit", ok=1, says="verify 和 rehearse")
        self.ordexa("verify")
        self.assertIn("ordexa.py rehearse", self.ordexa("next"))
        self.ordexa("rehearse", ok=1, says="restore 没成")

    def test_first_commit_when_git_does_not_know_who(self):
        """新电脑上 git 没有名字和邮箱：第一条命令也要能跑通，而且只写在这个仓库里。"""
        self.load("s0")
        self.env = {k: v for k, v in self.env.items() if not re.match(r"GIT_(AUTHOR|COMMITTER)_|EMAIL$", k)}  # 跑测试的人自己设的，不清掉 git 就知道是谁了
        shutil.rmtree(self.root / ".git")
        config = self.box / "gitconfig"
        for known, text in ((True, "[user]\nname = t\nemail = t@t\n"), (False, "[user]\nuseConfigOnly = true\n")):
            with self.subTest(known), mock.patch.dict(self.env, {"GIT_CONFIG_GLOBAL": str(config), "GIT_CONFIG_NOSYSTEM": "1"}):
                config.write_text(text, encoding="utf-8")
                self.ordexa("red", "T-02", ok=1, says="git init")
                command = self.ordexa("next").split("做完运行：")[1].splitlines()[0]
                self.assertEqual("user.name" in command, not known)
                subprocess.run(command, shell=True, cwd=str(self.root), env=self.env, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.assertNotIn("刚拿到包", self.ordexa("next"))
                self.assertEqual(config.read_text(encoding="utf-8"), text)
                shutil.rmtree(self.root / ".git")

    def test_way_back_works_after_a_commit(self):
        self.load("s0")
        write(self.root, {"package/spec.md": "偷偷改了规格", "package/多的.md": "x"})
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "我改了")
        write(self.root, {"package/又多的.md": "x"})
        said = self.ordexa("next")
        command = said.split("不该改就运行 ")[1].splitlines()[0].rstrip("。")
        identity = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        subprocess.run(command, shell=True, cwd=str(self.root), env={**self.env, **identity}, check=True, stdout=subprocess.DEVNULL)
        self.assertIn("red T-02", self.ordexa("next"))
        self.assertEqual(git(self.root, "status", "--porcelain", "package"), "")

    def test_change_names_files_it_cannot_trace(self):
        self.load("s0")

        def edit(package):
            for name in ("deploy.json", "commands.json", "plan.json", "decisions.json", "spec.md", "requirements.json"):
                path = package / name
                path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        said = self.change("排版", edit).split("看不出影响哪张卡")[1]
        for name in ("deploy.json", "commands.json", "plan.json", "decisions.json", "spec.md"):
            self.assertIn(name, said)
        self.assertNotIn("requirements.json", said)

    def test_status_while_the_package_is_half_changed(self):
        self.load("s0")
        self.ordexa("change", "begin", "加一张卡")
        path = self.root / "package/plan.json"
        path.write_text(path.read_text(encoding="utf-8").replace('"T-02"', '"T-02", "T-03"'), encoding="utf-8")
        self.ordexa("status", says="正在改包")

    def test_changed_without_change(self):
        self.load("s0")
        write(self.root, {"package/spec.md": "偷偷改了规格"})
        write(self.root, {**STUB, **self.T2[0]})
        self.ordexa("red", "T-02", ok=1, says=["包被改了", "package/spec.md"])
        self.assertIn("change begin", self.ordexa("next"))
        git(self.root, "restore", "--staged", "--worktree", "package")
        self.ordexa("red", "T-02")

    def test_change_reopens_what_it_touches(self):
        self.load("s0")
        self.ordexa("change", "begin", "库存改成 6")
        self.ordexa("red", "T-02", ok=1, says="还没收尾")
        path = self.root / "package/acceptance.json"
        rows = json.loads(path.read_text(encoding="utf-8"))
        rows[0]["then"] = "6"
        rows[1]["requirements"] = ["R-404"]
        write(self.root, {"package/acceptance.json": rows})
        self.ordexa("change", "end", ok=1, says=["断链", "R-404"])
        rows[1]["requirements"] = ["R-001"]
        write(self.root, {"package/acceptance.json": rows})
        self.ordexa("change", "end", says=["受影响的卡：T-01", "重开的卡：T-01"])
        self.assertIn("red T-01", self.ordexa("next"))
        self.card_done("T-01", {"tests/one.check": "B-001 库存是 6 | app.stock == 6\n"}, {"src/app.py": "stock = 6\n"})
        self.assertIn("ordexa.py close U-01", self.ordexa("next"), "S-0 的块重开过，要再收口一次")
        self.assertIn("red T-02", self.ordexa("close", "U-01"), "S-0 不用再收")

    def test_reopen_needs_a_test_that_shows_the_problem(self):
        self.load("s0")
        self.ordexa("reopen", "T-01", "库存能是负数")
        self.assertIn("change begin", self.ordexa("next"))
        self.assertIn("red T-01 B-…", self.ordexa("next"))
        self.ordexa("refactor", "T-01", ok=1, says="还没有能重现问题的测试")
        write(self.root, {"tests/one.check": "B-001 库存是 5 | app.stock == 5\nB-001 有上限 | app.limit == 9\n", "src/app.py": "stock = 5\nlimit = 0\n"})
        self.ordexa("red", "T-01", "B-001")
        write(self.root, {"src/app.py": "stock = 5\nlimit = 9\n"})
        self.ordexa("green", "T-01")


class Review(Case):
    """评审结果怎么核对，要改时怎么走。轮次和顺序在 test_order.py。"""

    def test_results_that_do_not_count(self):
        self.load("asked")
        self.ordexa("review", "U-02", ok=1, says="还没交回结果")
        bad = [({"checked": []}, "至少要三条"), ({"commit": "0" * 40}, "要评的是"), ({"verdict": "pass", "findings": [MUST]}, "却写了 pass"),
               ({"findings": [{**MUST, "where": "src/app.py:99"}]}, "位置不存在"), ({"role": "product"}, "应该是 engineering"), ({"verdict": "ok"}, "只能写 pass 或 changes"),
               ({"verdict": "changes"}, "没有一条发现")]
        for change, says in bad:
            self.answer(**change)
            self.ordexa("review", "U-02", ok=1, says=["评审没过", says])
            (self.root / "construction/reviews/U-02/1-engineering/RESULT.json").unlink()
        self.answer(MUST)
        self.ordexa("review", "U-02", ok=1, says=["会变负数", "DISPUTE.md", "reopen T-…", "--tidy"])

    def test_fixed_with_a_new_test(self):
        self.load("asked")
        self.answer(MUST)
        self.ordexa("review", "U-02", ok=1)
        self.ordexa("reopen", "T-02", "F1 会变负数")
        write(self.root, {"tests/two.check": self.T2[0]["tests/two.check"] + "B-002 不会变负数 | app.take(9) == 0\n"})
        self.ordexa("red", "T-02", "B-002")
        write(self.root, {"src/app.py": "stock = 5\ndef take(n):\n    return max(stock - n, 0)\n"})
        for step in ("green", "refactor", "done"):
            said = self.ordexa(step, "T-02")
        self.assertIn("ordexa.py close U-02", said)
        self.assertIn("第 2 轮", self.ordexa("close", "U-02"))

    def test_tidy(self):
        self.load("asked")
        said = self.ordexa("reopen", "T-02", "F1 规则写了两遍", "--tidy")
        self.assertIn("ordexa.py refactor T-02", said)
        self.assertIn("F1 规则写了两遍", said)
        good = self.T2[0]["tests/two.check"]
        write(self.root, {"src/app.py": "stock = 5\ndef take(n):\n    return stock - n\n", "tests/two.check": good + "B-002 又一条 | True\n"})
        self.ordexa("refactor", "T-02", ok=1, says="测试变了")
        write(self.root, {"tests/two.check": good})
        self.ordexa("refactor", "T-02")
        self.ordexa("done", "T-02")

    def test_request_lists_high_risk_first(self):
        import review
        from base import Project
        from state import State
        cards = {"tasks/T-02.md": card("T-02", "B-002", "T-01", risk="speed"), "tasks/T-03.md": card("T-03", "B-003", "T-01", risk="money")}
        plan = package_files()["plan.json"]
        plan["starts"][1]["units"][0]["tasks"] = ["T-02", "T-03"]
        self.build({**cards, "plan.json": plan}, exam=False)
        project = Project(self.root)
        lines = [line for line in review.unit_lines(project, State(project), ["U-02"], project.head()) if "package/tasks/" in line]
        self.assertIn("T-03", lines[0])
        self.assertTrue(lines[0].endswith("（risk: money）"), "只写碰了哪几样，不催着先攻：先看代码")
        self.assertTrue(lines[1].endswith("（risk: speed）"))

    def test_request_tells_how_to_open_the_site(self):
        import review
        from base import Project
        from state import State
        commands = package_files()["commands.json"]
        self.build({"commands.json": {**commands, "open": "node scripts/open.mjs"}}, exam=False)
        text = review.how_to(Project(self.root), State(Project(self.root)), "product", "x", "x", "x")
        line = "node scripts/open.mjs    # 打开系统自己用；会打印网址和账号，按 Ctrl-C 停"
        self.assertIn(line, text)
        self.assertLess(text.index("怎么把项目跑起来"), text.index(line))
        self.assertIn("# unit 层：这一层还没有测试", text)
        write(self.root, {"tests/单子.check": "x", "tests/(shop)/[id] x.check": "x"})
        text = review.how_to(Project(self.root), State(Project(self.root)), "product", "x", "x", "x")
        self.assertIn(f"({sys.executable} runner.py 'tests/(shop)/[id] x.check' 'tests/单子.check')    # unit 层；", text)
        self.assertLess(text.index(line), text.index("# unit 层"))


class Gate(Case):
    patch = Red.patch

    def mended(self, task, behavior, broken):
        """照提示改好测试以后：red 说一上来就过了，用 proof，再 refactor、done。"""
        self.ordexa("red", task, behavior, ok=1, says=f"proof {behavior}")
        self.ordexa("proof", behavior, "--break", self.patch(broken))
        self.ordexa("refactor", task, "--none", "只改了测试")
        self.ordexa("done", task)

    def test_dirty(self):
        self.load("ready")
        write(self.root, {"随手.txt": "x"})
        self.ordexa("done", "T-02", ok=1, says=["没提交", "随手.txt"])
        os.unlink(self.root / "随手.txt")
        self.ordexa("done", "T-02")

    def test_secret_file_is_not_committed(self):
        self.load("s0")
        write(self.root, {**STUB, ".env": "PASSWORD=x"})
        self.to_done("T-02", *self.T2)
        self.assertNotIn(".env", git(self.root, "ls-files").split())
        self.ordexa("done", "T-02", ok=1, says=["没提交", ".env", ".gitignore"])
        write(self.root, {".gitignore": "report.xml\n.env\n"})
        self.ordexa("refactor", "T-02")
        self.ordexa("done", "T-02")

    def test_closed_test_weakened(self):
        self.load("s0", three_starts())
        write(self.root, STUB)
        self.to_done("T-02", {**self.T2[0], "tests/one.check": "B-001 库存是 5 | app.stock > 0\n"}, self.T2[1])
        self.ordexa("done", "T-02", ok=1, says=["测试变了", "app.stock == 5", "--tests-changed"])
        self.ordexa("done", "T-02", "--tests-changed", "库存数以后会变")
        self.ordexa("close", "U-02")
        self.ordexa("review", "U-02")
        for text in ("tests/one.check: B-001 库存是 5 | app.stock == 5", "理由：库存数以后会变"):
            self.assertIn(text, self.request("reviews/U-02/1-engineering"))

    ROLES = {**package_files(), "design/api.json": {"openapi": "3.1.0", "paths": {"/api/items/{id}/take": {"post": {
        "operationId": "takeItem", "x-requirements": ["R-001"], "x-caller": "page", "x-roles": {"主管": "全部"}, "x-tables": {"read": [], "write": []}, "responses": {"200": {}, "403": {}}}}}},
        "acceptance.json": [behavior("B-001"), behavior("B-002", covers=["takeItem:200", "takeItem:roles"]), behavior("B-003", journey="J-01")]}

    def test_roles_claimed_but_never_tried(self):
        """covers 写了 X:roles，测试里没有拿每个角色试 X，关不了；试了就行。"""
        self.load("s0", self.ROLES)
        write(self.root, STUB)
        self.to_done("T-02", *self.T2)
        said = self.ordexa("done", "T-02", ok=1, says=["没通过", "B-002 的 takeItem", "tests/two.check", "red T-02 B-002"])
        self.assertNotIn("tryEveryRole", said, "项目没有这个助手，就不提它")
        write(self.root, {"tests/two.check": self.T2[0]["tests/two.check"] + "for role in roles: call(role, f'/api/items/{item}/take')\n"})
        self.mended("T-02", "B-002", STUB)

    def test_which_tests_try_every_role(self):
        for text, good in (("await tryEveryRole(['takeItem', 'other'])", True), ('await tryEveryRole([\n  "other",\n  "takeItem", // 拿走\n])', True),
                           ("const mine = ['takeItem']\nawait tryEveryRole(mine)", True), ("it.each(['takeItem'])('%s', (name) => tryEveryRole([name]))", True),
                           ("await tryEveryRole(['other'])", False), ("await tryEveryRole(['takeItemBack'])", False), ("// await tryEveryRole(['takeItem'])", False),
                           ("import { tryEveryRole } from '../support/roles'\nit('takeItem', () => {})", False), ("const at = 'http://x'; await tryEveryRole(['takeItem'])", True),
                           ("it('takeItem'); await tryEveryRole(['other'])", False)):
            with self.subTest(text):
                self.assertEqual(work.tries_roles(text, "takeItem"), good)

    def test_the_helper_must_name_it(self):
        """有 tryEveryRole 的项目，光写着接口的路径不算。"""
        files = {**self.ROLES, "commands.json": {**package_files()["commands.json"], "test": {"unit": {**package_files()["commands.json"]["test"]["unit"], "files": ["tests/**/*.check", "tests/**/*.test.ts"]}}}}
        self.load("s0", files)
        write(self.root, {**STUB, "tests/support/roles.ts": "export async function tryEveryRole(operations: string[]) {}\n"})
        self.to_done("T-02", {"tests/two.test.ts": self.T2[0]["tests/two.check"] + "fetch('/api/items/1/take')\n"}, self.T2[1])
        self.ordexa("done", "T-02", ok=1, says=["B-002 的 takeItem", "await tryEveryRole(['takeItem'])"])

    def test_type_errors_stop_at_the_first_card(self):
        """commands.json 的 check 每张卡关之前就跑，不等收口。"""
        files = package_files()
        files["commands.json"]["check"] = "! grep -rn TYPO tests src"
        self.load("fresh", files)
        self.to_done("T-01", {"tests/one.check": self.T1[0]["tests/one.check"] + "TYPO\n"}, self.T1[1])
        self.ordexa("done", "T-01", ok=1, says=["没通过", "check 这条命令没成", "TYPO", "重新 red"])
        write(self.root, self.T1[0])
        self.mended("T-01", "B-001", {"src/app.py": "stock = 4\n"})

    def test_files_the_card_did_not_mention(self):
        """只算这张卡自己的提交；旧包没有 files，不拦也不说。"""
        self.load("s0", {**three_starts(), "tasks/T-02.md": card("T-02", "B-002, B-003", "T-01", files="src/{app,别的}.py, tests/")})
        write(self.root, {"手工.txt": "x"})
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "别人自己提交的")
        write(self.root, STUB)
        self.to_done("T-02", self.T2[0], {**self.T2[1], "lib/多的.py": "x = 1\n"})
        said = self.ordexa("done", "T-02", says="T-02 还动了卡里 files 没写的文件：lib/多的.py。不拦")
        self.assertNotIn("手工.txt", said)
        self.assertEqual(self.log_rows("done")[-1]["extra_files"], ["lib/多的.py"])
        self.ordexa("close", "U-02")
        self.ordexa("review", "U-02")
        self.assertIn("- T-02 动了卡里 files 没写的文件：`lib/多的.py`", self.request("reviews/U-02/1-engineering"))
        self.assertNotIn("files 没写", self.tidy("T-02", "名字不清楚", {"src/app.py": self.T2[1]["src/app.py"] + "# 清楚了\n"}), "上次说过的不再说")

    def test_old_package_without_files(self):
        self.load("s0", {f"tasks/{t}.md": re.sub(r"files: .*\n", "", card(t, b, d)) for t, b, d in (("T-01", "B-001", ""), ("T-02", "B-002, B-003", "T-01"))})
        self.ordexa("check", says="没写会动哪些文件（表头的 files）：T-01、T-02")
        self.ordexa("show", "T-02")
        self.assertNotIn("files 没写", self.card_two() or "")

    def test_old_test_broken_by_new_code(self):
        self.load("s0")
        write(self.root, STUB)
        self.to_done("T-02", {"tests/two.check": "B-002 拿走 2 剩 4 | app.take(2) == 4\nB-003 走一遍 | app.take(6) == 0\n"}, {"src/app.py": "stock = 6\ndef take(n): return stock - n\n"})
        self.ordexa("done", "T-02", says="这块业务的 2 条行为")
        self.ordexa("close", "U-02", ok=1, says=["没通过", "B-001 断言失败"])  # 别的块的在收口时跑

    def test_clean_clone_differs(self):
        self.load("s0")
        write(self.root, {**STUB, ".gitignore": "report.xml\nsrc/extra.py\n"})
        self.card_done("T-02", self.T2[0], {"src/app.py": "from extra import stock\ndef take(n): return stock - n\n", "src/extra.py": "stock = 5\n"})
        self.ordexa("verify", ok=1, says="还有没收口的块：U-02")
        self.ordexa("close", "U-02")
        self.passed("U-02")
        self.ordexa("verify", ok=1, says=["复验不一致", "No module named"])
        write(self.root, {".gitignore": "report.xml\n"})
        self.ordexa("verify", ok=1, says="没提交")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "漏交的文件")
        self.ordexa("verify")


class Rehearse(Case):
    """部署脚本放在仓库里，改脚本再提交就能重来。"""

    def with_script(self, step, bad):
        plan = deploy_plan()
        self.good = plan["steps"][step].replace("{name}", "$1").replace("{dir}", "$2").replace("{port}", "$3")
        plan["steps"][step] = f"sh deploy/{step}.sh {{name}} {{dir}} {{port}}"
        self.build({"deploy.json": plan})
        write(self.root, {f"deploy/{step}.sh": bad})
        self.two_starts()
        self.passed("U-02")
        self.ordexa("verify")

    def fix(self, step):
        write(self.root, {f"deploy/{step}.sh": self.good + "\n"})
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "修部署脚本")

    def test_read_differs_after_restore(self):
        self.with_script("restore", "true\n")
        self.ordexa("rehearse", ok=1, says=["演练失败", "清空再恢复之后，读回来的不一样", "之前：pen-3"])
        self.assertEqual([p.name for p in self.box.iterdir() if p.name.startswith("ordexa-dev")], [], "失败后也要收拾干净")
        self.fix("restore")
        self.ordexa("verify")
        self.assertNotIn("没有比数据", self.ordexa("rehearse"), "写了 mark 的，升级和退回也比")

    def test_smoke_passes_after_stop(self):
        self.with_script("smoke", "true\n")
        self.ordexa("rehearse", ok=1, says=["演练失败", "smoke 没在看装上的那一份"])
        self.fix("smoke")
        self.ordexa("rehearse", says="部署演练过了")  # 旧版那份改不了了：停不停得掉只看这一版的
        self.assertIn("verify", self.ordexa("next"), "代码变了，最后的全量要重跑")

    def test_trial_after_the_first_start(self):
        self.load("fresh")
        self.ordexa("rehearse", ok=1, says="还没有 START 收口")
        self.first_start()
        self.ordexa("rehearse", says=["试演", "没有上一版"])
        self.card_two()
        self.ordexa("rehearse", says=["试演", "上一版：S-0"])
        self.ordexa("close", "U-02")
        self.passed("U-02")
        self.assertIn("ordexa.py rehearse", self.ordexa("verify"), "试演不算数")
        self.assertNotIn("试演", self.ordexa("rehearse", says="上一版：S-0"))

    def test_previous_is_not_the_last_start(self):
        """最后一个 START 收口后又改过：上一版还是它前面那个，不是它自己。"""
        self.load("all")
        self.tidy("T-02", "名字不清楚", {"src/app.py": self.T2[1]["src/app.py"] + "# 清楚了\n"})
        self.ordexa("verify")
        self.ordexa("rehearse", says="上一版：S-0 收口时的提交")


class Ports(unittest.TestCase):
    def range(self, ports):
        old = os.environ.get("ORDEXA_PORTS")
        os.environ["ORDEXA_PORTS"] = ports
        self.addCleanup(lambda: os.environ.pop("ORDEXA_PORTS") if old is None else os.environ.update(ORDEXA_PORTS=old))

    def pair(self):
        """两个连着的空端口。"""
        import socket
        for low in range(4200, 4239):
            with socket.socket() as a, socket.socket() as b:
                try:
                    a.bind(("127.0.0.1", low))
                    b.bind(("127.0.0.1", low + 1))
                    return low
                except OSError:
                    continue
        self.skipTest("没有空端口")

    def test_port_just_closed_is_free(self):
        import socket
        import runner
        port = self.pair()
        server = socket.create_server(("127.0.0.1", port))
        client = socket.create_connection(("127.0.0.1", port))
        inside, _ = server.accept()
        inside.close()  # 服务端先关，端口进入 TIME_WAIT
        client.close()
        server.close()
        self.range(f"{port}-{port}")
        self.assertEqual(runner.free_port(), port)
        runner.release(port)

    def test_waits_for_a_busy_port(self):
        import socket
        import threading
        import runner
        port = self.pair()
        server = socket.create_server(("127.0.0.1", port))
        threading.Timer(1, server.close).start()
        self.range(f"{port}-{port}")
        begin = time.monotonic()
        self.assertEqual(runner.free_port(), port)
        self.assertGreater(time.monotonic() - begin, 0.8)
        runner.release(port)


class TwoReviewers(Case):
    def test_ports_differ(self):
        import review
        import runner
        from base import Project
        from state import State
        self.build(exam=False)
        project, low = Project(self.root), Ports("pair").pair()
        Ports.range(self, f"{low}-{low + 1}")
        for _ in range(6):  # 只有两个端口可挑：碰巧六次都不同的机会是 1/64
            texts = [review.how_to(project, State(project), role, "x", "x", "x") for role in ("product", "engineering")]
            ports = [int(re.search(r"E2E_PORT=(\d+)", t).group(1)) for t in texts]
            self.assertEqual(len(set(ports)), 2, ports)
            for port in ports:
                runner.release(port)


class Machine(Case):
    def test_two_writers(self):
        self.load("fresh")
        code = f"import sys; sys.path.insert(0, {str(REPO / 'tool')!r}); from base import Project; p = Project('.'); [ (p.log('x'), p.new_dir('runs', 'x')) for _ in range(100) ]"
        many = [subprocess.Popen([sys.executable, "-c", code], cwd=str(self.root)) for _ in range(4)]
        self.assertEqual([p.wait() for p in many], [0] * 4)
        rows = [json.loads(line) for line in (self.root / "construction/log.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["n"] for r in rows], list(range(1, len(rows) + 1)))
        self.assertEqual(sum(r["event"] == "x" for r in rows), 400)
        self.assertEqual(len(list((self.root / "construction/runs").glob("*-x"))), 400)

    def test_two_commands_at_once(self):
        self.load("s0")
        two = [subprocess.Popen([sys.executable, "package/tool/ordexa.py", "green", "T-02"], cwd=str(self.root), env=self.env, stdout=subprocess.DEVNULL) for _ in range(2)]
        self.assertEqual([p.wait() for p in two], [1, 1])
        rows = [json.loads(line) for line in (self.root / "construction/log.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["n"] for r in rows], list(range(1, len(rows) + 1)))

    def test_timeout_leaves_no_child(self):
        self.load("s0")
        write(self.root, {**STUB, "tests/two.check": "B-002 卡住 | os.system('sleep 471 & sleep 471')\n"})
        begin = time.monotonic()
        self.ordexa("red", "T-02", "B-002", ok=1, says="秒没跑完，已停掉", env={"ORDEXA_TIMEOUT": "2"})
        self.assertLess(time.monotonic() - begin, 30)
        left = subprocess.run(["pgrep", "-f", "sleep 471"], stdout=subprocess.PIPE, text=True).stdout
        self.assertEqual(left, "")

    def test_children_are_found_without_ps(self):
        import runner
        if not os.path.isdir("/proc"):
            self.skipTest("只有 Linux 有 /proc")
        child = subprocess.Popen(["sleep", "9"])
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        self.assertIn((child.pid, os.getpid()), runner.process_table())

    def test_log_line_cut_short(self):
        self.load("s0")
        with open(self.root / "construction/log.jsonl", "a", encoding="utf-8") as stream:
            stream.write('{"n":999,"ev')
        self.ordexa("reopen", "T-01", "x")
        self.ordexa("next", says=["log.jsonl 第 8 行", "跳过了"])

    def test_symlinked_records_are_not_followed(self):
        self.load("fresh")
        (self.box / "别处").mkdir()
        (self.root / "construction/runs").rename(self.box / "别处/runs")
        (self.root / "construction/runs").symlink_to(self.box / "别处/runs")
        self.ordexa("exam", ok=1, says="符号链接")


if __name__ == "__main__":
    unittest.main()
