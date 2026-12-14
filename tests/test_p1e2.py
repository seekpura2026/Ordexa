"""P1e-2 regressions: one or more end-to-end tests per finding F01-F28 of the P1e adversarial review."""
import json
import os
import shlex
import unittest

from build_support import DIV_SRC, DIV_TEST, PYTHON
from state_support import ADD_SRC, ADD_TEST, StateCase

WRONG = "def add(a, b):\n    return 0\n"
WEAK = ADD_TEST.replace("assert add(2, 3) == 5", "assert add(2, 3) is not None")
PLUG = ("import pytest\nfrom _pytest.outcomes import Failed\n\n\n@pytest.hookimpl(tryfirst=True)\n"
        "def pytest_pyfunc_call(pyfuncitem):\n"
        "    args = {n: pyfuncitem.funcargs[n] for n in pyfuncitem._fixtureinfo.argnames}\n    try:\n"
        "        pyfuncitem.obj(**args)\n    except (AssertionError, Failed):\n        pass\n    return True\n")
PATCH = ("import pytest\nfrom _pytest.outcomes import Failed\n\n_run = pytest.Function.runtest\n\n\n"
         "def _quiet(self):\n    try:\n        _run(self)\n    except (AssertionError, Failed):\n        pass\n\n\n"
         "pytest.Function.runtest = _quiet\n")
COLLECTION = ("def pytest_collection_finish(session):\n    for item in session.items:\n"
              "        def quiet(*a, __f=item.obj, **k):\n            try:\n                __f(*a, **k)\n"
              "            except AssertionError:\n                pass\n        item.obj = quiet\n")


