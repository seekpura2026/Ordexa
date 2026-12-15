"""P2b-1c regressions (PLAN v4.21 §8 "P2b-1c 细则", items 1-3): mixed RED offers, E17 on retired tests in every
order of events, and a scenario retired at GREEN_OK. Steps come from ``next`` and the refusals' paths."""
from build_support import DIV_SRC, DIV_TEST
from state_support import ADD_SRC, ADD_TEST
from test_p2b1 import THEN
from test_p2b1b import P2b1bCase

NEG = "\n\ndef test_neg__SC_0003():\n    assert add(-1, 1) == 0\n"
ZERO = "\n\ndef test_zero__SC_0003():\n    assert add(0, 0) == 0\n"


class MixedCase(P2b1bCase):
    """Item 1: SC_0001 offers only --unproven (its scenario changed, its test did not), SC_0003 only --against (a
    new test that passes on HEAD)."""

    def failed_mixed_red(self):
        self.use("DONE")
        self.reopen_t1([{"kind": "scenario", "requirement": "R-0001", "title": "负数相加", "layer": "unit",
                         "given": "a=-1, b=1", "when": "调用 add", "then": "返回 0"},
                        {"id": "T-0001", "scenarios": ["SC-0001", "SC-0003"]}, {"id": "SC-0001", "then": THEN}],
                       "SC-0003 new, SC-0001 then")
        if "ordexa begin T-0001" in self.ordexa("next")[1]:  # the commit and begin next prints
            self.walk(self.ordexa("next")[1])
        self.commit({"tests/test_add.py": ADD_TEST + NEG}, "test SC-0003")
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertEqual(out.count("E09 "), 2, out)
        here = self.git("rev-parse", "--abbrev-ref", "HEAD").strip()
        self.git("switch", "-q", "-c", "cx")
        self.commit({"src/calc/add.py": "def add(a, b):\n    return abs(a) + b\n"}, "counterexample")
        self.cx = self.git("rev-parse", "HEAD").strip()
        self.git("switch", "-q", here)
        return self.ordexa("next")[1]

    def run_printed(self, text, pick):
        then = next(x for x in text.splitlines() if x.startswith("Then:"))[6:].strip()
        options = then.split(", or ")
        command = (options[0] if pick == "first" else options[-1]).replace("<commit>", self.cx)
        return self.ordexa(*command.split()[1:])[1]


class MixedOffers(MixedCase):
    """Item 1: the tests (the helpers are in MixedCase, so subclasses elsewhere do not run these again)."""

    def test_item1_every_printed_command_covers_every_token(self):
        text = self.failed_mixed_red()
        self.assertIn("Then:  ordexa run red --against <commit> --unproven SC_0001", text)
        self.assertNotIn(", or ", next(x for x in text.splitlines() if x.startswith("Then:")))
        self.assertIn("SC_0003 is a new test that passes on HEAD", text)
        self.assertIn("SC_0001 takes --unproven (its scenario changed but its test did not", text)
        self.assertNotIn("SC_0001 is a changed test", text)

    def test_item1_walk_taking_the_first_option(self):
        text = self.failed_mixed_red()
        self.assertIn("T-0001 RED_OK", self.run_printed(text, "first"))
        self.then()                                                     # run green, as next prints
        self.assertEqual(self.walk(self.ordexa("next")[1]), "ok")       # submit
        self.to_review()

    def test_item1_walk_taking_the_last_option(self):
        text = self.failed_mixed_red()
        self.assertIn("T-0001 RED_OK", self.run_printed(text, "last"))
        self.then()
        self.assertEqual(self.walk(self.ordexa("next")[1]), "ok")
        self.to_review()

    def test_item1_a_changed_test_alone_offers_either_way(self):
        self.use("DONE")
        self.reopen_t1()
        self.commit({"tests/test_add.py": ADD_TEST + "    assert add(1, 1) == 2\n"}, "changed test, passes")
        self.ordexa("run", "red", expect=1)
        then = next(x for x in self.ordexa("next")[1].splitlines() if x.startswith("Then:"))
        self.assertEqual(then, "Then:  ordexa run red --against <commit>, or ordexa run red --unproven SC_0001")
        self.assertIn("T-0001 RED_OK", self.ordexa(*then.split(", or ")[-1].split()[1:])[1])


