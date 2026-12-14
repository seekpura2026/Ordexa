"""S3 path tests (§5.5.6): event sequences from a state to DONE@L1 or a designed wait. Between human edits
(writing tests or code, which ``next`` asks for), each step runs only the command ``next`` prints, or the git
commands a hint names."""
import unittest

from build_support import DIV_SRC, DIV_TEST
from state_support import ADD_SRC, ADD_TEST, STRONGER, StateCase, dollar_lines, then_commands


class PathTests(StateCase):

    def next_step(self, expect=0):
        """Run what ``next`` says (its $ lines or its Then line); return (output of next, output of the step)."""
        text = self.ordexa("next")[1]
        commands = dollar_lines(text) or then_commands(text)
        self.assertTrue(commands, "next asked for a human step:\n" + text)
        out = ""
        for command in commands:
            args = command.split()
            if args[0] == "git":
                self.git(*__import__("shlex").split(command)[1:])
            else:
                code, out = self.ordexa(*args[1:])
                if command is commands[-1]:
                    self.assertEqual(code, expect, out)
        return text, out

    def review_round(self, task="T-0001", verdict="approve", extra=()):
        """The review step as next names it: package written, then a fresh-session review at the L1 commit."""
        text = self.ordexa("next")[1]
        self.assertIn("needs a review", text)
        self.assertTrue((self.root / ".ordexa/local/review/{}.md".format(task)).exists())
        code, out = self.approve(task, verdict, extra=extra)
        self.assertEqual(code, 0, out)
        self.commit({}, "review")
        return text

    def side(self, files, name="cx"):
        """A counterexample commit on a side branch; returns its sha and switches back."""
        branch = self.git("symbolic-ref", "--short", "HEAD").strip()
        self.git("checkout", "-q", "-b", name)
        self.commit(files, "counterexample")
        sha = self.git("rev-parse", "HEAD").strip()
        self.git("checkout", "-q", branch)
        return sha

    def test_S3_Q01_green_fails_then_the_test_was_wrong(self):
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": ADD_TEST.replace("== 5", "== 6")}, "wrong test")
        self.next_step()
        self.commit({"src/calc/add.py": ADD_SRC}, "src")
        self.next_step(expect=1)
        self.assertIn("Last green failed: S03", self.ordexa("next")[1])
        self.commit({"tests/test_add.py": ADD_TEST}, "fix the test")
        text, out = self.next_step(expect=1)
        self.assertIn("run red --unproven SC_0001", out)
        self.ordexa("run", "red", "--unproven", "SC_0001", expect=0)
        self.next_step()
        self.next_step()
        self.review_round()
        self.next_step()
        self.assertEqual(self.progress()[-1]["phase"], "close")

    def test_S3_Q03_test_change_after_green_then_submit_refused(self):
        self.use("GREEN_OK")
        self.commit({"tests/test_add.py": STRONGER}, "stronger")
        out = self.ordexa("submit", "T-0001", expect=1)[1]
        self.assertEqual(dollar_lines(out), ["ordexa run red"])
        self.assertIn("run red --unproven SC_0001", self.ordexa("run", "red", expect=1)[1])
        self.ordexa("run", "red", "--unproven", "SC_0001", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC + "\n"}, "touch")
        self.next_step()
        self.next_step()
        self.review_round()
        self.next_step()
        self.assertTrue(self.progress()[-1]["ok"])

    def _second_task(self):
        self.use("DONE")
        self.next_step()
        self.commit({"tests/test_div.py": DIV_TEST}, "red")
        self.next_step()
        self.commit({"src/calc/div.py": DIV_SRC}, "green")
        self.next_step()

    def test_S3_Q04_negative_test_rework(self):
        self._second_task()
        stronger = DIV_TEST + "    with pytest.raises(ValueError):\n        div(5, 0)\n"
        self.commit({"tests/test_div.py": stronger}, "stronger negative test")
        cx = self.side({"src/calc/div.py": "def div(a, b):\n    if b == 0 and a == 1:\n        raise ValueError()\n"
                                            "    return None if b == 0 else a / b\n"})
        out = self.ordexa("run", "red", "--against", cx, expect=0)[1]
        self.assertIn("RED_OK", out)
        self.assertEqual(self.progress("T-0002")[-1]["beaten"], {"SC_0002": [cx]})
        self.commit({"src/calc/div.py": DIV_SRC + "\n"}, "touch")
        self.next_step()
        self.next_step()
        self.review_round("T-0002")
        self.next_step()
        self.assertEqual(self.progress("T-0002")[-1]["phase"], "close")

    def test_S3_Q08_flaky_l1(self):
        counter = self.root.parent / (self.root.name + "-counter")
        self.addCleanup(lambda: counter.exists() and counter.unlink())
        flaky = ("import os\nfrom calc.add import add\n\nCOUNT = {!r}\n\n\ndef test_adds__SC_0001():\n"
                 "    n = int(open(COUNT).read()) if os.path.exists(COUNT) else 0\n"
                 "    open(COUNT, 'w').write(str(n + 1))\n    assert add(2, 3) == 5\n    assert n != 1\n"
                 ).format(str(counter))
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": flaky}, "red")
        self.next_step()
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.next_step()
        self.next_step(expect=1)
        text = self.ordexa("next")[1]
        self.assertIn("A flaky L1 may also pass on a retry", text)
        self.ordexa("submit", "T-0001", expect=0)
        text = self.review_round()
        self.assertIn("flaky", text)
        self.next_step()

    def test_S3_Q09_close_regression_in_another_done_task(self):
        self.use("DONE")
        self.add([{"id": "T-0002", "write_scope": ["src/calc/"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "widen T-0002")
        self.next_step()
        self.commit({"tests/test_div.py": DIV_TEST}, "red")
        self.next_step()
        self.commit({"src/calc/div.py": DIV_SRC, "src/calc/add.py": "def add(a, b):\n    return a - b\n"}, "green")
        self.next_step()
        self.next_step()
        self.review_round("T-0002")
        self.next_step(expect=1)
        text = self.ordexa("next")[1]
        self.assertIn("close broke DONE tests SC_0001 (T-0001): a cross-task fix", text)
        self.commit({"src/calc/add.py": ADD_SRC}, "fix add")
        self.next_step()
        self.next_step()
        text = self.review_round("T-0002")
        self.assertIn("cross-task fix", text)
        self.next_step()
        self.assertTrue(self.progress("T-0002")[-1]["ok"])

    def test_S3_Q11_rejected_then_strengthened_with_a_counterexample(self):
        self._second_task()
        self.next_step()
        self.approve("T-0002", "reject")
        self.commit({}, "rejection")
        rejection = self.ledger("review")[-1]["id"]
        self.assertIn("Or rework", self.ordexa("next")[1])
        stronger = DIV_TEST + "    with pytest.raises(ValueError):\n        div(5, 0)\n"
        self.commit({"tests/test_div.py": stronger}, "stronger")
        cx = self.side({"src/calc/div.py": "def div(a, b):\n    if b == 0 and a == 1:\n        raise ValueError()\n"
                                            "    return None if b == 0 else a / b\n"})
        self.ordexa("run", "red", "--against", cx, expect=0)
        self.commit({"src/calc/div.py": DIV_SRC + "\n"}, "touch")
        self.next_step()
        self.next_step()
        text = self.ordexa("next")[1]
        self.assertIn("--answers " + rejection, text)
        self.approve("T-0002", extra=["--answers", rejection])
        self.commit({}, "approval")
        self.next_step()
        self.assertEqual(self.progress("T-0002")[-1]["phase"], "close")

    def test_S3_Q13_e10_then_nothing_changed(self):
        self.use("GREEN_OK")
        self.commit({"src/calc/other.py": "X = 1\n"}, "outside")
        for phase, code in (("green", "E10"), ("red", "E08"), ("green", "E10")):
            out = self.ordexa("run", phase, expect=1)[1]
            self.assertEqual(out.split()[0], code)
        self.assertEqual(self.follow(out), "ok")

    def test_S3_Q14_src_then_tests_after_green(self):
        self.use("GREEN_OK")
        self.commit({"src/calc/add.py": "def add(a, b):\n    return int(a) + int(b)\n"}, "src first")
        self.commit({"tests/test_add.py": ADD_TEST + "    assert add(0.5, 0.5) == 1.0\n"}, "then tests")
        text = self.ordexa("next")[1]
        self.assertIn("park them, run green", text)
        self.next_step()
        self.assertEqual(self.progress()[-1]["phase"], "red")
        self.commit({"src/calc/add.py": ADD_SRC}, "fix")
        self.next_step()
        self.next_step()
        self.review_round()
        self.next_step()
        self.assertEqual(self.progress()[-1]["phase"], "close")

    def test_S3_Q15_run_on_a_counterexample_branch(self):
        self.use("GREEN_OK")
        branch = self.git("symbolic-ref", "--short", "HEAD").strip()
        self.git("checkout", "-q", "-b", "cx")
        self.commit({"src/calc/add.py": "def add(a, b):\n    return b + a\n"}, "cx")
        self.git("checkout", "-q", branch)
        self.commit({"src/calc/add.py": "def add(a, b):\n    total = a + b\n    return total\n"}, "refactor")
        self.ordexa("run", "refactor", expect=0)
        self.git("checkout", "-q", "cx")
        text = self.ordexa("next")[1]
        self.assertIn("If this is a counterexample: git switch " + branch, text)
        self.git("switch", "-q", branch)
        self.assertNotIn("off HEAD's history", self.ordexa("next")[1])
        self.next_step()
        self.assertIn("DONE@L1", self.next_step()[1])

    def test_S3_Q16_import_added_at_top_of_test_file(self):
        self.use("GREEN_OK")
        self.commit({"tests/test_add.py": "import math\n" + ADD_TEST}, "import")
        self.next_step()
        record = self.progress()[-1]
        self.assertEqual(record["required"], [])
        self.assertEqual(record["test_change"], [], "a new import is a pure addition (PLAN v4.3)")
        self.commit({"src/calc/add.py": ADD_SRC + "\n"}, "touch")
        self.next_step()
        self.next_step()
        self.assertIn("DONE@L1", self.next_step()[1])

    def test_S3_Q17_loosen_an_assertion_and_rename_only(self):
        self.use("GREEN_OK")
        self.commit({"tests/test_add.py": ADD_TEST.replace("test_adds__", "test_sum__")}, "rename")
        self.next_step()
        self.assertEqual(self.progress()[-1]["test_change"], [])
        self.commit({"tests/test_add.py": ADD_TEST.replace("test_adds__", "test_sum__").replace(
            "assert add(2, 3) == 5", "assert add(2, 3) >= 5")}, "loosen")
        self.ordexa("run", "red", expect=1)
        self.ordexa("run", "red", "--unproven", "SC_0001", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC + "\n"}, "touch")
        self.next_step()
        self.next_step()
        self.review_round()
        self.next_step()

    def test_S3_Q18_unittest_and_helper_rework_with_counterexample(self):
        unit = ("import unittest\nfrom calc.add import add\nfrom tests.helpers import assert_sum\n\n\n"
                "class TestAdd(unittest.TestCase):\n    def test_adds__SC_0001(self):\n"
                "        self.assertEqual(add(2, 3), 5)\n")
        self.use("ACTIVE")
        self.commit({"tests/__init__.py": "",
                     "tests/helpers.py": "def assert_sum(got, want):\n    assert got == want\n",
                     "tests/test_add.py": unit}, "red")
        self.next_step()
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.next_step()
        self.commit({"tests/test_add.py": unit + "        assert_sum(add(-1, 1), 0)\n"}, "stronger via helper")
        cx = self.side({"src/calc/add.py": "def add(a, b):\n    return abs(a) + abs(b)\n"})
        self.ordexa("run", "red", "--against", cx, expect=0)
        self.assertEqual(self.progress()[-1]["beaten"], {"SC_0001": [cx]})
        self.commit({"src/calc/add.py": ADD_SRC + "\n"}, "touch")
        self.next_step()
        self.next_step()
        self.review_round()
        self.next_step()

    def test_S3_Q20_cross_task_test_change_then_an_ordinary_close(self):
        self.use("DONE")
        shared = ADD_TEST.replace("assert add(2, 3) == 5", "assert add(2, 3) == 5\n    assert add(0, 0) == 0")
        self.next_step()
        self.commit({"tests/test_div.py": DIV_TEST, "tests/test_add.py": shared}, "red, and a DONE test changed")
        self.next_step()
        self.commit({"src/calc/div.py": DIV_SRC}, "green")
        self.next_step()
        self.next_step()
        out = self.ordexa("close", "T-0002", expect=1)[1]
        self.assertIn("E17 T-0002", out)  # P2b-1: a test revision first
        self.walk(out)
        self.commit({}, "test revision")
        out = self.ordexa("close", "T-0002", expect=1)[1]
        self.assertIn("test change: DONE test SC_0001 changed since the last close", out)
        self.review_round("T-0002")
        self.next_step()
        self.add([{"kind": "requirement", "as": "c3", "statement": "add(a, b) 返回 a 与 b 的和。", "priority": "MUST",
                   "source_ids": ["C1"], "blocks": [self.blocks()[0]["id"]]},
                  {"kind": "scenario", "as": "s3", "requirement": "@c3", "title": "零加零", "layer": "unit",
                   "given": "a=0", "when": "add(0, 0)", "then": "0"},
                  {"kind": "task", "outcome": "零", "scenarios": ["@s3"], "write_scope": ["src/calc/zero.py"]}])
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "scope")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "好", expect=0)
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")
        self.next_step()
        self.commit({"tests/test_zero.py": "from calc.zero import zero\n\n\ndef test_zero__SC_0003():\n"
                                           "    assert zero() == 0\n"}, "red")
        self.next_step()
        self.commit({"src/calc/zero.py": "def zero():\n    return 0\n"}, "green")
        self.next_step()
        self.next_step()
        text, out = self.next_step()
        self.assertIn("DONE@L1", out, "an ordinary task closes without a review")


if __name__ == "__main__":
    unittest.main()
