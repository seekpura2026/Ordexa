"""设计第 8 节的表：每一行先被拦，照说的做了就放行。（查漏的几行在 test_checks.py，无障碍在 tests/tools。）"""
import json
import os
import re
import subprocess
import sys
import time
import unittest

import context  # noqa: F401
from support import Case, REPO, card, deploy_plan, git, package_files, write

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

    def test_already_true_needs_proof(self):
        self.load("s0")
        write(self.root, self.T2[1])
        write(self.root, {"tests/two.check": "B-002 拿走 2 剩 3 | app.take(2) == 3\n"})
        self.ordexa("red", "T-02", "B-002", ok=1, says=["一上来就过了", "proof B-002"])
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "先写了代码")
        write(self.root, {"src/app.py": "stock = 5\ndef take(n): return stock\n"})
        write(self.box, {"bad.patch": "不是补丁", "break.patch": git(self.root, "diff")})
        git(self.root, "checkout", "-q", ".")
        self.ordexa("proof", "B-002", "--break", str(self.box / "bad.patch"), ok=1, says="打不上")
        before = (self.root / "src/app.py").read_text()
        self.ordexa("proof", "B-002", "--break", str(self.box / "break.patch"), says="代码弄坏时测试会失败")
        self.assertEqual((self.root / "src/app.py").read_text(), before)
        self.assertIn("red T-02", self.ordexa("next"))

    def test_patch_may_not_touch_tests_and_must_break(self):
        self.load("s0")
        write(self.root, self.T2[1])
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

    def test_code_touched_during_red_is_told_to_reviewer(self):
        self.load("s0")
        write(self.root, STUB)
        write(self.root, self.T2[0])
        self.assertNotIn("业务代码也", self.ordexa("red", "T-02"), "几乎每张卡都有，屏幕上说了也没人看")
        write(self.root, self.T2[1])
        self.ordexa("green", "T-02")
        self.ordexa("refactor", "T-02")
        self.ordexa("done", "T-02")
        self.ordexa("review", "U-02")
        request = self.request("U-02/1-engineering")
        self.assertIn("业务代码也动了：`src/app.py`（加了 1 行）", request)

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
        self.assertIn("review U-01", self.ordexa("next"))
        self.unit_done("U-01")
        self.ordexa("close", "S-0", says="S-0.2")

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
    """评审按块做：一块的卡都关了评一次，要改就重开那张卡，再评一轮。"""

    def test_only_a_finished_unit(self):
        self.load("ready")
        self.ordexa("review", "T-02", ok=1, says=["评审按块做", "review U-02"])
        self.ordexa("review", "U-02", ok=1, says="U-02 还有卡没关：T-02")
        self.ordexa("review", "U-09", ok=1, says="计划里没有 U-09")
        self.assertIn("第 4 步，共 4 步", self.ordexa("next"))
        self.assertIn("ordexa.py review U-02", self.ordexa("done", "T-02"))
        write(self.root, {"随手.txt": "x"})
        self.ordexa("review", "U-02", ok=1, says="没提交")

    def test_rounds(self):
        self.load("carded")
        self.ordexa("close", "U-02", ok=1, says=["评审没过", "还没有评审"])
        self.ordexa("review", "U-02")
        self.assertIn("等评审", self.ordexa("next"))
        self.ordexa("review", "U-02", ok=1, says="还没交回结果")
        bad = [({"checked": []}, "至少要三条"), ({"commit": "0" * 40}, "要评的是"), ({"verdict": "pass", "findings": [MUST]}, "却写了 pass"),
               ({"findings": [{**MUST, "where": "src/app.py:99"}]}, "位置不存在"), ({"role": "product"}, "应该是 engineering"), ({"verdict": "ok"}, "只能写 pass 或 changes")]
        for change, says in bad:
            self.answer(**change)
            self.ordexa("review", "U-02", ok=1, says=["评审没过", says])
            (self.root / "construction/reviews/U-02/1-engineering/RESULT.json").unlink()
        self.answer(MUST)
        self.ordexa("review", "U-02", ok=1, says=["会变负数", "DISPUTE.md", "reopen T-…", "--tidy"])
        self.ordexa("close", "U-02", ok=1, says="会变负数")
        self.assertIn("reopen T-…", self.ordexa("next"))
        better = {"src/app.py": "stock = 5\ndef take(n):\n    return max(stock - n, 0)\n"}
        write(self.root, better)
        git(self.root, "commit", "-qam", "没有重开卡就改了")
        self.ordexa("review", "U-02", ok=1, says="会变负数")
        git(self.root, "revert", "--no-edit", "HEAD")
        self.ordexa("reopen", "T-02", "F1 会变负数")
        write(self.root, {"tests/two.check": self.T2[0]["tests/two.check"] + "B-002 不会变负数 | app.take(9) == 0\n"})
        self.ordexa("red", "T-02", "B-002")
        write(self.root, better)
        for step in ("green", "refactor", "done"):
            said = self.ordexa(step, "T-02")
        self.assertIn("第 2 轮", said)
        self.ordexa("close", "U-02", ok=1, says="还没有评过现在的内容")
        self.ordexa("review", "U-02", says="第 2 轮")
        request = self.request("U-02/2-engineering")
        for text in ("这一轮只看改动和上轮的发现", "重开 T-02 的原因：F1 会变负数", "（上一轮之后改过）", "1-engineering/RESULT.json"):
            self.assertIn(text, request)
        self.answer()
        self.ordexa("review", "U-02", says="第 2 轮评审过了")
        self.ordexa("close", "U-02")

    def test_tidy(self):
        self.load("carded")
        self.ordexa("review", "U-02")
        self.answer({**MUST, "what": "规则写了两遍"})
        self.ordexa("review", "U-02", ok=1)
        said = self.ordexa("reopen", "T-02", "F1 规则写了两遍", "--tidy")
        self.assertIn("ordexa.py refactor T-02", said)
        self.assertIn("F1 规则写了两遍", said)
        good = self.T2[0]["tests/two.check"]
        write(self.root, {"src/app.py": "stock = 5\ndef take(n):\n    return stock - n\n", "tests/two.check": good + "B-002 又一条 | True\n"})
        self.ordexa("refactor", "T-02", ok=1, says="测试变了")
        write(self.root, {"tests/two.check": good})
        self.ordexa("refactor", "T-02")
        self.ordexa("done", "T-02")
        self.unit_done("U-02")

    def test_dispute(self):
        self.load("carded")
        self.ordexa("review", "U-02")
        self.answer(MUST)
        self.ordexa("review", "U-02", ok=1)
        write(self.root, {"construction/reviews/U-02/1-engineering/DISPUTE.md": "规格没要求拦"})
        self.ordexa("review", "U-02", says="1-engineering-ruling")
        self.assertIn("ruling/REQUEST.md", self.ordexa("next"))
        self.answer()
        self.ordexa("review", "U-02", says="评审过了")
        self.ordexa("close", "U-02")

    def test_code_changed_outside_a_card_after_the_review(self):
        self.load("carded")
        self.passed("U-02")
        write(self.root, {"src/more.py": "x = 1\n"})
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "卡外面的改动")
        self.ordexa("close", "U-02", ok=1, says="还没有评过现在的内容")
        self.ordexa("review", "U-02", says="第 2 轮")
        self.assertIn("src/more.py", self.request("U-02/2-engineering"))

    def test_other_units_do_not_matter_and_old_ones_show_only_the_change(self):
        self.load("carded")
        self.passed("U-02")
        self.ordexa("reopen", "T-01", "库存是五", "--tidy")
        write(self.root, {"src/app.py": self.T2[1]["src/app.py"] + "# 五支\n"})
        self.ordexa("refactor", "T-01")
        self.ordexa("done", "T-01")
        self.assertIn("ordexa.py review U-01", self.ordexa("next"))
        self.assertIn("第 1 轮评审，通过", (self.root / "construction/PROGRESS.md").read_text(encoding="utf-8").split("- U-02")[1])
        self.ordexa("review", "U-01", says="第 2 轮")
        changed = next(line for line in self.request("U-01/2-engineering").splitlines() if "改了哪些文件" in line)
        self.assertIn("src/app.py", changed)
        self.assertNotIn("tests/two.check", changed, "中间别的块的改动不归它")
        self.answer()
        self.ordexa("review", "U-01")
        self.ordexa("close", "U-01")
        self.ordexa("close", "U-02", says="U-02 收口了")

    def test_request_lists_high_risk_first_and_who_reviews(self):
        import review
        from base import Project
        from state import State
        cards = {"tasks/T-02.md": card("T-02", "B-002", "T-01", pages="P-01"), "tasks/T-03.md": card("T-03", "B-003", "T-01", risk="high")}
        plan = package_files()["plan.json"]
        plan["starts"][1]["units"][0]["tasks"] = ["T-02", "T-03"]
        self.build({**cards, "plan.json": plan}, exam=False)
        project = Project(self.root)
        project.log("red", task="T-02", files={}, tests={}, base=project.head(), commit=project.head())
        state = State(project)
        self.assertEqual(review.roles_for(state, "U-02"), ["product", "engineering"])
        self.assertEqual(review.roles_for(state, "U-01"), ["engineering"])
        lines = [line for line in review.unit_lines(project, state, state.units["U-02"], project.head()) if "package/tasks/" in line]
        self.assertIn("T-03", lines[0])
        self.assertIn("risk: high", lines[0])
        self.assertIn("T-02", lines[1])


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
        self.assertLess(text.index(line), text.index("# unit 层"))


