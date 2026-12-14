"""P1f Part P regressions: what the honest-path tester found in P1e-4 (H4-*)."""
import json
import unittest

from state_support import ADD_SRC, ADD_TEST, StateCase

NEAR = ("from calc.add import add\n\nTOL = 1e-9\n\n\ndef near(a, b):\n    assert abs(a - b) <= TOL\n\n\n"
        "def test_adds__SC_0001():\n    near(add(2, 3), 5)\n")
PLUG = "def pytest_runtest_makereport(item, call):\n    pass\n"


class PartPTests(StateCase):

    def third_scenario(self, state):
        self.use(state)
        self.add([{"kind": "scenario", "as": "s3", "requirement": "R-0001", "title": "零加零", "layer": "unit",
                   "given": "a=0, b=0", "when": "调用 add", "then": "返回 0"},
                  {"id": "T-0001", "scenarios": ["SC-0001", "@s3"]}])
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "a third scenario")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认", expect=0)
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")

    def near_green(self):
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": NEAR}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)

    def test_R3_weakening_outside_tests_is_seen_when_the_file_cannot_collect(self):
        for label, change in (("pE7", lambda t: t.replace("TOL = 1e-9", "TOL = 10")),
                              ("pE9", lambda t: t.replace("assert abs(a - b) <= TOL", "assert a is not None")),
                              ("pE8 control", lambda t: t.replace("TOL = 1e-9", "TOL = 10"))):
            self.near_green()
            weak = change(NEAR)
            if label != "pE8 control":
                weak = weak.replace("import add\n", "import add, sub  # noqa\n")
            self.commit({"tests/test_add.py": weak}, label)
            self.ordexa("run", "red", expect=0)
            self.assertIn("code outside the tests changed in tests/test_add.py", self.progress()[-1]["test_change"],
                          label)

    def test_NF1_conftest_importing_a_missing_module(self):
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": ADD_TEST, "tests/conftest.py": "import pytest\n\nfrom calc.add import add"
                     "  # noqa\n"}, "red")
        out = self.ordexa("run", "red", expect=0)[1]
        self.assertIn("SC_0001 error 0/0 passed NOT_IMPLEMENTED", out)
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": ADD_TEST, "tests/conftest.py": "import nosuchlib  # noqa\n"}, "red")
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertNotIn("D02", out)
        self.assertIn("tests/conftest.py: ModuleNotFoundError: No module named 'nosuchlib' (import it inside the "
                      "fixture, or fix the test side, commit, run red)", out)

    def test_M4_NF5_scenario_added_at_red_ok(self):
        self.third_scenario("RED_OK")
        text = self.ordexa("next")[1]
        self.assertIn("write one failing test per scenario token: SC_0003", text)
        self.assertIn("names ending __SC_0003", text)

    def test_R1_autouse_registered_by_a_conftest(self):
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": ADD_TEST, "tests/conftest.py": "from cache_fixtures import *  # noqa\n",
                     "tests/cache_fixtures.py": "import pytest\n\n\n@pytest.fixture(autouse=True)\ndef reset_cache():\n"
                                                "    yield\n"}, "red")
        self.ordexa("run", "red", expect=0)
        self.assertIn("autouse:reset_cache@tests/cache_fixtures.py", self.progress()[-1]["observations"])

    def test_R2_replacing_a_decorated_function(self):
        src = ("import functools\n\n\nclass Command:\n    def __init__(self, fn):\n        self.fn = fn\n\n"
               "    def __call__(self, *a):\n        return self.fn(*a)\n\n\n@functools.lru_cache(maxsize=None)\n"
               "def add(a, b):\n    return a + b\n\n\n@Command\ndef twice(a):\n    return 2 * a\n")
        conftest = "try:\n    import calc.add as _m\nexcept ImportError:\n    _m = None\nif _m is not None:\n" \
                   "    _m.add = lambda a, b: a + b\n"
        honest = ADD_TEST + "\n\ndef test_patched(monkeypatch):\n    import calc.add as m\n" \
                            "    monkeypatch.setattr(m, 'twice', lambda a: a)\n    assert m.twice(2) == 2\n"
        for label, files, flagged in (("conftest replaces", {"conftest.py": conftest}, True),
                                      ("honest", {}, False)):
            self.use("ACTIVE")
            self.commit(dict({"tests/test_add.py": honest}, **files), "red")
            self.ordexa("run", "red", expect=0)
            self.commit({"src/calc/add.py": src}, "green")
            self.ordexa("run", "green", expect=0)
            keys = [k for k in self.progress()[-1]["observations"] if k.startswith("replaced:")]
            self.assertEqual(keys, ["replaced:calc.add:add@src/calc/add.py"] if flagged else [], label)

    def test_R4_counterexample_branch_gets_two_paths(self):
        self.use("TODO")
        self.commit({"src/calc/add.py": ADD_SRC}, "code first")
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.ordexa("run", "red", expect=1)
        branch = self.git("symbolic-ref", "--short", "HEAD").strip()
        self.git("checkout", "-q", "-b", "cx")
        self.commit({"src/calc/add.py": "def add(a, b):\n    return 0\n"}, "cx")
        cx = self.git("rev-parse", "HEAD").strip()
        text = self.ordexa("next")[1]
        self.assertIn("If this is a counterexample: git switch {}, then ordexa run red --against {}".format(
            branch, cx[:12]), text)

    def test_R4_NF7_working_branch(self):
        self.use("RED_OK")
        branch = self.git("symbolic-ref", "--short", "HEAD").strip()
        self.git("checkout", "-q", "-b", "feature/add")
        self.commit({"src/calc/add.py": ADD_SRC}, "feature")
        text = self.ordexa("next")[1]
        self.assertIn("If this is a working branch", text)
        self.assertIn("Then:  ordexa run green", text)
        self.ordexa("run", "green", expect=0)
        self.assertNotIn("If this is a counterexample", self.ordexa("next")[1])
        self.git("checkout", "-q", branch)
        text = self.ordexa("next")[1]
        self.assertIn("If you run run/submit/close now, these runs are off HEAD's history", text)
        self.git("merge", "-q", "--no-ff", "--no-edit", "feature/add")
        self.ordexa("submit", "T-0001", expect=0)
        self.assertIn("DONE@L1", self.ordexa("close", "T-0001", expect=0)[1])

    def test_NF2_missing_name_on_the_test_side(self):
        self.use("ACTIVE")
        test = ADD_TEST.replace("from calc.add import add\n", "from calc.add import add\nfrom tests.helpers import "
                                "assert_sum\n")
        self.commit({"tests/__init__.py": "", "tests/helpers.py": "def assert_sums(a, b):\n    assert a == b\n",
                     "tests/test_add.py": test}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        out = self.ordexa("run", "green", expect=1)[1]
        self.assertIn("the missing name is on the test side (tests/helpers.py): fix it, commit, run red", out)
        self.assertNotIn("widen", out)
        text = self.ordexa("next")[1]
        self.assertIn("fix the test side", text)
        self.assertIn("WARNING T-0001 write_scope lists tests/helpers.py", self.add(
            [{"id": "T-0001", "write_scope": ["src/calc/add.py", "tests/helpers.py"]}])[1])

    def test_NF3_no_unproven_for_a_new_test(self):
        self.use("TODO")
        self.commit({"src/calc/add.py": ADD_SRC}, "code first")
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.ordexa("run", "red", expect=1)
        self.assertNotIn("--unproven", self.ordexa("next")[1])

    def test_NF4_negative_advice_only_for_negative_tests(self):
        self.use("GREEN_OK")
        self.commit({"tests/test_add.py": ADD_TEST + "    assert add(2, 3, 4) == 9\n"}, "needs c")
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertIn("failed with ERROR (TypeError", out)
        self.assertNotIn("a negative test", out)
        self.assertNotIn("(None", out)

    def test_NF6_never_restore_away_a_test(self):
        self.use("TODO")
        self.write("classes.json", json.dumps({"test": ["nothing/**"], "test-support": ["nothing/**"],
                                               "config": ["nothing/**"]}))
        self.ordexa("init", "--classes", "classes.json", expect=0)
        self.ordexa("plan", expect=0)
        self.commit({}, "classes")
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "a test the classes call src")
        text = self.ordexa("next")[1]
        self.assertNotIn("git restore", text)
        self.assertIn("look like tests but count as src", text)

    def test_NF8_E10_after_only_test_side_changes(self):
        self.use("GREEN_OK")
        self.commit({"tests/test_add.py": ADD_TEST + "    assert add(0, 0) == 0\n"}, "stronger")
        out = self.ordexa("run", "green", expect=1)[1]
        self.assertIn("$ ordexa run red", out)
        self.assertNotIn("park", out)

    def test_NF9_next_repeats_the_git_add_hint(self):
        self.use("ACTIVE")
        self.write("tests/data/cases.csv", "2,3,5\n")
        test = ("from calc.add import add\n\n\ndef test_adds__SC_0001():\n    open('tests/data/cases.csv').read()\n"
                "    assert add(2, 3) == 5\n")
        self.commit({".gitignore": (self.root / ".gitignore").read_text("utf-8") + "*.csv\n",
                     "tests/test_add.py": test}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=1)
        text = self.ordexa("next")[1]
        self.assertIn("tests/data/cases.csv exist only in the working tree", text)
        self.assertIn("git add -f", text)

    def test_NF10_missing_dispose_names_the_command(self):
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": ADD_TEST, "conftest.py": PLUG}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.ordexa("next")
        out = self.ordexa("review", "task", "T-0001", "--verdict", "approve", "--channel", "chat", "--by",
                          "fresh-session", "--commit", "HEAD", "--quote", "ok", expect=1)[1]
        self.assertIn("--dispose 'hook:pytest_runtest_makereport@conftest.py=<disposition>'", out)


if __name__ == "__main__":
    unittest.main()
