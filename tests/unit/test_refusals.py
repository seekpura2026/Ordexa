"""设计第 8 节的表：每一行先被拦，照说的做了就放行。（查漏的几行在 test_checks.py，无障碍在 tests/tools。）"""
import json
import os
import subprocess
import sys
import time
import unittest

import context  # noqa: F401
from support import Case, REPO, deploy_plan, git, write

STUB = {"src/app.py": "stock = 5\ndef take(n): return None\n"}
MUST = {"id": "F1", "level": "must", "where": "src/app.py:2", "what": "会变负数", "repro": "take(9)", "expected": "拒绝"}


class Red(Case):
    def test_not_failing_by_assertion(self):
        self.load("s0")
        write(self.root, self.T2[0])
        self.ordexa("red", "T-02", ok=1, says=["没先失败", "出错（不是断言失败）", "空的实现"])
        write(self.root, STUB)
        self.ordexa("red", "T-02", says="都因为断言失败了")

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
        self.assertIn("业务代码也有改动", self.ordexa_red_two())
        write(self.root, self.T2[1])
        self.ordexa("green", "T-02")
        self.ordexa("refactor", "T-02")
        self.ordexa("review", "T-02")
        request = next((self.root / "construction/reviews/T-02").rglob("REQUEST.md")).read_text(encoding="utf-8")
        self.assertIn("业务代码也动了：`src/app.py`", request)

    def ordexa_red_two(self):
        write(self.root, self.T2[0])
        return self.ordexa("red", "T-02")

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


class Package(Case):
    def test_changed_without_change(self):
        self.load("s0")
        write(self.root, {"package/spec.md": "偷偷改了规格"})
        write(self.root, {**STUB, **self.T2[0]})
        self.ordexa("red", "T-02", ok=1, says=["包被改了", "package/spec.md"])
        self.assertIn("change begin", self.ordexa("next"))
        git(self.root, "checkout", "HEAD", "--", "package")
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
        self.assertIn("close U-01", self.ordexa("next"))
        self.ordexa("close", "U-01")
        self.ordexa("close", "S-0", says="S-0.2")

    def test_reopen_needs_a_test_that_shows_the_problem(self):
        self.load("s0")
        self.ordexa("reopen", "T-01", "库存能是负数")
        self.assertIn("change begin", self.ordexa("next"))
        self.ordexa("refactor", "T-01", ok=1, says="还没有能重现问题的测试")
        write(self.root, {"tests/one.check": "B-001 库存是 5 | app.stock == 5\nB-001 有上限 | app.limit == 9\n", "src/app.py": "stock = 5\nlimit = 0\n"})
        self.ordexa("red", "T-01", "B-001")
        write(self.root, {"src/app.py": "stock = 5\nlimit = 9\n"})
        self.ordexa("green", "T-01")


class Review(Case):
    def test_review_rounds(self):
        self.load("s0")
        write(self.root, STUB)
        self.to_review("T-02", *self.T2)
        self.ordexa("done", "T-02", ok=1, says=["评审没过", "还没有评审"])
        self.ordexa("review", "T-02")
        self.ordexa("review", "T-02", ok=1, says="还没交回结果")
        bad = [({"checked": []}, "至少要三条"), ({"commit": "0" * 40}, "要评的是"), ({"verdict": "pass", "findings": [MUST]}, "却写了 pass"),
               ({"findings": [{**MUST, "where": "src/app.py:99"}]}, "位置不存在"), ({"role": "product"}, "应该是 engineering"), ({"verdict": "ok"}, "只能写 pass 或 changes")]
        for change, says in bad:
            self.answer(**change)
            self.ordexa("review", "T-02", ok=1, says=["评审没过", says])
            next((self.root / "construction/reviews/T-02").rglob("RESULT.json")).unlink()
        self.answer(MUST)
        self.ordexa("review", "T-02", ok=1, says=["会变负数", "DISPUTE.md"])
        self.ordexa("done", "T-02", ok=1, says="会变负数")
        write(self.root, {"src/app.py": "stock = 5\ndef take(n):\n    return max(stock - n, 0)\n"})
        self.assertIn("refactor T-02", self.ordexa("next"))
        self.ordexa("review", "T-02", ok=1, says="还没过 refactor")
        self.ordexa("refactor", "T-02")
        self.ordexa("done", "T-02", ok=1, says="评审之后代码又变了")
        self.ordexa("review", "T-02", says="第 2 轮")
        request = (self.root / "construction/reviews/T-02/2-engineering/REQUEST.md").read_text(encoding="utf-8")
        self.assertIn("这一轮只看改动和上轮的发现", request)
        self.answer()
        self.ordexa("review", "T-02", says="第 2 轮评审过了")
        self.ordexa("done", "T-02")

    def test_dispute(self):
        self.load("s0")
        write(self.root, STUB)
        self.to_review("T-02", *self.T2)
        self.ordexa("review", "T-02")
        self.answer(MUST)
        self.ordexa("review", "T-02", ok=1)
        write(self.root, {"construction/reviews/T-02/1-engineering/DISPUTE.md": "规格没要求拦"})
        self.ordexa("review", "T-02", says="1-engineering-ruling")
        self.assertIn("ruling/REQUEST.md", self.ordexa("next"))
        self.answer()
        self.ordexa("review", "T-02", says="评审过了")
        self.ordexa("done", "T-02")


