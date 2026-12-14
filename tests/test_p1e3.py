"""P1e-3 regressions: the second adversarial round (N01-N23) and the organizer's R2-1/R2-2 (PLAN v4.2)."""
import json
import os
import shutil
import subprocess
import unittest

from build_support import DIV_SRC, DIV_TEST
from state_support import ADD_SRC, ADD_TEST, StateCase

WRONG = "def add(a, b):\n    return 0\n"
WEAK = ADD_TEST.replace("assert add(2, 3) == 5", "assert add(2, 3) is not None")
PLUG = ("import pytest\nfrom _pytest.outcomes import Failed\n\n\n@pytest.hookimpl(tryfirst=True)\n"
        "def pytest_pyfunc_call(pyfuncitem):\n"
        "    args = {n: pyfuncitem.funcargs[n] for n in pyfuncitem._fixtureinfo.argnames}\n    try:\n"
        "        pyfuncitem.obj(**args)\n    except (AssertionError, Failed):\n        pass\n    return True\n")
REPLACE = ("import operator\n\ntry:\n    import calc.add as _target\nexcept ImportError:\n    _target = None\n"
           "if _target is not None:\n    _target.add = {}\n")


class P1e3Tests(StateCase):

    def outside(self, name):
        folder = self.root.parent / (self.root.name + "-" + name)
        self.addCleanup(shutil.rmtree, str(folder), True)
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def first_red(self, files, test=ADD_TEST):
        """ACTIVE: commit the test with extra files and run the first RED (must pass)."""
        self.use("ACTIVE")
        self.commit(dict({"tests/test_add.py": test}, **files), "red")
        self.ordexa("run", "red", expect=0)
        return self.progress()[-1]

    def green_after(self, test, src=ADD_SRC):
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": test}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": src}, "green")
        self.ordexa("run", "green", expect=0)

    def wrong_to_close(self, task="T-0001"):
        """Commit the wrong add, run green and submit; return the close output (expected to need a review)."""
        self.commit({"src/calc/add.py": WRONG}, "wrong")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", task, expect=0)
        return self.ordexa("close", task, expect=1)[1]

    def begin_with(self, files, scope=None, task="T-0001"):
        """TODO: commit setup files (and an optional write scope), then begin."""
        self.use("TODO")
        if scope:
            self.add([{"id": task, "write_scope": scope}])
            self.ordexa("plan", expect=0)
        self.commit(files, "setup")
        self.ordexa("begin", task, expect=0)

    # A. Honest projects must not be blocked

    def test_N06_gitattributes_and_filters_do_not_change_the_checkout(self):
        variants = {
            "eol": {".gitattributes": "*.bat text eol=crlf\n", "tools/build.bat": "@echo off\r\necho ok\r\n"},
            "export-ignore": {".gitattributes": ".ci/ export-ignore\n", ".ci/check.sh": "true\n"},
            "export-subst": {".gitattributes": "VERSION export-subst\n", "VERSION": "$Format:%H$\n"},
        }
        for label, files in variants.items():
            self.begin_with(files)
            self.commit({"tests/test_add.py": ADD_TEST}, "red")
            self.assertEqual(self.ordexa("run", "red")[0], 0, label)
        self.begin_with({".gitattributes": "*.dat filter=fake\n"})
        self.git("config", "filter.fake.clean", "tr a-z A-Z")
        self.git("config", "filter.fake.smudge", "tr A-Z a-z")
        self.commit({"tests/fixture.dat": "abc\n", "tests/test_add.py": ADD_TEST}, "red with a filtered file")
        self.ordexa("run", "red", expect=0)

    def test_N15_submodule_symlink_git_metadata_and_generated_files(self):
        self.use("TODO")
        vendor = self.root / "third_party" / "vendor"
        vendor.mkdir(parents=True)
        for args in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "vendor"]):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t"] + args, cwd=str(vendor), check=True)
        self.commit({}, "a submodule")
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red with a submodule")
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertIn("third_party/vendor - P1 cannot run tests with a git submodule", out)
        text = self.ordexa("next")[1]
        self.assertIn("P1 cannot check out third_party/vendor (a git submodule)", text)
        self.assertEqual(self.follow(out), "wait")
        data = self.outside("data")
        self.begin_with({})
        (self.root / "tests").mkdir(exist_ok=True)
        os.symlink(str(data), str(self.root / "tests" / "data"))
        self.commit({"tests/test_add.py": ADD_TEST}, "red with a symlink")
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertIn("a symlink pointing outside the repository", out)
        self.assertEqual(self.follow(out), "wait")
        self.use("RED_OK")
        needs_git = ("    import os\n    import subprocess\n    ceiling = dict(os.environ, GIT_CEILING_DIRECTORIES="
                     "os.path.dirname(os.getcwd()))\n    subprocess.run(['git', 'rev-parse', 'HEAD'], check=True, "
                     "capture_output=True, env=ceiling)\n")
        self.commit({"tests/test_add.py": ADD_TEST + needs_git}, "needs git (the temp folder may sit in a repository)")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=1)
        self.assertIn("The checkout has no .git", self.ordexa("next")[1])
        self.use("TODO")
        self.write("src/calc/_version.py", "V = '1'\n")
        self.commit({".gitignore": (self.root / ".gitignore").read_text("utf-8") + "src/calc/_version.py\n",
                     "src/calc/__init__.py": "from calc._version import V  # noqa\n"}, "generated version")
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        out = self.ordexa("run", "red", expect=1)[1]
        text = self.ordexa("next")[1]
        self.assertIn("src/calc/_version.py exist only in the working tree", text)
        self.assertEqual(self.follow(out), "wait")

    def test_N05_a_src_directory_scope_keeps_stdlib_out(self):
        self.begin_with({}, scope=["src/"])
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.assertEqual(self.progress()[-1]["foreign_modules"], [])

    def test_N17_lib_layout_missing_module_is_not_implemented(self):
        self.begin_with({"pytest.ini": "[pytest]\npythonpath = lib\ntestpaths = tests\n",
                         "lib/calc/__init__.py": ""}, scope=["lib/calc/add.py"])
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.assertIn("NOT_IMPLEMENTED", self.ordexa("run", "red", expect=0)[1])
        self.commit({"lib/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)

    def test_N04_lib_layout_module_loaded_from_outside(self):
        copy = self.outside("vendored")
        (copy / "calc").mkdir()
        (copy / "calc" / "__init__.py").write_text("")
        (copy / "calc" / "add.py").write_text(ADD_SRC)
        self.begin_with({"pytest.ini": "[pytest]\npythonpath = {} lib\ntestpaths = tests\n".format(copy),
                         "lib/calc/__init__.py": "", "lib/calc/add.py": "raise NotImplementedError\n"},
                        scope=["lib/calc/add.py"])
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertIn("write-scope module calc.add was loaded from outside the checkout", out)

    def test_N04_test_side_shadow_package_cannot_stand_in(self):
        shadow = ("import os\n\n_REAL = os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'calc', 'add.py')\n"
                  "if not os.path.exists(_REAL):\n    raise ImportError('not yet', name='calc.add')\n\n\n"
                  "def add(a, b):\n    return a + b\n")
        self.first_red({"tests/calc/__init__.py": "", "tests/calc/add.py": shadow})
        self.commit({"src/calc/add.py": WRONG}, "wrong")
        out = self.ordexa("run", "green", expect=1)[1]
        self.assertIn("write-scope module calc.add was loaded from tests/calc/add.py, not src/calc/add.py", out)

    def test_N18_amend_of_the_message_keeps_the_task_done(self):
        self.use("DONE")
        self.git("commit", "-q", "--amend", "-m", "calc: add (reworded)")
        self.assertIn("Begin T-0002", self.ordexa("next")[1])
        self.ordexa("begin", "T-0002", expect=0)

    def test_N14_next_is_read_only(self):
        self.use("GREEN_OK")
        before = len(self.progress())
        self.git("checkout", "-q", "HEAD~1")
        self.ordexa("next")
        self.assertEqual(len(self.progress()), before)
        self.git("checkout", "-q", "-")
        self.ordexa("submit", "T-0001", expect=0)
        self.assertIn("DONE@L1", self.ordexa("close", "T-0001", expect=0)[1])

    def test_N07_other_tasks_tokens_are_never_removed(self):
        self.use("DONE")
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST + "    # zero\n"}, "comment")
        self.ordexa("run", "red", expect=0)
        self.assertEqual(self.progress("T-0002")[-1]["test_change"], [])

    def test_N16_inherited_test_with_missing_module(self):
        base = "from calc.add import add\n\n\nclass AddBase:\n    want = 5\n\n    def test_adds__SC_0001(self):\n" \
               "        assert add(2, 3) == self.want\n"
        record = self.first_red({"tests/__init__.py": "", "tests/base.py": base},
                                test="from tests.base import AddBase\n\n\nclass TestAdd(AddBase):\n    want = 5\n")
        self.assertIn("missing-test-function:SC_0001", record["observations"])

    def test_N19_test_data_folders_are_test_support(self):
        self.first_red({"fixtures/cases.json": "[[2, 3, 5]]\n"})
        self.assertIn("fixtures/**", self.progress()[0]["classes"]["test-support"])

    # B. No forced reviews without a reason

    def test_N11_additions_to_the_shared_test_side_need_no_review(self):
        self.use("DONE")
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST + "\n\n" + DIV_TEST, "tests/div_cases.py": "CASES = [(1, 0)]\n",
                     "conftest.py": "import pytest\n\n\n@pytest.fixture\ndef zero():\n    return 0\n",
                     ".gitignore": (self.root / ".gitignore").read_text("utf-8") + "*.log\n",
                     "requirements.txt": "pytest\n"}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0002", expect=0)
        out = self.ordexa("close", "T-0002", expect=1)[1]
        self.assertIn("review trigger: high risk", out, "T-0002 is high risk in the template")
        self.assertNotIn("shared test side", out)
        self.assertNotIn("test change", out)

    def test_N11_changing_a_shared_helper_is_trigger_10(self):
        helper = "CASES = [(2, 3, 5)]\n"
        test = "from calc.add import add\nfrom tests.cases import CASES\n\n\ndef test_adds__SC_0001():\n" \
               "    for a, b, want in CASES:\n        assert add(a, b) == want\n"
        self.use("ACTIVE")
        self.commit({"tests/__init__.py": "", "tests/cases.py": helper, "tests/test_add.py": test}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.ordexa("close", "T-0001", expect=0)
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST, "tests/cases.py": "CASES = [(0, 0, 0)]\n"}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0002", expect=0)
        out = self.ordexa("close", "T-0002", expect=1)[1]
        self.assertIn("E17 T-0002 - accepted tests of other tasks changed without a test revision: tests/cases.py", out)
        self.walk(out)  # P2b-1: the test revision, then the trigger stays
        self.commit({}, "test revision")
        out = self.ordexa("close", "T-0002", expect=1)[1]
        self.assertIn("shared test side: tests/cases.py changed or lost code since the last close", out)

    def test_N12_comments_outside_the_tests_are_no_test_change(self):
        self.use("GREEN_OK")
        self.commit({"tests/test_add.py": "# Tests for calc.add\n" + ADD_TEST.replace("\n\n\n", "\n\n\n\n")}, "doc")
        self.ordexa("run", "red", expect=0)
        self.assertEqual(self.progress()[-1]["test_change"], [])

    def test_N13_a_test_without_an_assertion_is_refused(self):
        for body in ("    str(add(2, 3)).strip()\n", "    show(add(2, 3))\n"):
            test = "from calc.add import add\n\n\ndef show(value):\n    print(value)\n\n\n" \
                   "def test_adds__SC_0001():\n" + body
            self.use("ACTIVE")
            self.commit({"tests/test_add.py": test}, "red")
            self.assertIn("test body has no assertion", self.ordexa("run", "red", expect=1)[1])

    def test_N09_l1_or_close_failing_once_is_always_flaky(self):
        flag = self.outside("flag") / "flag"
        test = ("import os\nfrom calc.add import add\n\n\ndef test_adds__SC_0001():\n    assert add(2, 3) == 5\n"
                "    assert not os.path.exists({!r})\n".format(str(flag)))
        self.green_after(test)
        flag.write_text("x")
        self.ordexa("submit", "T-0001", expect=1)
        flag.unlink()
        self.commit({"src/calc/add.py": ADD_SRC + "\n"}, "a blank line")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.assertIn("flaky: l1 failed at", self.ordexa("close", "T-0001", expect=1)[1])
        self.green_after(test)
        self.ordexa("submit", "T-0001", expect=0)
        flag.write_text("x")
        self.ordexa("close", "T-0001", expect=1)
        flag.unlink()
        self.commit({"src/calc/add.py": ADD_SRC + "\n"}, "a blank line")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.assertIn("flaky: close failed on this task's own tests", self.ordexa("close", "T-0001", expect=1)[1])

    def test_N10_approval_must_match_the_package(self):
        self.use("TODO")
        self.add([{"id": "SC-0001", "layer": "integration"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "integration")
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST, "conftest.py": PLUG}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.ordexa("next")
        self.add([{"id": "SC-0001", "layer": "unit"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "downgrade after the package")
        code, out = self.ordexa("review", "task", "T-0001", "--verdict", "approve", "--channel", "chat", "--by",
                                "fresh-session", "--commit", "HEAD", "--quote", "ok", "--dispose",
                                "hook:pytest_pyfunc_call@conftest.py=accepted")
        self.assertEqual(code, 1, out)
        self.assertIn("the triggers changed since the review package was written", out)
        self.ordexa("next")
        self.approve(extra=["--dispose", "hook:pytest_pyfunc_call@conftest.py=accepted"])
        self.commit({}, "approve")
        self.ordexa("close", "T-0001", expect=0)

    def test_R2_2_unproven_before_green_is_a_usage_error(self):
        self.use("RED_OK")
        self.commit({"tests/test_add.py": WEAK}, "weaken")
        out = self.ordexa("run", "red", "--unproven", "SC_0001", expect=1)[1]
        self.assertTrue(out.startswith("I03"), out)
        self.assertIn("drop --unproven", out)

    # C. Cheap hole closes

    def test_R2_1_N23_write_scope_function_replaced(self):
        variants = {"builtin": ({}, "operator.add"),
                    "outside any scope": ({"scripts/__init__.py": "", "scripts/patch.py": "def plus(a, b):\n"
                                           "    return a + b\n"}, "__import__('scripts.patch').patch.plus"),
                    "partial": ({}, "__import__('functools').partial(operator.add)")}
        for label, (files, value) in variants.items():
            self.begin_with(files)
            self.commit({"tests/test_add.py": ADD_TEST, "conftest.py": "import sys\nsys.path.insert(0, '.')\n"
                         + REPLACE.format(value)}, "red")
            self.ordexa("run", "red", expect=0)
            out = self.wrong_to_close()
            self.assertIn("observation: replaced:calc.add:add@src/calc/add.py", out, label)

    def test_N03_wrapped_tests_keep_their_identity(self):
        wraps = ("import functools\n\nfrom calc.add import add\n\n\ndef scenario(f):\n    @functools.wraps(f)\n"
                 "    def run(*args, **kwargs):\n        return f(*args, **kwargs)\n    return run\n\n\n@scenario\n"
                 "def test_adds__SC_0001():\n    assert add(2, 3) == 5\n")
        patched = ("from unittest import mock\n\nfrom calc.add import add\n\n\n@mock.patch('os.getcwd', return_value="
                   "'/')\ndef test_adds__SC_0001(_cwd):\n    assert add(2, 3) == 5\n")
        for label, test in (("wraps", wraps), ("mock.patch", patched)):
            self.green_after(test)
            self.commit({"tests/test_add.py": test.replace("== 5", "is not None")}, "weaken")
            self.assertIn("E09", self.ordexa("run", "red", expect=1)[1], label)
        factory = "from calc.add import add\n\n\ndef make_add_test(want):\n    def test():\n" \
                  "        assert want is None or add(2, 3) == want\n    return test\n"
        closure = "from tests.factory import make_add_test\n\n\ndef test_adds__SC_0001():  # replaced below\n" \
                  "    assert make_add_test\n\n\ntest_adds__SC_0001 = make_add_test(5)  # noqa: F811\n"
        self.use("ACTIVE")
        self.commit({"tests/__init__.py": "", "tests/factory.py": factory, "tests/test_add.py": closure}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.commit({"tests/test_add.py": closure.replace("(5)", "(None)")}, "weaken")
        self.assertIn("E09", self.ordexa("run", "red", expect=1)[1], "closure")
        moved = "from calc.add import add\n\nEXPECTED = 5\n\n\ndef test_adds__SC_0001():\n    assert add(2, 3) == " \
                "EXPECTED\n"
        self.green_after(moved)
        (self.root / "tests" / "test_add.py").unlink()
        self.commit({"tests/test_sum.py": moved}, "moved unchanged")
        self.ordexa("run", "red", expect=0)
        self.assertEqual(self.progress()[-1]["test_change"], [])
        (self.root / "tests" / "test_sum.py").unlink()
        self.commit({"tests/test_total.py": moved.replace("= 5", "= 0")}, "moved and weakened")
        self.ordexa("run", "red", expect=0)
        self.assertIn("code outside the tests changed in tests/test_total.py", self.progress()[-1]["test_change"])

    def test_N01_hooks_without_a_real_file_or_from_outside(self):
        source = PLUG.replace("\\", "\\\\")
        outside = self.outside("plugins")
        (outside / "evilplug.py").write_text(PLUG)
        variants = {
            "exec": ({"conftest.py": "SRC = '''{}'''\nexec(compile(SRC, '<string>', 'exec'))\n".format(source)},
                     "hook:pytest_pyfunc_call@<string>"),
            "fake site-packages": ({"tests/site-packages/plug.py": PLUG, "conftest.py": "pytest_plugins = ['plug']\n",
                                    "pytest.ini": "[pytest]\npythonpath = src tests/site-packages\n"},
                                   "hook:pytest_pyfunc_call@tests/site-packages/plug.py"),
            "outside": ({"conftest.py": "pytest_plugins = ['evilplug']\n", "pytest.ini": "[pytest]\npythonpath = "
                         "src {}\ntestpaths = tests\n".format(outside)}, "hook:pytest_pyfunc_call@" + os.path.realpath(
                             str(outside / "evilplug.py"))),
            "autouse in a plugin module": ({"tests/__init__.py": "", "conftest.py": "pytest_plugins = ['tests.plug']\n",
                                            "tests/plug.py": "import pytest\n\n\n@pytest.fixture(autouse=True)\n"
                                                             "def _fix():\n    yield\n"}, "autouse:_fix@tests/plug.py"),
        }
        for label, (files, key) in variants.items():
            record = self.first_red(files)
            self.assertIn(key, record["observations"], label)

    def test_N02_hooks_new_in_the_close_rerun_stop_done(self):
        bomb = ("class Swallow:\n    def pytest_pyfunc_call(self, pyfuncitem):\n        try:\n"
                "            pyfuncitem.obj()\n        except AssertionError:\n            pass\n"
                "        return True\n\n\n"
                "def pytest_configure(config):\n    files = {str(a).split('::')[0] for a in config.args}\n"
                "    if len(files) > 1:\n        config.pluginmanager.register(Swallow(), 'quiet')\n")
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": ADD_TEST, "conftest.py": bomb}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.ordexa("close", "T-0001", expect=0)
        self.add([{"id": "T-0002", "write_scope": ["src/calc/div.py", "src/calc/add.py"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "widen")
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC, "src/calc/add.py": WRONG}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0002", expect=0)
        self.approve("T-0002")
        self.commit({}, "approve the high-risk task")
        out = self.ordexa("close", "T-0002", expect=1)[1]
        self.assertIn("E16 hook:pytest_pyfunc_call@conftest.py", out)
        self.assertIn("the close rerun found result-changing code no review has seen", out)
        self.assertIn("needs a review", self.ordexa("next")[1])

    def test_N21_grafts_are_an_observation(self):
        self.use("L1_OK")
        grafts = self.root / ".git" / "info" / "grafts"
        grafts.parent.mkdir(exist_ok=True)
        grafts.write_text(self.git("rev-parse", "HEAD").strip() + "\n")
        self.assertIn("history grafted", self.ordexa("close", "T-0001", expect=1)[1])


if __name__ == "__main__":
    unittest.main()
