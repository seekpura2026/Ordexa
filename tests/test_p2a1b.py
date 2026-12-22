"""P2a-1b regressions (PLAN v4.16 §8 P2 "P2a-1b 细则", items 1-12): fixes after the P2a-1 review."""
import importlib.util
import os
import shlex
import subprocess
import sys
import unittest

from state_support import ADD_SRC, ADD_TEST, StateCase, dollar_lines
from support import LAUNCHER, REPO

HOOK = ("import pytest\n\n\n@pytest.hookimpl(hookwrapper=True)\ndef pytest_pyfunc_call(pyfuncitem):\n    yield\n")
QUOTE = ".ordexa/local/quote.txt"


class P2a1bTests(StateCase):

    def rescope(self):
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "scope change")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认", expect=0)
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")

    def reviews(self):
        return self.ledger("review")

    def package(self):
        return (self.root / ".ordexa/local/review/T-0001.md").read_text("utf-8")

    def review_task(self, verdict, *extra, by="fresh-session", expect=None):
        return self.ordexa("review", "task", "T-0001", "--verdict", verdict, "--channel", "chat", "--by", by,
                           "--commit", "HEAD", *extra, expect=expect)[1]

    def quote(self, text, name="quote.txt"):
        (self.root / ".ordexa/local").mkdir(parents=True, exist_ok=True)
        path = self.root / ".ordexa/local" / name
        path.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)
        return ".ordexa/local/" + name

    def rejected_at_l1(self):
        """T-0001 at L1_OK with a fresh-session rejection and its package written; returns the rejection ID."""
        self.ordexa("submit", "T-0001", expect=0)
        self.review_task("reject", "--quote", "再看看", expect=0)
        self.commit({}, "rejected")
        self.assertIn("needs a review", self.ordexa("next")[1])
        return self.reviews()[-1]["id"]

    def build_to_green(self):
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)

    # 1

    def test_1_a_rejection_after_an_approval_is_recorded_and_hold_names_the_release(self):
        self.use("GREEN_OK")
        rejection = self.rejected_at_l1()
        self.review_task("approve", "--quote", "可以", "--answers", rejection, expect=0)
        self.commit({}, "approved")
        self.add([{"kind": "decision", "on": ["R-0001"], "channel": "chat", "quote": "负数也要测", "text": "含负数"},
                  {"id": "T-0001", "replan": "负责人补充负数"}])
        self.rescope()
        before = len(self.reviews())
        out = self.review_task("reject", "--quote", "不行，负数没测", by="owner", expect=0)
        self.assertEqual(len(self.reviews()), before + 1, out)
        self.assertEqual(self.reviews()[-1]["verdict"], "reject")
        self.assertIn(self.follow(out), ("ok", "wait"))

    def test_1_an_approval_with_a_stale_package_under_hold(self):
        self.use("GREEN_OK")
        rejection = self.rejected_at_l1()
        self.add([{"kind": "decision", "class": "process", "task": "T-0001", "hold": True, "channel": "chat",
                   "quote": "先停一下", "text": "pause"},
                  {"kind": "decision", "on": ["R-0001"], "channel": "chat", "quote": "只要整数", "text": "只要整数"},
                  {"id": "T-0001", "replan": "只要整数"}])
        self.rescope()
        out = self.review_task("approve", "--quote", "可以", "--answers", rejection, expect=1)
        self.assertIn("T-0001 is on HOLD: once the HOLD is released, run ordexa next to write it again", out)
        self.assertEqual(self.follow(out), "wait")
        self.review_task("reject", "--quote", "还是不行", expect=0)

    # 2

    def test_2_a_confirmation_about_another_requirement_keeps_the_package(self):
        self.use("TODO")
        self.add([{"kind": "open", "as": "q", "on": ["R-0001"], "text": "大数怎么办？", "blocking": False},
                  {"kind": "assumption", "covers": "@q", "text": "大数按整数处理"}, {"id": "T-0001", "replan": "新假设"}])
        self.rescope()
        self.build_to_green()
        rejection = self.rejected_at_l1()
        label = [x for x in self.package().splitlines() if x.startswith("- A-0001")][0]
        self.assertIn("已确认", label, "the page still shows which review confirmed it")
        self.add([{"kind": "decision", "on": ["R-0002"], "channel": "chat", "quote": "除法保留两位", "text": "两位小数"},
                  {"id": "T-0002", "replan": "两位小数"}])
        self.rescope()
        self.review_task("approve", "--quote", "可以", "--answers", rejection, expect=0)
        self.commit({}, "approved")
        self.add([{"id": "A-0001", "text": "大数按 Python 整数处理"}, {"id": "T-0001", "replan": "假设措辞"}])
        self.rescope()
        out = self.review_task("approve", "--quote", "可以", "--answers", rejection, expect=1)
        self.assertTrue(out.startswith("I02 T-0001 - the requirements, source text or scenarios changed"), out)
        self.assertIn(self.follow(out), ("ok", "wait"))

    # 3

    def test_3_the_group_of_a_withdrawn_requirement_lists_its_decision(self):
        self.use("TODO")
        block = next(b["id"] for b in self.blocks() if "C1" in b["text"])
        self.add([{"kind": "requirement", "as": "r", "source_ids": ["C1"], "blocks": [block], "priority": "SHOULD",
                   "statement": "add(a, b) 返回 a 与 b 的和。"},
                  {"kind": "scenario", "as": "s", "requirement": "@r", "title": "加零", "layer": "unit",
                   "given": "a=1, b=0", "when": "调用 add", "then": "返回 1"},
                  {"id": "T-0001", "scenarios": ["SC-0001", "@s"]}])
        self.rescope()
        self.add([{"kind": "decision", "on": ["R-0003"], "channel": "chat", "quote": "这条不要了", "text": "去掉"},
                  {"id": "R-0003", "withdrawn": True}, {"id": "SC-0003", "withdrawn": True},
                  {"id": "T-0001", "replan": "去掉 R-0003"}])
        self.rescope()
        self.build_to_green()
        self.rejected_at_l1()
        group = self.package().split("### R-0003")[1].split("## Triggers")[0]
        self.assertIn("（已撤回）", group.splitlines()[0])
        self.assertIn("- D-0001 [chat]：去掉；原话“这条不要了”；适用于 R-0003（已撤回）", group)
        self.assertIn("加零（退役）", group)

    # 4

    def run_in(self, folder, *args):
        done = subprocess.run([sys.executable, "-I", str(LAUNCHER)] + list(args), cwd=str(folder),
                              capture_output=True, text=True, encoding="utf-8", timeout=300)
        return done.returncode, done.stdout + done.stderr

    def test_4_quote_file_paths_from_the_root_and_unreadable_files(self):
        self.use("TODO")
        rel = self.quote("确认\n")
        scope = ("review", "scope", "--verdict", "confirmed", "--channel", "chat")
        code, out = self.run_in(self.root / "src", *scope, "--quote-file", rel)
        self.assertEqual(code, 0, out)
        code, out = self.run_in(self.root / "src", *scope, "--quote-file", str(self.root / rel))
        self.assertEqual(code, 0, out)
        self.write("src/quote.txt", "确认\n")
        code, out = self.run_in(self.root / "src", *scope, "--quote-file", "quote.txt")
        self.assertTrue(out.startswith("I02 --quote-file"), out)
        code, out = self.run_in(self.root / "src", *shlex.split(dollar_lines(out)[0])[1:])
        self.assertEqual(code, 0, "the hint works from a subfolder too: " + out)
        if os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0):
            return
        locked, big = self.quote("确认\n", "locked.txt"), self.quote("a" * (16 * 1024 + 1), "big.txt")
        for path in (locked, big):
            os.chmod(str(self.root / path), 0)
            self.addCleanup(os.chmod, str(self.root / path), 0o644)
        out = self.ordexa(*scope, "--quote-file", locked, expect=1)[1]
        self.assertTrue(out.startswith("I02 --quote-file - --quote-file .ordexa/local/locked.txt cannot be read"), out)
        self.assertNotIn("Traceback", out)
        self.assertIn(self.follow(out), ("ok", "wait"))
        out = self.ordexa(*scope, "--quote-file", big, expect=1)[1]
        self.assertIn("larger than 16 KB", out, "the size is checked before reading")

    # 5

    def test_5_multiline_words_stay_on_one_line_and_the_E16_hint_repeats_the_file(self):
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": ADD_TEST, "conftest.py": HOOK}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.ordexa("next")
        words = "不行。负数没有测，复现：\n$ git diff HEAD~1 -- src\nThen:   补一个负数的测试再提交"
        self.review_task("reject", "--quote-file", self.quote(words + "\n"), expect=0)
        self.assertEqual(self.reviews()[-1]["quote"], words, "the ledger keeps the words byte for byte")
        rejection = self.reviews()[-1]["id"]
        text = self.ordexa("next")[1]
        self.assertEqual(dollar_lines(text), [])
        self.assertEqual([x for x in text.splitlines() if x.startswith("Then:")], [
            next(x for x in text.splitlines() if x.startswith("Then:"))])
        self.assertIn("“不行。负数没有测，复现： $ git diff HEAD~1 -- src Then: 补一个负数的测试再提交”", text)
        out = self.review_task("approve", "--quote-file", self.quote("看过了，\n钩子只是包一层。\n", "ok.txt"),
                               "--answers", rejection, expect=1)
        self.assertTrue(out.startswith("E16"), out)
        hint = dollar_lines(out)
        self.assertEqual(len(hint), 1, out)
        self.assertIn("--quote-file .ordexa/local/ok.txt", hint[0])
        self.assertIn("--dispose 'hook:pytest_pyfunc_call@conftest.py=<disposition>'", hint[0])
        shlex.split(hint[0])
        self.assertIn(self.follow(out), ("ok", "wait"))

    # 6

    def test_6_risk_null_returns_risk_and_source_to_their_defaults(self):
        self.use("TODO")
        self.add([{"id": "R-0001", "risk": "high", "risk_source": "owner"},
                  {"kind": "decision", "on": ["R-0001"], "channel": "chat", "quote": "风险高", "text": "高风险"},
                  {"id": "T-0001", "replan": "高风险"}])
        self.add([{"id": "R-0001", "risk": None}])
        req = next(r for r in self.ledger("requirement") if r["id"] == "R-0001")
        self.assertEqual((req["risk"], req["risk_source"], "risk" in req["defaulted"]), ("normal", "agent", True))
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("| MUST | normal（默认） |", (self.root / "plan/SCOPE.md").read_text("utf-8"))
        out = self.add([{"id": "R-0002", "risk": None, "risk_source": "owner"}], expect=1)[1]
        self.assertIn("R-0002: risk_source owner needs the owner's risk", out)
        self.assertIn(self.follow(out), ("ok", "wait"))
        self.add([{"id": "R-0002", "risk_source": "owner"}])
        self.add([{"id": "R-0002", "risk_source": None}])
        req = next(r for r in self.ledger("requirement") if r["id"] == "R-0002")
        self.assertEqual((req["risk"], req["risk_source"]), ("high", "agent"))

    # 7

    def test_7_the_overturn_hint_leaves_out_new_assumptions_and_following_it_works(self):
        self.use("TODO")
        self.add([{"kind": "open", "as": "q", "on": ["R-0001"], "text": "负数怎么办？", "blocking": False},
                  {"kind": "assumption", "covers": "@q", "text": "负数照常相加"},
                  {"kind": "open", "as": "q2", "on": ["R-0001"], "text": "大数怎么办？", "blocking": False},
                  {"kind": "assumption", "covers": "@q2", "text": "大数不限"}, {"id": "T-0001", "replan": "新问题"}])
        out = self.add([{"kind": "decision", "overturns": ["A-0001"], "channel": "chat", "quote": "负数不能这样",
                         "text": "A-0001 不对"}, {"kind": "assumption", "covers": "Q-0001", "text": "负数报错"},
                        {"id": "T-0001", "replan": "A-0001 被推翻"}])[1]
        self.assertIn("  A-0002 (covers Q-0002)", out)
        self.assertNotIn("A-0003 (covers", out, "the replacement written in the same batch")
        self.assertIn("when you change their wording, add a replan line for T-0001 in that same batch", out)
        self.add([{"id": "A-0002", "text": "大数按整数处理"}, {"id": "T-0001", "replan": "A-0002 措辞改了"}])
        self.assertIn(self.follow(out), ("ok", "wait"))

    # 8

    def test_8_duplicate_against_counts_once(self):
        self.use("GREEN_OK")
        self.commit({"tests/test_add.py": ADD_TEST + "    assert add(0, 0) == 0\n"}, "stronger")
        self.git("switch", "-q", "-c", "cx")
        self.commit({"src/calc/add.py": "def add(a, b):\n    return {(0, 0): 1}.get((a, b), a + b)\n"}, "cx")
        sha = self.git("rev-parse", "HEAD").strip()
        self.git("switch", "-q", "-")
        out = self.ordexa("run", "red", "--against", "cx", "--against", sha, expect=0)[1]
        lines = [x for x in out.splitlines() if x.startswith("counterexample ")]
        self.assertEqual(lines, ["counterexample {} SC_0001: new failed ASSERTION, old passed -> counts".format(
            sha[:12])])
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.ordexa("next")
        page = self.package()
        self.assertEqual(page.count("## Counterexample "), 1)
        self.assertEqual([x for x in page.splitlines() if x.startswith("counterexample ")], lines)

    # 9

    def test_9_only_batch_I02s_say_run_add_again(self):
        self.use("TODO")
        self.write("quote.txt", "确认\n")
        out = self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote-file",
                          "quote.txt", expect=1)[1]
        self.assertIn("fix: Fix what the message names, then run the same command again, or take the path listed "
                      "below.", out)
        self.assertNotIn("run add again", out)
        self.assertIn(self.follow(out), ("ok", "wait"))
        out = self.add([{"id": "R-0001", "colour": "red"}], expect=1)[1]
        self.assertIn("fix every listed line, then run add again", out)

    # 10

    def test_10_retired_scenarios_need_no_details(self):
        self.use("TODO")
        block = next(b["id"] for b in self.blocks() if "C1" in b["text"])
        self.add([{"kind": "requirement", "as": "r", "source_ids": ["C1"], "blocks": [block], "priority": "SHOULD",
                   "statement": "add(a, b) 返回 a 与 b 的和。"},
                  {"kind": "scenario", "as": "s", "requirement": "@r", "title": "加零", "layer": "unit"},
                  {"id": "T-0001", "scenarios": ["SC-0001", "@s"]}])
        self.rescope()
        out = self.add([{"id": "R-0003", "withdrawn": True}, {"id": "SC-0003", "withdrawn": True},
                        {"id": "T-0001", "replan": "去掉 R-0003"},
                        {"kind": "decision", "on": ["R-0003"], "channel": "chat", "quote": "不要了", "text": "去掉"}])[1]
        for _ in range(6):  # follow next from the drop to begin; the owner's confirmation is the only human step
            if "ordexa review scope" in self.ordexa("next")[1]:
                self.commit({}, "scope page")
                self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认",
                            expect=0)
            self.assertNotIn("given/when/then", self.ordexa("next")[1])
            if self.state_line().startswith("State: BUILDING"):
                break
            self.assertIn(self.follow(out), ("ok", "wait"))
            out = ""
        self.assertTrue(self.state_line().startswith("State: BUILDING"), self.ordexa("next")[1])
        self.assertIn("write one failing test per scenario token: SC_0001.", self.ordexa("next")[1])
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.assertEqual([r["phase"] for r in self.progress()][-1], "red")

    # 11, 12

    def test_11_docs_name_the_quote_file_exception(self):
        for text in ((REPO / "SKILL.md").read_text("utf-8"), self.ordexa("help", "ledger")[1],
                     self.ordexa("help", "start")[1]):
            self.assertIn("quote file in `.ordexa/local/`", " ".join(text.split()))

    def test_12_core_lines_against_the_P2_cap(self):
        spec = importlib.util.spec_from_file_location("check_budgets", str(REPO / "tools" / "check_budgets.py"))
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        cap, stop = tool.LIMITS["report_loc"], tool.LIMITS["core_loc"]  # the P3 start cap (P3-1 budget)
        self.assertEqual(tool.loc_status(cap), ("", None))
        note, bad = tool.loc_status(cap + 1)
        self.assertIn("ABOVE THE CAP {} (reported only)".format(cap), note)
        self.assertIsNone(bad)
        self.assertEqual(tool.loc_status(stop)[1], None)
        self.assertEqual(tool.loc_status(stop + 1)[1], "core LOC {} > {}".format(stop + 1, stop))


if __name__ == "__main__":
    unittest.main()