class Gate(Case):
    def test_dirty(self):
        self.load("reviewed")
        write(self.root, {"随手.txt": "x"})
        self.ordexa("done", "T-02", ok=1, says=["没提交", "随手.txt"])
        os.unlink(self.root / "随手.txt")
        self.ordexa("done", "T-02")

    def test_secret_file_is_not_committed(self):
        self.load("s0")
        write(self.root, {**STUB, ".env": "PASSWORD=x"})
        self.to_review("T-02", *self.T2)
        self.assertNotIn(".env", git(self.root, "ls-files").split())
        self.ordexa("review", "T-02", ok=1, says=["没提交", ".env", ".gitignore"])
        write(self.root, {".gitignore": "report.xml\n.env\n"})
        self.ordexa("refactor", "T-02")
        self.ordexa("review", "T-02")

    def test_closed_test_weakened(self):
        self.load("s0")
        write(self.root, STUB)
        self.to_review("T-02", {**self.T2[0], "tests/one.check": "B-001 库存是 5 | app.stock > 0\n"}, self.T2[1])
        self.ordexa("review", "T-02")
        request = next((self.root / "construction/reviews/T-02").rglob("REQUEST.md")).read_text(encoding="utf-8")
        self.assertIn("tests/one.check: B-001 库存是 5 | app.stock == 5", request)
        self.answer()
        self.ordexa("review", "T-02")
        self.ordexa("done", "T-02", ok=1, says=["测试变了", "app.stock == 5", "--tests-changed"])
        self.ordexa("done", "T-02", "--tests-changed", "库存数以后会变")

    def test_old_test_broken_by_new_code(self):
        self.load("s0")
        write(self.root, STUB)
        self.card_ready_with_broken_old_test()
        self.ordexa("done", "T-02", ok=1, says="B-001 断言失败")

    def card_ready_with_broken_old_test(self):
        self.to_review("T-02", *({"tests/two.check": "B-002 拿走 2 剩 4 | app.take(2) == 4\nB-003 走一遍 | app.take(6) == 0\n"}, {"src/app.py": "stock = 6\ndef take(n): return stock - n\n"}))
        self.ordexa("review", "T-02")
        self.answer()
        self.ordexa("review", "T-02")

    def test_clean_clone_differs(self):
        self.load("s0")
        write(self.root, {**STUB, ".gitignore": "report.xml\nsrc/extra.py\n"})
        self.card_done("T-02", self.T2[0], {"src/app.py": "from extra import stock\ndef take(n): return stock - n\n", "src/extra.py": "stock = 5\n"})
        self.ordexa("close", "S-1", ok=1, says="还有没收口的块：U-02")
        self.ordexa("close", "U-02")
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

    def test_no_earlier_start(self):
        files = {"tasks/T-01.md": __import__("support").card("T-01", "B-001, B-002, B-003"), "plan.json": {"starts": [
            {"id": "S-0", "title": "全部", "units": [{"id": "U-01", "title": "x", "journeys": ["J-01"], "tasks": ["T-01"]}]}]}}
        self.build(files)
        (self.root / "package/tasks/T-02.md").unlink()
        self.stamp()
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "只有一个 START")
        write(self.root, {"src/app.py": "stock = 0\ndef take(n): return None\n"})
        self.card_done("T-01", {**self.T1[0], **self.T2[0]}, self.T2[1])
        for what in ("U-01", "S-0"):
            self.ordexa("close", what)
        self.ordexa("rehearse", says=["没有上一版", "如实列出"])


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
