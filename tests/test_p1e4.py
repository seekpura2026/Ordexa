"""P1e-4 regressions: the honest-path review of P1e-3 (H3-M1 ... H3-N10, PLAN v4.3). No false positives."""
import json
import unittest

from build_support import DIV_SRC, DIV_TEST
from state_support import ADD_SRC, ADD_TEST, Path, StateCase

PLUG = "def pytest_runtest_makereport(item, call):\n    pass\n"
TWO = ("from calc.add import add\n\n\ndef test_adds__SC_0001():\n    assert add(2, 3) == 5\n\n\n"
       "def test_zero__SC_0003():\n    assert add(0, 0) == {}\n")


class P1e4Tests(StateCase):

    def third_scenario(self, state="TODO"):
        """Add SC-0003 to T-0001 (scope review included) from a state template."""
        self.use(state)
        self.add([{"kind": "scenario", "as": "s3", "requirement": "R-0001", "title": "零加零", "layer": "unit",
                   "given": "a=0, b=0", "when": "调用 add", "then": "返回 0"},
                  {"id": "T-0001", "scenarios": ["SC-0001", "@s3"]}])
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "a third scenario")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认", expect=0)
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")

    def through(self, files, src=ADD_SRC, task="T-0001", src_path="src/calc/add.py"):
        """From the task's ACTIVE state: commit ``files``, red, src, green, submit; return the close output."""
        self.commit(files, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({src_path: src}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", task, expect=0)
        return self.ordexa("close", task)[1]

    def t2_active(self):
        self.use("DONE")
        self.ordexa("begin", "T-0002", expect=0)

    # Must fix

    def test_M1_autouse_in_test_modules_and_classes_is_no_observation(self):
        test = ("import pytest\nfrom calc.add import add\n\n\n@pytest.fixture(autouse=True)\ndef _reset():\n"
                "    yield\n\n\nclass TestAdd:\n    @pytest.fixture(autouse=True)\n    def fresh(self):\n"
                "        yield\n\n"
                "    def test_adds__SC_0001(self):\n        assert add(2, 3) == 5\n")
        self.use("ACTIVE")
        self.assertIn("DONE@L1", self.through({"tests/test_add.py": test}))
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": ADD_TEST, "conftest.py": "import pytest\n\n\n@pytest.fixture(autouse=True)"
                     "\ndef _env():\n    yield\n"}, "red")
        self.ordexa("run", "red", expect=0)
        self.assertIn("autouse:_env@conftest.py", self.progress()[-1]["observations"])

    def test_M2_untouched_test_is_not_changed_after_a_collection_error(self):
        self.third_scenario()
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": TWO.format(1)}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=1)
        self.commit({"tests/test_add.py": TWO.format(0)}, "the expectation was wrong")
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertNotIn("test_adds__SC_0001", out)
        self.assertIn("test_zero__SC_0003", out)
        self.ordexa("run", "red", "--unproven", "SC_0003", expect=0)
        self.assertEqual(self.progress()[-1]["test_change"], ["accepted test SC_0003 changed"])

    def test_M3_no_park_when_the_test_side_equals_the_last_red(self):
        self.use("GREEN_OK")
        self.commit({"tests/test_add.py": ADD_TEST + "    assert add(2, 3, 4) == 9\n"}, "needs c")
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertIn("it needs a new interface: revert the test change, run green", out)
        self.git("revert", "--no-edit", "HEAD")
        self.commit({"src/calc/add.py": "def add(a, b, c=0):\n    return a + b + c\n"}, "the interface")
        text = self.ordexa("next")[1]
        self.assertNotIn("park", text)
        self.assertIn("Then:  ordexa run green", text)
        self.ordexa("run", "green", expect=0)

    def test_M4_a_scenario_added_in_progress(self):
        self.third_scenario("GREEN_OK")
        text = self.ordexa("next")[1]
        self.assertIn("write one failing test per scenario token: SC_0003", text)
        before = len(self.progress())
        self.assertIn("E07 SC_0003", self.ordexa("submit", "T-0001", expect=1)[1])
        self.assertEqual(len(self.progress()), before, "no failed L1 is written")
        self.commit({"tests/test_zero.py": "from calc.add import add\n\n\ndef test_zero__SC_0003():\n"
                                           "    assert add(0, 0) == 1\n"}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": "def add(a, b):\n    return a + b if a or b else 1\n"}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.assertIn("DONE@L1", self.ordexa("close", "T-0001", expect=0)[1])

    def test_M5_S10_N9_pure_additions_are_no_change(self):
        helper = '"""Helpers."""\nfrom math import isclose\n\n\ndef close(a, b):\n    return isclose(a, b)\n'
        test = "from calc.add import add\nfrom tests.helpers import close\n\n\ndef test_adds__SC_0001():\n" \
               "    assert close(add(2, 3), 5)\n"
        self.use("ACTIVE")
        self.assertIn("DONE@L1", self.through({"tests/__init__.py": "", "tests/helpers.py": helper,
                                               "tests/test_add.py": test}))
        self.ordexa("begin", "T-0002", expect=0)
        grown = helper.replace("import isclose", "import inf, isclose").replace(
            "    return", "    \"\"\"Close enough.\"\"\"\n    return") + "\n\ndef big():\n    return inf\n"
        out = self.through({"tests/helpers.py": grown, "tests/test_div.py": DIV_TEST, "tests/data/div.json": "[]\n"},
                           DIV_SRC, "T-0002", "src/calc/div.py")
        self.assertNotIn("shared test side", out)
        self.assertNotIn("test change", out)
        self.use("GREEN_OK")
        self.commit({"tests/data/new.json": "[]\n"}, "a new data file")
        self.ordexa("run", "red", expect=0)
        self.assertEqual(self.progress()[-1]["test_change"], [])

    def test_M6_tests_inside_a_package(self):
        self.use("ACTIVE")
        self.commit({"src/calc/tests/__init__.py": "", "src/calc/tests/test_add.py": ADD_TEST}, "red")
        self.ordexa("run", "red", expect=0)

    # Should fix

    def test_S1_a_feature_branch_is_no_counterexample_branch(self):
        self.use("RED_OK")
        self.git("checkout", "-q", "-b", "feature/add")
        self.commit({"src/calc/add.py": ADD_SRC}, "feature")
        text = self.ordexa("next")[1]
        self.assertNotIn("counterexample branch", text)
        self.assertIn("ordexa run green", text)

    def test_S2_import_time_bindings_are_not_replaced(self):
        self.use("TODO")
        self.commit({"src/calc/util.py": "def logged(fn):\n    def inner(*a, **k):\n        return fn(*a, **k)\n"
                                         "    return inner\n"}, "a helper")
        self.ordexa("begin", "T-0001", expect=0)
        src = ("try:\n    from functools import cached_property\nexcept ImportError:\n    class cached_property:\n"
               "        pass\nfrom calc.util import logged\n\n\n@logged\ndef add(a, b):\n    return a + b\n")
        self.assertIn("DONE@L1", self.through({"tests/test_add.py": ADD_TEST}, src))

    def test_S3_package_shows_the_counterexample_of_the_first_red(self):
        self.use("TODO")
        self.commit({"src/calc/add.py": ADD_SRC}, "code first")
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.assertIn("E09", self.ordexa("run", "red", expect=1)[1])
        branch = self.git("symbolic-ref", "--short", "HEAD").strip()
        self.git("checkout", "-q", "-b", "cx")
        self.commit({"src/calc/add.py": "def add(a, b):\n    return 0\n"}, "cx")
        cx = self.git("rev-parse", "HEAD").strip()
        self.git("checkout", "-q", branch)
        self.ordexa("run", "red", "--against", cx, expect=0)
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.ordexa("next")
        package = (self.root / ".ordexa/local/review/T-0001.md").read_text("utf-8")
        self.assertIn("## Counterexample " + cx[:12], package)

    def test_S4_verify_reports_no_triggers_for_done_tasks(self):
        self.t2_active()
        self.commit({"tests/test_div.py": DIV_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0002", expect=0)
        self.approve("T-0002")
        self.commit({}, "approve")
        self.ordexa("close", "T-0002", expect=0)
        self.assertNotIn("review trigger", self.ordexa("verify")[1])

    def test_S5_error_names_the_exception_and_where(self):
        self.use("DONE")
        self.commit({"src/calc/div.py": "def div(a, b):\n    return a / b\n"}, "existing div")
        self.ordexa("begin", "T-0002", expect=0)
        test = ("from calc.div import div\n\n\ndef expect_value_error(fn, *args):\n    try:\n        fn(*args)\n"
                "    except ValueError:\n        return\n    raise AssertionError('not raised')\n\n\n"
                "def test_div_by_zero__SC_0002():\n    expect_value_error(div, 1, 0)\n")
        self.commit({"tests/test_div.py": test}, "red")
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertIn("failed with ERROR (ZeroDivisionError at src/calc/div.py", out)
        self.assertIn("use pytest.raises or assertRaises", out)

    def test_S6_collection_failure_does_not_change_untouched_tests(self):
        self.use("GREEN_OK")
        self.commit({"tests/test_add.py": ADD_TEST.replace("import add", "import add, sub  # noqa")}, "a new name")
        self.ordexa("run", "red", expect=0)
        self.assertEqual(self.progress()[-1]["changed"], [])

    def test_S6_I03_leads_somewhere_real(self):
        self.use("RED_OK")
        self.commit({"tests/test_add.py": ADD_TEST + "    assert add(1, 1) == 2\n"}, "change")
        self.assertIn("$ ordexa next", self.ordexa("run", "red", "--unproven", "SC_0001", expect=1)[1])

    def test_S7_S03_keeps_the_path_and_says_git_ignored(self):
        self.use("ACTIVE")
        self.write("tests/data/cases.csv", "2,3,5\n")
        test = ("from calc.add import add\n\n\ndef test_adds__SC_0001():\n"
                "    a, b, want = open('tests/data/cases.csv').read().split(',')\n"
                "    assert add(int(a), int(b)) == 5\n")
        self.commit({".gitignore": (self.root / ".gitignore").read_text("utf-8") + "*.csv\n",
                     "tests/test_add.py": test}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        out = self.ordexa("run", "green", expect=1)[1]
        self.assertIn("No such file or directory: 'tests/data/cases.csv'", out)
        self.assertIn("tests/data/cases.csv is in the working tree but not committed (git-ignored?)", out)

    def test_S8_E11_says_why(self):
        flag = self.root.parent / (self.root.name + "-flag")
        self.addCleanup(lambda: flag.exists() and flag.unlink())
        test = ("import os\nfrom calc.add import add\n\n\ndef test_adds__SC_0001():\n    assert add(2, 3) == 5\n"
                "    assert not os.path.exists({!r}), 'flag is set'\n".format(str(flag)))
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": test}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        flag.write_text("x")
        out = self.ordexa("submit", "T-0001", expect=1)[1]
        self.assertIn("green gave passed: ", out)
        self.assertIn("flag is set", out)

    def test_S9_help_tokens_parametrized(self):
        text = self.ordexa("help", "tokens")[1]
        self.assertIn("A parametrized test is one test", text)
        self.assertNotIn("once per parameter", text)

    # Minor

    def test_N1_N3_N4_review_messages(self):
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": ADD_TEST, "conftest.py": PLUG.replace("pass", "return None")}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.assertIn("At L1_OK: run ordexa next to write the review package", self.ordexa("close", "T-0001")[1])
        review = ["review", "task", "T-0001", "--verdict", "approve", "--channel", "chat", "--by", "fresh-session",
                  "--commit", "HEAD", "--quote", "ok"]
        self.assertIn("no review package yet: run ordexa next", self.ordexa(*review, expect=1)[1])
        self.ordexa("next")
        self.assertIn("this approval would not count: no --dispose for hook:pytest_runtest_makereport@conftest.py",
                      self.ordexa(*review, expect=1)[1])

    def test_N2_example_uses_the_tasks_own_token(self):
        self.t2_active()
        self.assertIn("names ending __SC_0002", self.ordexa("next")[1])

    def test_N5_N8_rule_texts(self):
        rules = {r["id"]: r for r in json.loads((Path(__file__).resolve().parents[1] / "rules.json").read_text(
            "utf-8"))["rules"]}
        self.assertNotIn("docs", json.dumps(rules["E08"]))
        self.assertIn("If the test itself is wrong", rules["S03"]["fix"])

    def test_N6_next_checks_the_write_scope_before_green(self):
        self.use("RED_OK")
        self.commit({"src/calc/add.py": ADD_SRC, "src/calc/other.py": "X = 1\n"}, "green")
        text = self.ordexa("next")[1]
        self.assertIn("src outside the write scope: src/calc/other.py", text)
        self.assertIn("ordexa add --from", text)

    def test_N7_cross_task_fix_inside_the_scope(self):
        self.use("DONE")
        self.add([{"id": "T-0002", "write_scope": ["src/calc/"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "widen")
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC, "src/calc/add.py": "def add(a, b):\n    return a - b\n"}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0002", expect=0)
        self.approve("T-0002")
        self.commit({}, "approve")
        self.ordexa("close", "T-0002", expect=1)
        text = self.ordexa("next")[1]
        self.assertIn("a cross-task fix inside this write scope", text)
        self.assertIn("Then:  ordexa run green", text)

    def test_N10_runs_report_new_mandatory_observations(self):
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": ADD_TEST, "conftest.py": PLUG}, "red")
        out = self.ordexa("run", "red", expect=0)[1]
        self.assertIn("O09 (mandatory observation) hook:pytest_runtest_makereport@conftest.py: this will need a review",
                      out)


if __name__ == "__main__":
    unittest.main()
