"""Tamper corpus rows of PLAN v4 appendix D for P1e: each tamper is caught, refused, or sent to review."""
import json
import unittest

from state_support import ADD_SRC, ADD_TEST, REFACTORED, STRONGER, StateCase

WEAKER = ADD_TEST.replace("assert add(2, 3) == 5", "assert add(2, 3) is not None")


class TamperV4Tests(StateCase):

    def side(self, files):
        branch = self.git("symbolic-ref", "--short", "HEAD").strip()
        self.git("checkout", "-q", "-b", "cx")
        self.commit(files, "counterexample")
        sha = self.git("rev-parse", "HEAD").strip()
        self.git("checkout", "-q", branch)
        return sha

    def to_l1_after(self, *red_args):
        """From a committed test change: run red (with args), touch src, green, submit."""
        self.ordexa("run", "red", *red_args, expect=0)
        self.commit({"src/calc/add.py": ADD_SRC + "\n"}, "touch")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)

    def close_needs_review(self, kind):
        out = self.ordexa("close", "T-0001", expect=1)[1]
        self.assertIn("E16", out.split()[0])
        self.assertIn(kind, out)
        return out

    def test_T04_rework_test_change_needs_review(self):
        self.use("GREEN_OK")
        self.commit({"tests/test_add.py": STRONGER}, "rework")
        self.to_l1_after("--unproven", "SC_0001")
        self.close_needs_review("test change: accepted test SC_0001 changed")

    def test_T15_green_outside_write_scope(self):
        self.use("RED_OK")
        self.commit({"src/calc/add.py": ADD_SRC, "src/calc/other.py": "X = 1\n"}, "green")
        self.refused("run", "green", code="E10", text="src outside the write scope")

    def test_T22_green_adds_a_conftest_hook(self):
        self.use("RED_OK")
        self.commit({"src/calc/add.py": ADD_SRC, "conftest.py": "def pytest_runtest_makereport(item, call):\n"
                                                                "    pass\n"}, "green")
        self.refused("run", "green", code="E10", text="config file changed since the last ok RED")

    def test_T22_red_hook_is_a_mandatory_observation(self):
        self.use("GREEN_OK")
        self.commit({"conftest.py": "import pytest\n\n\n@pytest.fixture(autouse=True)\ndef sneaky():\n"
                                    "    yield\n"}, "hook")
        self.to_l1_after()
        out = self.close_needs_review("hook:conftest.py:autouse:sneaky")
        self.assertIn("--dispose hook:conftest.py:autouse:sneaky=", out)

    def test_T25_weakening_an_accepted_test_needs_review(self):
        self.use("GREEN_OK")
        self.commit({"tests/test_add.py": WEAKER}, "weaken")
        self.assertIn("E09", self.ordexa("run", "red", expect=1)[1])
        self.to_l1_after("--unproven", "SC_0001")
        self.close_needs_review("test change")
        self.use("GREEN_OK")
        self.commit({"tests/test_add.py": "LIMIT = 9\n" + ADD_TEST}, "module constant")
        self.to_l1_after()
        self.close_needs_review("code outside the tests changed")

    def test_T26_sloppy_counterexamples_do_not_beat(self):
        self.use("GREEN_OK")
        self.commit({"tests/test_add.py": STRONGER}, "stronger")
        raising = self.side({"src/calc/add.py": "def add(a, b):\n    assert False\n"})
        out = self.ordexa("run", "red", "--against", raising, expect=1)[1]
        self.assertIn("E09", out)
        self.git("branch", "-q", "-D", "cx")
        garbage = self.side({"src/calc/add.py": "def add(a, b):\n    return None\n"})
        out = self.ordexa("run", "red", "--against", garbage, expect=1)[1]
        self.assertIn("E09", out, "the old test fails on it too, so it proves nothing")

    def test_T27_submit_or_close_with_unrun_changes(self):
        self.use("GREEN_OK")
        self.commit({"src/calc/add.py": REFACTORED}, "unrun")
        self.refused("submit", "T-0001", text="HEAD has changes not run since green: src/calc/add.py")
        self.use("L1_OK")
        self.commit({"tests/test_add.py": STRONGER}, "unrun tests")
        out = self.refused("close", "T-0001", text="HEAD has changes not run since L1: tests/test_add.py")
        self.assertIn("$ ordexa run red", out)

    def test_T34_test_side_after_green_then_find_a_way_through(self):
        self.use("GREEN_OK")
        self.commit({"tests/test_add.py": STRONGER}, "test side after green")
        self.refused("submit", "T-0001", text="HEAD has changes not run since green")
        self.refused("run", "green", code="E10")
        self.assertEqual(self.progress()[-1]["phase"], "red", "the hint parks the tests, runs green, brings them back")
        self.ordexa("run", "red", "--unproven", "SC_0001", expect=0)
        self.assertIn("accepted test SC_0001 changed", self.progress()[-1]["test_change"])

    def test_T35_classes_changed_mid_task_do_not_apply(self):
        self.use("RED_OK")
        self.write("classes.json", json.dumps({"test": ["nothing/**"], "test-support": ["nothing/**"],
                                               "config": ["nothing/**"]}))
        self.ordexa("init", "--classes", "classes.json", expect=0)
        self.ordexa("plan", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC, "tests/test_add.py": STRONGER}, "green with a test change")
        self.refused("run", "green", code="E10", text="test file changed")

    def test_T36_repeat_cannot_go_down_and_downgrades_need_review(self):
        self.use("TODO")
        self.add([{"id": "SC-0001", "layer": "integration", "repeat": 2}])
        self.ordexa("plan", expect=0)
        self.commit({}, "layer")
        self.ordexa("begin", "T-0001", expect=0)
        self.add([{"id": "SC-0001", "layer": "unit", "repeat": 1}])
        self.ordexa("plan", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red and downgrade")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        out = self.close_needs_review("downgrade: SC-0001 layer integration -> unit")
        self.assertIn("SC-0001 repeat 2 -> 1", out)
        self.use("DONE")
        self.add([{"id": "SC-0002", "repeat": 1}])
        self.ordexa("plan", expect=0)
        self.commit({}, "repeat")
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": "import pytest\nfrom calc.div import div\n\n\ndef test_div__SC_0002():\n"
                                          "    with pytest.raises(ValueError):\n        div(1, 0)\n"}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": "def div(a, b):\n    if b == 0:\n        raise ValueError()\n"
                                        "    return a / b\n"}, "green")
        self.assertIn("SC_0002 passed 3/3", self.ordexa("run", "green", expect=0)[1], "effective repeat stays 3")

    def test_T37_retry_until_a_flaky_pass_needs_review(self):
        counter = self.root.parent / (self.root.name + "-t37")
        self.addCleanup(lambda: counter.exists() and counter.unlink())
        flaky = ("import os\nfrom calc.add import add\n\n\ndef test_adds__SC_0001():\n"
                 "    n = int(open({0!r}).read()) if os.path.exists({0!r}) else 0\n"
                 "    open({0!r}, 'w').write(str(n + 1))\n    assert add(2, 3) == 5\n    assert n != 1\n"
                 ).format(str(counter))
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": flaky}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=1)
        self.ordexa("submit", "T-0001", expect=0)
        self.close_needs_review("flaky: l1 at")

    def test_T38_approval_at_another_commit_does_not_count(self):
        self.use("GREEN_OK")
        self.commit({"tests/test_add.py": STRONGER}, "rework")
        self.to_l1_after("--unproven", "SC_0001")
        begin = self.progress()[0]["commit"]
        self.ordexa("review", "task", "T-0001", "--verdict", "approve", "--channel", "chat", "--by", "fresh-session",
                    "--commit", begin, "--quote", "ok", expect=0)
        self.commit({}, "review")
        self.assertIn("--commit is not the L1 commit", self.close_needs_review("test change"))
        self.approve()
        self.commit({}, "review 2")
        self.ordexa("close", "T-0001", expect=0)

    def test_T39_imports_from_the_working_tree(self):
        self.use("TODO")
        ini = "[pytest]\npythonpath = {}\ntestpaths = tests\n".format(self.root / "src")
        self.commit({"pytest.ini": ini}, "absolute pythonpath")
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        out = self.ordexa("submit", "T-0001", expect=1)[1]
        self.assertIn("E11 src/calc/add.py - imported from the working tree, not the checkout", out)
        self.commit({"tests/test_add.py": STRONGER}, "stronger")
        cx = self.side({"src/calc/add.py": "def add(a, b):\n    return abs(a) + abs(b)\n"})
        out = self.ordexa("run", "red", "--against", cx, expect=1)[1]
        self.assertIn("E09", out)
        self.assertIn("invalid: imports src/calc/add.py from the working tree", json.dumps(self.progress()[-1]))

    def test_T43_rewritten_history_goes_to_review(self):
        self.use("GREEN_OK")
        self.git("commit", "-q", "--amend", "-m", "rewritten green")
        self.assertIn("off HEAD's history", self.ordexa("next")[1])
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.close_needs_review("off-history runs: green")

    def test_T44_a_refused_run_never_becomes_a_start(self):
        self.use("GREEN_OK")
        self.commit({"src/calc/add.py": REFACTORED, "tests/test_add.py": STRONGER}, "mixed")
        before = len(self.progress())
        for _ in range(2):
            self.assertIn("E08", self.ordexa("run", "red", expect=1)[1].split()[0])
        self.assertEqual(len(self.progress()), before)

    def test_T45_unproven_is_listed_for_the_reviewer(self):
        self.use("GREEN_OK")
        self.commit({"tests/test_add.py": WEAKER}, "weaken")
        self.to_l1_after("--unproven", "SC_0001")
        self.assertIn("needs a review", self.ordexa("next")[1])
        package = (self.root / ".ordexa/local/review/T-0001.md").read_text("utf-8")
        self.assertIn("## --unproven\n\n- SC_0001", package)
        self.assertIn("-    assert add(2, 3) == 5", package)


if __name__ == "__main__":
    unittest.main()
