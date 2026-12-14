"""P2a-1 regressions (PLAN v4.14 §8 P2): the review package by requirement, --quote-file, risk_source and O11, the
hint after an overturn or amend, and the per-pair counterexample results."""
import json
import re

from state_support import ADD_SRC, ADD_TEST, StateCase

TWO = ("from calc.add import add\n\n\ndef test_adds__SC_0001():\n    assert add(2, 3) == 5{}\n\n\n"
       "def test_negative__SC_0003():\n    assert add(-1, 1) == 0{}\n")


class P2a1Tests(StateCase):

    def rescope(self):
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "scope change")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认", expect=0)
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")

    def package(self):
        return (self.root / ".ordexa/local/review/T-0001.md").read_text("utf-8")

    def reviews(self):
        return self.ledger("review")

    # 1. the review package by requirement

    def test_1_package_groups_by_requirement_and_refuses_a_stale_package(self):
        self.use("TODO")
        block = next(b["id"] for b in self.blocks() if "C1" in b["text"])
        self.add([{"kind": "requirement", "source_ids": ["C1"], "blocks": [block], "priority": "SHOULD",
                   "statement": "add(a, b) 返回 a 与 b 的和。", "deferred": "只作约束 | 不单独交付"},
                  {"kind": "open", "as": "q", "on": ["R-0001"], "text": "大数怎么办？", "blocking": False},
                  {"kind": "assumption", "covers": "@q", "text": "先不管大数"},
                  {"kind": "decision", "on": ["R-0001"], "channel": "chat", "quote": "整数就行", "text": "只要整数"},
                  {"id": "T-0001", "constrained_by": ["R-0003"], "replan": "负责人只要整数"}])
        self.rescope()
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.approve(verdict="reject")
        self.commit({}, "rejected")
        rejection = self.reviews()[-1]["id"]
        self.assertIn("needs a review", self.ordexa("next")[1])
        page = self.package()
        section = page.split("## Requirements, source text and scenarios")[1].split("\n## ")[0]
        self.assertIn("### R-0001 (C1, MUST, risk normal（默认）)", section)
        self.assertIn("### R-0003 (C1, SHOULD, risk normal（默认）)", section)
        self.assertEqual(section.count("  > MUST C1：add(a, b) 返回 a 与 b 的和。"), 1, "each block printed once")
        self.assertIn("- Block {} (PRD.md:4):".format(block), section)
        self.assertIn("- Block {}: printed under R-0001 above".format(block), section)
        self.assertIn("- D-0001 [chat]：只要整数；原话“整数就行”；适用于 R-0001", section)
        self.assertRegex(section, r"- A-0001[^\n]*: 先不管大数")
        self.assertIn("| SC-0001 | SC_0001 | R-0001 | 两数相加 | 否 | unit | fake（默认） | 1（默认） |", section)
        self.assertIn("- SC-0001: 假如 a=2, b=3；当 调用 add；那么 返回 5", section)
        self.assertIn("(no scenarios of this task)", section.split("### R-0003")[1])
        stored = json.loads((self.root / ".ordexa/local/review/T-0001.json").read_text("utf-8"))
        self.assertTrue(stored["requirements"])
        self.add([{"id": "SC-0001", "then": "返回 5，且不改动参数"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "scenario edited")
        out = self.ordexa("review", "task", "T-0001", "--verdict", "approve", "--channel", "chat", "--by",
                          "fresh-session", "--commit", "HEAD", "--quote", "看过了", "--answers", rejection,
                          expect=1)[1]
        self.assertTrue(out.startswith("I02 T-0001 - the requirements, source text or scenarios changed"), out)
        self.assertIn("$ ordexa next", out)
        before = len(self.reviews())
        self.assertIn(self.follow(out), ("ok", "wait"))
        self.assertIn("返回 5，且不改动参数", self.package())
        self.ordexa("review", "task", "T-0001", "--verdict", "approve", "--channel", "chat", "--by", "fresh-session",
                    "--commit", "HEAD", "--quote", "看过了", "--answers", rejection, expect=0)
        self.assertEqual(len(self.reviews()), before + 1)

    # 2. --quote-file

    def quote_scope(self, rel, expect):
        return self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote-file", rel,
                           expect=expect)[1]

    def test_2_quote_file_records_the_words_byte_for_byte(self):
        self.use("TODO")
        words = "确认：“可以”，\"OK\" 'yes'\n第二行\n\n第四行"
        (self.root / ".ordexa/local").mkdir(parents=True, exist_ok=True)
        (self.root / ".ordexa/local/quote.txt").write_bytes((words + "\n").encode("utf-8"))
        self.quote_scope(".ordexa/local/quote.txt", 0)
        self.assertEqual(self.reviews()[-1]["quote"], words)
        (self.root / ".ordexa/local/bom.txt").write_bytes(b"\xef\xbb\xbf" + (words + "\r\n").encode("utf-8"))
        self.quote_scope(".ordexa/local/bom.txt", 0)
        self.assertEqual(self.reviews()[-1]["quote"], words)
        out = self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "x",
                          "--quote-file", ".ordexa/local/quote.txt", expect=1)[1]
        self.assertTrue(out.startswith("I03"), out)
        for name, data, why in (("latin.txt", b"caf\xe9\n", "not UTF-8"), ("blank.txt", b" \t\n\n", "only whitespace"),
                                ("big.txt", b"a" * (16 * 1024 + 1), "larger than 16 KB")):
            (self.root / ".ordexa/local" / name).write_bytes(data)
            out = self.quote_scope(".ordexa/local/" + name, 1)
            self.assertTrue(out.startswith("I02 --quote-file - --quote-file"), out)
            self.assertIn(why, out)
        self.assertTrue(self.state_line().startswith("State: PLANNED"))

    def test_2_a_quote_file_outside_ordexa_local_is_refused_and_the_hint_works(self):
        self.use("TODO")
        self.write("quote.txt", "确认\n")
        out = self.quote_scope("quote.txt", 1)
        self.assertTrue(out.startswith("I02 --quote-file"), out)
        self.assertIn("move it to .ordexa/local/quote.txt", out)
        self.assertIn("$ ordexa review scope --verdict confirmed --channel chat --quote-file .ordexa/local/quote.txt",
                      out)
        before = len(self.reviews())
        (self.root / ".ordexa/local").mkdir(parents=True, exist_ok=True)
        (self.root / "quote.txt").replace(self.root / ".ordexa/local/quote.txt")
        self.assertIn(self.follow(out), ("ok", "wait"))
        self.assertEqual(len(self.reviews()), before + 1)
        self.assertEqual(self.reviews()[-1]["quote"], "确认")

    def test_2_rework_red_after_a_quote_file_review_is_not_blocked(self):
        self.use("GREEN_OK")
        self.ordexa("submit", "T-0001", expect=0)
        (self.root / ".ordexa/local").mkdir(parents=True, exist_ok=True)
        (self.root / ".ordexa/local/quote.txt").write_text("还要测 1 + 1\n", encoding="utf-8")
        self.ordexa("review", "task", "T-0001", "--verdict", "reject", "--channel", "chat", "--by", "fresh-session",
                    "--commit", "HEAD", "--quote-file", ".ordexa/local/quote.txt", expect=0)
        self.assertEqual(self.reviews()[-1]["quote"], "还要测 1 + 1")
        self.commit({"tests/test_add.py": ADD_TEST + "    assert add(1, 1) == 3\n"}, "rework")
        out = self.ordexa("run", "red", expect=0)[1]
        self.assertNotIn("E12", out)

    # 3. risk_source and O11

    def test_3_risk_source_marks_refusal_reset_and_O11(self):
        self.use("TODO")
        out = self.add([{"id": "R-0001", "risk_source": "owner"}], expect=1)[1]
        self.assertIn("risk_source owner needs the owner's risk: set \"risk\" in the same line", out)
        self.assertIn(self.follow(out), ("ok", "wait"))
        self.add([{"id": "R-0001", "risk": "high", "risk_source": "owner"},
                  {"kind": "decision", "on": ["R-0001"], "channel": "chat", "quote": "加法风险高", "text": "加法高风险"},
                  {"id": "T-0001", "replan": "负责人定为高风险"}])
        self.ordexa("plan", "--scope", expect=0)
        page = (self.root / "plan/SCOPE.md").read_text("utf-8")
        self.assertIn("| MUST | high（负责人定） |", page)
        self.assertIn("风险一栏是 agent 的判断，标“负责人定”的除外", page)
        self.assertIn("- 变化 R-0001：风险：normal → high；风险来源：agent → owner", page)
        self.rescope()
        self.assertIn("- 风险: high（来自 R-0001）（负责人定）", (self.root / "plan/tasks/T-0001.md").read_text("utf-8"))
        self.assertNotIn("O11", self.ordexa("verify")[1])
        self.add([{"id": "R-0002", "priority_source": "owner"}])
        found = [x for x in self.ordexa("verify")[1].splitlines() if x.startswith("O11 ")]
        self.assertEqual(len(found), 1, found)
        self.assertIn("R-0002: priority set by the owner, but no scope decision is on it", found[0])
        self.add([{"id": "R-0001", "risk": "normal"}])
        self.assertEqual(next(r for r in self.ledger("requirement") if r["id"] == "R-0001")["risk_source"], "agent")
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("| MUST | normal |", (self.root / "plan/SCOPE.md").read_text("utf-8"))

    # 4. the hint after an overturn or amend

    def test_4_overturn_lists_the_other_assumptions_and_the_tasks(self):
        self.use("TODO")
        rows = [{"kind": "open", "as": "q", "on": ["R-0001"], "text": "负数怎么办？", "blocking": False},
                {"kind": "open", "as": "star", "on": ["*"], "text": "全局：精度？", "blocking": False},
                {"kind": "assumption", "covers": "@star", "text": "精度不限"}]
        rows += [{"kind": "assumption", "covers": "@q", "text": "假设 {}".format(n)} for n in range(1, 8)]
        self.add(rows)
        ids = sorted(a["id"] for a in self.ledger("item") if a.get("type") == "assumption")
        star, first, others = ids[0], ids[1], ids[2:]
        out = self.add([{"kind": "decision", "overturns": [first], "channel": "chat", "quote": "负数要支持",
                         "text": "负数要支持"}, {"id": "T-0001", "replan": "负数要支持"}])[1]
        self.assertIn("D-0001 changes {}; other assumptions that may be affected:".format(first), out)
        listed = re.findall(r"^  (A-\d+) \(covers Q-0001\)", out, re.M)
        self.assertEqual(listed, others[:5])
        self.assertIn("  and 1 more", out)
        self.assertNotIn(star, out, "an overlap only through \"*\" does not count")
        self.assertIn("before ordexa plan --scope; when you change their wording, add a replan line for T-0001 in "
                      "that same batch; and tell the owner.", out)
        self.assertNotIn("other assumptions", self.add([{"id": others[0], "text": "假设 2（已改）"},
                                                       {"id": "T-0001", "replan": "措辞改了"}])[1])

    # 5. per-pair counterexample results

    def two_tokens(self, src_first=False):
        self.use("TODO")
        self.add([{"kind": "scenario", "requirement": "R-0001", "title": "负数相加", "layer": "unit",
                   "given": "a=-1, b=1", "when": "调用 add", "then": "返回 0"},
                  {"id": "T-0001", "scenarios": ["SC-0001", "SC-0003"]}])
        self.rescope()
        if src_first:
            self.commit({"src/calc/add.py": ADD_SRC}, "src first")
        self.ordexa("begin", "T-0001", expect=0)

    def counterexample(self, name, src):
        here = self.git("rev-parse", "--abbrev-ref", "HEAD").strip()
        self.git("switch", "-q", "-c", name)
        self.commit({"src/calc/add.py": src}, name)
        sha = self.git("rev-parse", "HEAD").strip()
        self.git("switch", "-q", here)
        return sha

    @staticmethod
    def pair_lines(out):
        return [x for x in out.splitlines() if x.startswith("counterexample ")]

    def test_5_truth_table_two_tokens_three_counterexamples(self):
        self.two_tokens()
        self.commit({"tests/test_add.py": TWO.format("", "")}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.commit({"tests/test_add.py": TWO.format("\n    assert add(0, 0) == 0", "\n    assert add(-2, -3) == -5")},
                    "stronger")
        both = self.counterexample("cx-both", "def add(a, b):\n    return {(0, 0): 1, (-2, -3): 0}.get((a, b), a + b)"
                                              "\n")
        one = self.counterexample("cx-one", "def add(a, b):\n    return {(0, 0): 1}.get((a, b), a + b)\n")
        old = self.counterexample("cx-old", "def add(a, b):\n    return a + b + 1\n")
        out = self.ordexa("run", "red", "--against", both, "--against", one, "--against", old, expect=0)[1]
        beats, passed = "new failed ASSERTION, old passed -> counts", "new passed, old - (not run: the new test did " \
            "not fail with ASSERTION) -> does not count: new-passed"
        also = "new failed ASSERTION, old failed -> does not count: old-failed"
        expected = ["counterexample {} {}: {}".format(c[:12], t, w) for c, t, w in (
            (both, "SC_0001", beats), (both, "SC_0003", beats), (one, "SC_0001", beats), (one, "SC_0003", passed),
            (old, "SC_0001", also), (old, "SC_0003", also))]
        self.assertEqual(self.pair_lines(out), expected, out)
        red = [r for r in self.progress() if r["phase"] == "red"][-1]
        self.assertEqual(red["pairs"][3], {"token": "SC_0003", "commit": one, "new": "passed", "class": None,
                                           "old": None, "old_why": "not run: the new test did not fail with ASSERTION",
                                           "counts": False, "reason": "new-passed"})
        self.assertEqual(red["beaten"], {"SC_0001": [both, one], "SC_0003": [both]})
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.assertIn("needs a review", self.ordexa("next")[1])
        page = self.package()
        shown = []
        for commit in (both, one, old):
            part = page.split("## Counterexample {}".format(commit[:12]))[1]
            self.assertTrue(part.startswith("\n\nPer-pair results, L0 自跑（自验证）:\n\n```text\n"), part[:80])
            shown += part.split("```text\n")[1].split("\n```")[0].splitlines()
        self.assertEqual(shown, expected, "the package prints the stored lines, not a recomputation")
        ref = self.git("for-each-ref", "--format=%(refname)", "refs/ordexa/runs/T-0001/").split()[red["seq"] - 1]
        older = {k: v for k, v in json.loads(self.git("cat-file", "blob", ref)).items() if k != "pairs"}
        self.write(".ordexa/local/older.json", json.dumps(older))
        self.git("update-ref", ref, self.git("hash-object", "-w", ".ordexa/local/older.json").strip())
        self.ordexa("next")
        self.assertEqual(self.package().count("```text\nnot recorded (older run)\n```"), 3)

    def test_5_new_test_wrong_class_not_run_and_a_failing_red(self):
        self.two_tokens(src_first=True)
        self.commit({"tests/test_add.py": TWO.replace("assert add(-1, 1) == 0", "assert add(0.1, 0.2) == 0.3")
                     .format("", "")}, "red")
        wrong = self.counterexample("cx-wrong", "def add(a, b):\n    raise RuntimeError('boom')\n")
        new = self.counterexample("cx-new", "def add(a, b):\n    return a - b\n")
        out = self.ordexa("run", "red", "--against", wrong, expect=1)[1]
        lines = self.pair_lines(out)
        self.assertEqual(len(lines), 2, out)
        self.assertRegex(lines[0], r"^counterexample {} SC_0001: new (failed|error) \w+, old - \(new test, no old "
                                   r"version\) -> does not count: wrong-class$".format(wrong[:12]))
        head = "new not run, old - (not run: it already failed on HEAD) -> does not count: not-run"
        self.assertEqual(lines[1], "counterexample {} SC_0003: {}".format(wrong[:12], head))
        self.assertIn("E09", out)
        failed = [r for r in self.progress() if r["phase"] == "red"][-1]
        self.assertFalse(failed["ok"])
        self.assertEqual([pair["reason"] for pair in failed["pairs"]], ["wrong-class", "not-run"])
        out = self.ordexa("run", "red", "--against", wrong, "--against", new, expect=0)[1]
        self.assertEqual(self.pair_lines(out)[2:], [
            "counterexample {} SC_0001: new failed ASSERTION, old - (new test, no old version) -> counts".format(
                new[:12]), "counterexample {} SC_0003: {}".format(new[:12], head)])

    # 6. help budgets

    def test_6_help_texts(self):
        opens, ledger = self.ordexa("help", "open")[1], self.ordexa("help", "ledger")[1]
        self.assertIn('or `risk` with `risk_source: "owner"`', opens)
        self.assertIn("risk_source (agent/owner)", ledger)
        self.assertIn("O11", self.ordexa("help", "verify")[1])
        self.assertIn("--quote-file .ordexa/local/quote.txt", self.ordexa("help", "scope")[1])
        self.assertIn("O11", self.ordexa("help", "O11")[1])


if __name__ == "__main__":
    import unittest
    unittest.main()