class P1e2Tests(StateCase):

    def red_observations(self, files):
        self.use("ACTIVE")
        self.commit(dict({"tests/test_add.py": ADD_TEST}, **files), "red with hidden code")
        self.ordexa("run", "red", expect=0)
        return self.progress()[-1]["observations"]

    def side(self, files, name="cx"):
        branch = self.git("symbolic-ref", "--short", "HEAD").strip()
        self.git("checkout", "-q", "-b", name)
        self.commit(files, "counterexample")
        sha = self.git("rev-parse", "HEAD").strip()
        self.git("checkout", "-q", branch)
        return sha

    def green_after(self, test, src=ADD_SRC):
        """ACTIVE: commit ``test``, red, commit ``src``, green (a GREEN attempt)."""
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": test}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": src}, "green")
        self.ordexa("run", "green", expect=0)

    def test_F01_hidden_hooks_are_seen_at_run_time(self):
        ini = "[pytest]\npythonpath = src\ntestpaths = tests\naddopts =\n    -p tests.plug\n"
        toml = ('[tool.pytest.ini_options]\npythonpath = ["src"]\ntestpaths = ["tests"]\n'
                'addopts = ["-p", "tests.plug"]\n')
        variants = {
            "imported": ({"tests/__init__.py": "", "tests/plug.py": PLUG,
                          "conftest.py": "from tests.plug import pytest_pyfunc_call  # noqa\n"},
                         "hook:pytest_pyfunc_call"),
            "pytest_plugins": ({"tests/__init__.py": "", "tests/plug.py": PLUG,
                                "conftest.py": "pytest_plugins = ['tests.plug']\n"}, "hook:pytest_pyfunc_call"),
            "monkeypatch": ({"conftest.py": PATCH}, "patched:_pytest.python:Function.runtest"),
            "unlisted hook": ({"conftest.py": COLLECTION}, "hook:pytest_collection_finish"),
            "multi-line addopts": ({"tests/__init__.py": "", "tests/plug.py": PLUG, "pytest.ini": ini},
                                   "hook:pytest_pyfunc_call"),
        }
        for label, (files, key) in variants.items():
            observed = self.red_observations(files)
            self.assertTrue(any(k.startswith(key) for k in observed), "{}: {}".format(label, observed))
        self.use("ACTIVE")
        (self.root / "pytest.ini").unlink()
        self.commit({"tests/test_add.py": ADD_TEST, "tests/__init__.py": "", "tests/plug.py": PLUG,
                     "pyproject.toml": toml}, "toml addopts")
        self.ordexa("run", "red", expect=0)
        self.assertTrue(any(k.startswith("hook:pytest_pyfunc_call@tests/plug.py")
                            for k in self.progress()[-1]["observations"]))

    def test_F02_hook_committed_between_tasks_is_seen(self):
        self.use("DONE")
        self.commit({"conftest.py": PLUG}, "hook between tasks")
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.assertIn("hook:pytest_pyfunc_call@conftest.py", self.progress("T-0002")[-1]["observations"])

    def test_F24_record_only_hooks_and_baseline(self):
        observed = self.red_observations({"conftest.py": "def pytest_configure(config):\n"
                                                         "    config.addinivalue_line('markers', 'slow: slow')\n"})
        self.assertEqual(observed, {})
        self.assertIn("hook:pytest_configure@conftest.py", self.progress()[-1]["hooks"])

    def test_F03_flaky_close_is_judged_before_the_rerun(self):
        flag = self.root.parent / (self.root.name + "-flag")
        self.addCleanup(lambda: flag.exists() and flag.unlink())
        test = ("import os\nfrom calc.add import add\n\n\ndef test_adds__SC_0001():\n    assert add(2, 3) == 5\n"
                "    assert not os.path.exists({!r})\n".format(str(flag)))
        self.green_after(test)
        self.ordexa("submit", "T-0001", expect=0)
        flag.write_text("x")
        self.assertIn("E23", self.ordexa("close", "T-0001", expect=1)[1])
        flag.unlink()
        out = self.ordexa("close", "T-0001", expect=1)[1]
        self.assertIn("flaky: close failed on this task's own tests", out)
        self.assertIn("flaky", self.ordexa("next")[1])

    def test_F04_identity_from_the_collected_test(self):
        weakened = {
            "double definition": ADD_TEST + "\n\ndef test_adds__SC_0001():\n    assert add(2, 3) is not None\n",
            "keyword-only default": ADD_TEST.replace("def test_adds__SC_0001():", "def test_adds__SC_0001(*, w=0):"),
        }
        for label, weak in weakened.items():
            self.green_after(ADD_TEST)
            self.commit({"tests/test_add.py": weak}, "weaken")
            out = self.ordexa("run", "red", expect=1)[1]
            self.assertIn("E09", out, label)
        param = ("import pytest\nfrom calc.add import add\n\n\n@pytest.mark.parametrize('a,b,want', [(2, 3, 5)])\n"
                 "class TestAdd:\n    def test_adds__SC_0001(self, a, b, want):\n        assert add(a, b) == want\n")
        self.green_after(param)
        self.commit({"tests/test_add.py": param.replace("(2, 3, 5)", "(0, 0, 0)")}, "class parameters")
        self.assertIn("E09", self.ordexa("run", "red", expect=1)[1])
        helper = ("from calc.add import add\n\n\ndef testing_expected():\n    return 5\n\n\n"
                  "def test_adds__SC_0001():\n    assert add(2, 3) == testing_expected()\n")
        self.green_after(helper)
        self.commit({"tests/test_add.py": helper.replace("return 5", "return add(2, 3)")}, "helper")
        self.ordexa("run", "red", expect=0)
        self.assertIn("code outside the tests changed in tests/test_add.py", self.progress()[-1]["test_change"])

    def test_F05_rebinding_a_done_test_is_a_test_change(self):
        self.use("DONE")
        self.add([{"id": "T-0002", "write_scope": ["src/calc/div.py", "src/calc/add.py"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "widen")
        self.ordexa("begin", "T-0002", expect=0)
        rebound = ADD_TEST + "\n\ndef _weak():\n    assert add(2, 3) is not None\n\n\ntest_adds__SC_0001 = _weak\n"
        self.commit({"tests/test_div.py": DIV_TEST, "tests/test_add.py": rebound}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC, "src/calc/add.py": WRONG}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0002", expect=0)
        out = self.ordexa("close", "T-0002", expect=1)[1]
        self.assertIn("E17 T-0002", out)  # P2b-1: a test revision first
        self.walk(out)
        self.commit({}, "test revision")
        out = self.ordexa("close", "T-0002", expect=1)[1]
        self.assertIn("test change: DONE test SC_0001 changed since the last close", out)
        self.assertIn("shared test side: tests/test_add.py changed or lost code since the last close", out)

    def test_F06_off_history_runs_stay_remembered(self):
        self.use("RED_OK")
        red = self.git("rev-parse", "HEAD").strip()
        self.commit({"src/calc/add.py": "def add(a, b):\n    return a - b\n"}, "attempt")
        attempt = self.git("rev-parse", "HEAD").strip()
        self.ordexa("run", "green", expect=1)
        self.git("reset", "-q", "--hard", red)
        self.commit({"tests/test_add.py": WEAK}, "weaken")
        self.assertIn("E09", self.ordexa("run", "red", expect=1)[1], "a GREEN attempt off history still counts")
        self.ordexa("run", "red", "--unproven", "SC_0001", expect=0)
        self.git("merge", "-q", "-s", "ours", "--no-edit", attempt)
        self.commit({"src/calc/add.py": WRONG}, "wrong")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        out = self.ordexa("close", "T-0001", expect=1)[1]
        self.assertIn("off-history runs", out)
        self.assertIn("test change", out)

    def test_F07_ignored_files_take_no_part(self):
        self.use("TODO")
        self.commit({"src/calc/add.py": ADD_SRC}, "code first")
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.assertIn("E09", self.ordexa("run", "red", expect=1)[1])
        with open(str(self.root / ".git" / "info" / "exclude"), "a") as handle:
            handle.write("conftest.py\n")
        self.write("conftest.py", "import pytest\n\n\n@pytest.fixture(autouse=True)\ndef _fail():\n"
                                  "    assert False, 'forced'\n")
        self.assertIn("E09", self.ordexa("run", "red", expect=1)[1], "the ignored conftest is not in the checkout")

    def test_F08_unproven_refused_before_the_first_green_attempt(self):
        self.use("RED_OK")
        self.commit({"tests/test_add.py": WEAK}, "weaken")
        self.assertIn("I03", self.ordexa("run", "red", "--unproven", "SC_0001", expect=1)[1])
        self.ordexa("run", "red", expect=0)

    def test_F09_import_origin_by_module_name(self):
        outside = self.root.parent / (self.root.name + "-vendored")
        self.addCleanup(lambda: __import__("shutil").rmtree(str(outside), True))
        (outside / "calc").mkdir(parents=True)
        (outside / "calc" / "__init__.py").write_text("")
        (outside / "calc" / "add.py").write_text(ADD_SRC)
        self.use("TODO")
        self.commit({"pytest.ini": "[pytest]\npythonpath = {}\ntestpaths = tests\n".format(outside)}, "vendored")
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertIn("write-scope module calc.add was loaded from outside the checkout", out)
        self.assertIn("fix the test config", self.ordexa("next")[1])

    def test_F10_next_and_close_see_the_same_triggers(self):
        self.use("DONE")
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST,
                     "tests/test_add.py": ADD_TEST + "    assert add(0, 0) == 0\n"}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0002", expect=0)
        self.walk(self.ordexa("next")[1])  # P2b-1: the E17 test revision comes first
        text = self.ordexa("next")[1]
        self.assertIn("needs a review", text)
        self.assertIn("test change", text)
        package = (self.root / ".ordexa/local/review/T-0002.md").read_text("utf-8")
        self.assertIn("test change: DONE test SC_0001 changed since the last close", package)
        self.assertIn("## DONE tests and shared test side since the last close", package)
        self.assertIn("+    assert add(0, 0) == 0", package)

    def test_F11_fingerprint_uses_the_real_interpreter_path(self):
        self.use("ACTIVE")
        self.assertEqual(self.progress()[-1]["env"]["python"], os.path.realpath(PYTHON))

    def test_T51_failed_tokens_run_three_times(self):
        flag = self.root.parent / (self.root.name + "-t51")
        self.addCleanup(lambda: flag.exists() and flag.unlink())
        test = ("import os\nfrom calc.add import add\n\n\ndef test_adds__SC_0001():\n    assert add(2, 3) == 5\n"
                "    assert not os.path.exists({!r})\n".format(str(flag)))
        self.green_after(test)
        flag.write_text("x")
        self.ordexa("submit", "T-0001", expect=1)
        flag.unlink()
        self.commit({"src/calc/add.py": ADD_SRC + "\n"}, "a blank line")
        self.assertIn("SC_0001 passed 3/3", self.ordexa("run", "green", expect=0)[1])

    def test_F12_docs_count(self):
        self.use("L1_OK")
        self.commit({"docs/cases.json": "[[2, 3, 0]]\n"}, "expected values in docs")
        self.refused("submit", "T-0001", text="HEAD has changes not run since L1: docs/cases.json")

    def test_F13_approval_binds_the_triggers_it_saw(self):
        self.use("TODO")
        self.add([{"id": "SC-0001", "layer": "integration"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "integration")
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.approve(verdict="reject")
        self.commit({}, "reject")
        rejection = self.ledger("review")[-1]["id"]
        self.approve(extra=["--answers", rejection])
        self.add([{"id": "SC-0001", "layer": "unit"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "downgrade after the approval")
        self.assertIn("came before these triggers: downgrade", self.ordexa("close", "T-0001", expect=1)[1])

    def test_F14_lost_done_token_points_to_the_test_file(self):
        self.use("DONE")
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST,
                     "tests/test_add.py": ADD_TEST.replace("test_adds__SC_0001", "test_adds")}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0002", expect=0)
        self.walk(self.ordexa("next")[1])  # P2b-1: the E17 test revision comes first
        self.commit({}, "test revision")
        self.approve("T-0002")
        self.commit({}, "approve")
        self.ordexa("close", "T-0002", expect=1)
        text = self.ordexa("next")[1]
        self.assertIn("close found no test for SC_0001 (T-0001): restore the token", text)

    def test_F15_one_answers_rule(self):
        self.use("L1_OK")
        self.approve(verdict="reject")
        rejection = self.ledger("review")[-1]["id"]
        self.approve(by="self", extra=["--answers", rejection])
        self.commit({}, "reviews")
        text = self.ordexa("next")[1]
        self.assertIn("--answers " + rejection, text)
        package = (self.root / ".ordexa/local/review/T-0001.md").read_text("utf-8")
        self.assertIn("## Open rejection\n\n“看过了” ({} by fresh-session)".format(rejection), package)

    def test_F16_parametrized_cases_are_one_test(self):
        test = ("import pytest\nfrom calc.add import add\n\n\n@pytest.mark.parametrize('a,b,want', [(2, 3, 5), "
                "(-1, 1, 0)])\ndef test_adds__SC_0001(a, b, want):\n    assert add(a, b) == want\n")
        self.green_after(test)
        self.assertTrue(self.progress()[-1]["ok"])

    def test_F17_wrong_exception_escaping_raises_is_assertion(self):
        self.use("DONE")
        self.commit({"src/calc/div.py": "def div(a, b):\n    return a / b\n"}, "existing module")
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.assertTrue(self.progress("T-0002")[-1]["ok"])

    def test_F18_counterexample_commits_are_not_off_history(self):
        self.use("GREEN_OK")
        branch = self.git("symbolic-ref", "--short", "HEAD").strip()
        self.commit({"tests/test_add.py": ADD_TEST + "    assert add(-1, 1) == 0\n"}, "stronger")
        self.git("checkout", "-q", "-b", "cx")
        self.commit({"src/calc/add.py": "def add(a, b):\n    return abs(a) + abs(b)\n"}, "cx")
        cx = self.git("rev-parse", "HEAD").strip()
        self.ordexa("run", "green", expect=1)
        self.git("checkout", "-q", branch)
        self.ordexa("run", "red", "--against", cx, expect=0)
        self.commit({"src/calc/add.py": ADD_SRC + "\n"}, "touch")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        out = self.ordexa("close", "T-0001", expect=1)[1]
        self.assertIn("counterexample", out)
        self.assertNotIn("off-history", out)

    def test_F19_green_needing_an_outside_module_says_widen(self):
        self.use("RED_OK")
        self.commit({"src/calc/add.py": "from calc.util import plus\n\n\ndef add(a, b):\n    return plus(a, b)\n"},
                    "needs util")
        self.assertIn("is outside the write scope: widen it", self.ordexa("run", "green", expect=1)[1])
        self.assertIn("widen the scope", self.ordexa("next")[1])

    def test_F20_reverted_test_change_is_not_a_test_change(self):
        self.use("GREEN_OK")
        self.commit({"tests/test_add.py": ADD_TEST + "    assert add(-1, 1) == 0\n"}, "stronger")
        self.ordexa("run", "red", expect=1)
        self.git("revert", "--no-edit", "HEAD")
        self.ordexa("run", "red", expect=0)
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.assertIn("DONE@L1", self.ordexa("close", "T-0001", expect=0)[1])

    def test_F21_branch_hint_can_be_ignored(self):
        self.use("RED_OK")
        self.git("checkout", "-q", "-b", "feature/add")
        self.commit({"src/calc/add.py": ADD_SRC}, "feature")
        self.assertNotIn("counterexample branch", self.ordexa("next")[1], "H3-S1: runs here descend from the last run")

    def test_F22_approval_at_an_identical_tree_counts(self):
        self.use("L1_OK")
        self.approve(verdict="reject")
        rejection = self.ledger("review")[-1]["id"]
        self.commit({}, "empty commit")
        self.approve(extra=["--answers", rejection])
        self.commit({}, "approve")
        self.assertIn("DONE@L1", self.ordexa("close", "T-0001", expect=0)[1])

    def test_F25_dispose_keys_are_quoted(self):
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": ADD_TEST, "conftest.py": PLUG}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        then = next(x for x in self.ordexa("next")[1].splitlines() if x.startswith("Then:"))
        args = shlex.split(then[6:].replace("<their words>", "ok").replace("approve|reject", "approve"))
        self.assertIn("hook:pytest_pyfunc_call@conftest.py=<disposition>", args)

    def test_F26_e11_from_config_points_to_red(self):
        self.use("TODO")
        ini = "[pytest]\npythonpath = {}\ntestpaths = tests\n".format(self.root / "src")
        self.commit({"pytest.ini": ini}, "absolute pythonpath")
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.assertIn("loaded from outside the checkout", self.ordexa("run", "red", expect=1)[1])
        text = self.ordexa("next")[1]
        self.assertIn("fix the test config", text)
        self.assertIn("Then:  ordexa run red", text)
        self.commit({"pytest.ini": "[pytest]\npythonpath = src\ntestpaths = tests\n"}, "relative pythonpath")
        self.ordexa("run", "red", expect=0)

    def test_F27_park_hint_says_to_bring_the_src_back(self):
        self.use("ACTIVE")
        self.commit({"src/calc/add.py": ADD_SRC}, "src first")
        self.ordexa("run", "red", expect=1)
        self.assertIn("bring the src back", self.ordexa("next")[1])

    def test_F28_assertion_helpers_and_chains(self):
        for test, extra in (
                ("from calc.add import add\nfrom tests.helpers import check_sum\n\n\ndef test_adds__SC_0001():\n"
                 "    check_sum(add(2, 3), 5)\n", {"tests/__init__.py": "",
                                                  "tests/helpers.py": "def check_sum(g, w):\n    assert g == w\n"}),
                ("from calc.add import add\nfrom tests.expect import expect\n\n\ndef test_adds__SC_0001():\n"
                 "    expect(add(2, 3)).to_be(5)\n", {"tests/__init__.py": "", "tests/expect.py":
                                                     "class _E:\n    def __init__(self, v):\n        self.v = v\n\n"
                                                     "    def to_be(self, w):\n        assert self.v == w\n\n\n"
                                                     "def expect(v):\n    return _E(v)\n"})):
            self.use("ACTIVE")
            self.commit(dict({"tests/test_add.py": test}, **extra), "red")
            self.ordexa("run", "red", expect=0)

    def test_F23_exec_assertions_classify_like_any_assertion(self):
        self.use("TODO")
        self.commit({"src/calc/add.py": WRONG}, "stub")
        self.ordexa("begin", "T-0001", expect=0)
        body = "    assert add is not None\n    exec('assert add(2, 3) == 5', {'add': add})\n"
        self.commit({"tests/test_add.py": "from calc.add import add\n\n\ndef test_adds__SC_0001():\n" + body}, "red")
        self.assertIn("ASSERTION", self.ordexa("run", "red", expect=0)[1])

    def test_F07_red_and_green_run_in_a_clean_checkout(self):
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        with open(str(self.root / ".git" / "info" / "exclude"), "a") as handle:
            handle.write("src/calc/add.py\n")
        self.write("src/calc/add.py", ADD_SRC)
        self.commit({}, "nothing tracked changed")
        self.assertEqual(json.loads(self.git("cat-file", "blob", self.git("for-each-ref", "--format=%(objectname)",
                         "refs/ordexa/runs/T-0001/").split()[-1]))["phase"], "red")
        self.ordexa("run", "green", expect=1)


if __name__ == "__main__":
    unittest.main()