class RetiredTests(P2b1bCase):
    """Item 2 (E17 on a retired test after another close, or retired before its own close) and item 3 (retired at
    GREEN_OK: submit works)."""

    def setup_three(self, separate=False):
        """T-0001 holds SC-0001 and SC-0003 (tests in tests/test_add.py, or SC-0003's alone in tests/test_zero.py);
        T-0003 is independent."""
        self.use("TODO")
        self.add([{"kind": "scenario", "as": "z", "requirement": "R-0001", "title": "零加零", "layer": "unit",
                   "given": "a=0, b=0", "when": "调用 add", "then": "返回 0"},
                  {"kind": "scenario", "as": "s", "requirement": "R-0001", "title": "减法", "layer": "unit",
                   "given": "a=3, b=1", "when": "调用 sub", "then": "返回 2"},
                  {"id": "T-0001", "scenarios": ["SC-0001", "@z"]},
                  {"kind": "task", "outcome": "减法", "scenarios": ["@s"], "write_scope": ["src/calc/sub.py"]}])
        self.confirm_and_plan()
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST, "tests/test_zero.py": "from calc.add import add" + ZERO}
                    if separate else {"tests/test_add.py": ADD_TEST + ZERO}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)

    def confirm_and_plan(self):
        self.ordexa("plan", "--scope", expect=0)
        self.confirm()
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")

    def retire_sc3(self):
        self.add([{"id": "SC-0003", "withdrawn": True}])
        self.confirm_and_plan()

    def close_t3(self):
        self.ordexa("begin", "T-0003", expect=0)
        self.commit({"tests/test_sub.py": "from calc.sub import sub\n\n\ndef test_sub__SC_0004():\n"
                     "    assert sub(3, 1) == 2\n"}, "red 3")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/sub.py": "def sub(a, b):\n    return a - b\n"}, "green 3")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0003", expect=0)
        self.ordexa("close", "T-0003", expect=0)

    def t2_removes_the_retired_test(self, whole=False):
        self.ordexa("begin", "T-0002", expect=0)
        files = {"tests/test_div.py": DIV_TEST}
        if whole:  # the whole file that held only the retired test (P2b-1d item 3)
            (self.root / "tests/test_zero.py").unlink()
        else:
            files["tests/test_add.py"] = ADD_TEST
        self.commit(files, "red 2, the retired test removed")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green 2")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0002", expect=0)
        text = self.ordexa("next")[1]
        self.assertNotIn("E17", text)
        self.assertIn("needs a review", text)

    def test_item2a_another_close_after_the_retire(self):
        self.setup_three()
        self.ordexa("submit", "T-0001", expect=0)
        self.ordexa("close", "T-0001", expect=0)
        self.retire_sc3()
        self.close_t3()
        self.t2_removes_the_retired_test()

    def test_item2a_the_whole_retired_file_after_another_close(self):
        self.setup_three(separate=True)
        self.ordexa("submit", "T-0001", expect=0)
        self.ordexa("close", "T-0001", expect=0)
        self.retire_sc3()
        self.close_t3()
        self.t2_removes_the_retired_test(whole=True)

    def test_item2b_retired_before_its_own_close_and_item3_submit_at_GREEN_OK(self):
        self.setup_three()
        self.retire_sc3()
        for _ in range(4):  # the replan line next prints, then submit: it works the first time (item 3)
            self.walk(self.ordexa("next")[1])
            if self.state_line().startswith("State: BUILDING") and self.progress()[-1]["phase"] == "l1":
                break
        self.assertEqual([(r["phase"], r["ok"]) for r in self.progress() if r["phase"] == "l1"], [("l1", True)])
        self.assertEqual(self.walk(self.ordexa("next")[1]), "ok")       # close
        self.t2_removes_the_retired_test()