class Gate(Case):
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
        self.load("s0")
        write(self.root, STUB)
        self.to_done("T-02", {**self.T2[0], "tests/one.check": "B-001 库存是 5 | app.stock > 0\n"}, self.T2[1])
        self.ordexa("done", "T-02", ok=1, says=["测试变了", "app.stock == 5", "--tests-changed"])
        self.ordexa("done", "T-02", "--tests-changed", "库存数以后会变")
        self.ordexa("review", "U-02")
        for text in ("tests/one.check: B-001 库存是 5 | app.stock == 5", "理由：库存数以后会变"):
            self.assertIn(text, self.request("U-02/1-engineering"))

    def test_old_test_broken_by_new_code(self):
        self.load("s0")
        write(self.root, STUB)
        self.to_done("T-02", {"tests/two.check": "B-002 拿走 2 剩 4 | app.take(2) == 4\nB-003 走一遍 | app.take(6) == 0\n"}, {"src/app.py": "stock = 6\ndef take(n): return stock - n\n"})
        self.ordexa("done", "T-02", ok=1, says="B-001 断言失败")

    def test_clean_clone_differs(self):
        self.load("s0")
        write(self.root, {**STUB, ".gitignore": "report.xml\nsrc/extra.py\n"})
        self.card_done("T-02", self.T2[0], {"src/app.py": "from extra import stock\ndef take(n): return stock - n\n", "src/extra.py": "stock = 5\n"})
        self.ordexa("close", "S-1", ok=1, says="还有没收口的块：U-02")
        self.unit_done("U-02")
        self.ordexa("close", "S-1", ok=1, says=["复验不一致", "No module named"])
        write(self.root, {".gitignore": "report.xml\n"})
        self.ordexa("close", "S-1", ok=1, says="没提交")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "漏交的文件")
        self.ordexa("close", "S-1")


class Rehearse(Case):
    """部署脚本放在仓库里，改脚本再提交就能重来。"""

    def with_script(self, step, bad):
        plan = deploy_plan()
        self.good = plan["steps"][step].replace("{name}", "$1").replace("{dir}", "$2").replace("{port}", "$3")
        plan["steps"][step] = f"sh deploy/{step}.sh {{name}} {{dir}} {{port}}"
        self.build({"deploy.json": plan})
        write(self.root, {f"deploy/{step}.sh": bad})
        self.all_starts()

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
        self.ordexa("rehearse", says="没有写数据的接口")

    def test_smoke_passes_after_stop(self):
        self.with_script("smoke", "true\n")
        self.ordexa("rehearse", ok=1, says=["演练失败", "没有真的在看网站"])
        self.fix("smoke")
        self.ordexa("rehearse")
        self.assertIn("verify", self.ordexa("next"), "代码变了，最后的全量要重跑")

    def test_trial_after_the_first_start(self):
        self.load("fresh")
        self.ordexa("rehearse", ok=1, says="还没有 START 收口")
        self.first_start()
        self.ordexa("rehearse", says=["试演", "没有上一版"])
        self.card_two()
        self.ordexa("rehearse", says=["试演", "上一版（S-0）"])
        self.unit_done("U-02")
        self.ordexa("close", "S-1")
        self.assertIn("ordexa.py rehearse", self.ordexa("verify"), "试演不算数")
        self.assertNotIn("试演", self.ordexa("rehearse", says="上一版（S-0）"))

    def test_no_earlier_start(self):
        files = {"tasks/T-01.md": card("T-01", "B-001, B-002, B-003"), "plan.json": {"starts": [
            {"id": "S-0", "title": "全部", "units": [{"id": "U-01", "title": "x", "journeys": ["J-01"], "tasks": ["T-01"]}]}]}}
        self.build(files)
        (self.root / "package/tasks/T-02.md").unlink()
        self.stamp()
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "只有一个 START")
        write(self.root, {"src/app.py": "stock = 0\ndef take(n): return None\n"})
        self.card_done("T-01", {**self.T1[0], **self.T2[0]}, self.T2[1])
        self.unit_done("U-01")
        self.ordexa("close", "S-0")
        self.ordexa("rehearse", says=["没有上一版", "如实列出"])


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
        self.assertIn("有 1 行读不出来", self.ordexa("next"))

    def test_symlinked_records_are_not_followed(self):
        self.load("fresh")
        (self.box / "别处").mkdir()
        (self.root / "construction/runs").rename(self.box / "别处/runs")
        (self.root / "construction/runs").symlink_to(self.box / "别处/runs")
        self.ordexa("exam", ok=1, says="符号链接")


if __name__ == "__main__":
    unittest.main()
