"""P2c-2's carried fixes (PLAN v4.33 §8 "P2c-2 细则", 开头先修 items 1-9), from the P2c-1c honest re-test (QR-01 …
QR-08): one regression and one control each; printed steps are followed until accepted."""
import os

from build_support import DIV_SRC, DIV_TEST
from test_p2c1 import MISC
from test_p2c1b import BACKDOOR
from test_p2c1c import Flow

from ordexa import runner  # noqa: E402

SLOW = 'markers =\n    slow: a slow test\naddopts = -m "not slow"\n'


class Carry(Flow):

    def ini(self, extra):
        text = (self.root / "pytest.ini").read_text("utf-8")
        return {"pytest.ini": text + extra}

    def test_carry1_2_a_deselected_scenario_test_is_named_and_the_step_is_on_the_test_side(self):
        self.use("DONE")
        self.ordexa("begin", "T-0002", expect=0)
        self.commit(dict(self.ini(SLOW), **{"tests/test_div.py": "import pytest\n" + DIV_TEST.replace(
            "def test", "@pytest.mark.slow\ndef test")}), "red 2, slow")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green 2")
        out = self.ordexa("run", "green", expect=1)[1]
        self.assertIn('is deselected by the test config (-m "not slow"): remove that selection', out)
        self.assertNotIn("no test carries token", out)
        step = self.ordexa("next")[1]
        self.assertIn("the last green was refused by E07", step)
        self.assertIn("Then:  ordexa run red", step)

    def test_carry1_control_no_selection_goes_green(self):
        self.use("DONE")
        self.finish_t2()                                                     # green, review, close as before

    def test_carry3_a_skip_marked_parametrized_case_is_refused_at_red(self):
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": "import pytest\nfrom calc.add import add\n\n\n"
                     "@pytest.mark.parametrize('a, b', [(2, 3), pytest.param(1, 1, marks=pytest.mark.skip)])\n"
                     "def test_adds__SC_0001(a, b):\n    assert add(a, b) == a + b\n"}, "red with a skipped case")
        self.assertIn("scenario test is marked skip or xfail", self.ordexa("run", "red", expect=1)[1])

    def test_carry3_control_parametrized_cases_without_marks_pass_red(self):
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": "import pytest\nfrom calc.add import add\n\n\n"
                     "@pytest.mark.parametrize('a, b', [(2, 3), (1, 1)])\n"
                     "def test_adds__SC_0001(a, b):\n    assert add(a, b) == a + b\n"}, "red")
        self.assertIn("RED_OK", self.ordexa("run", "red", expect=0)[1])

    def test_carry4_a_test_config_error_names_the_file_and_pytest_s_line(self):
        self.all_done()
        good = (self.root / "pytest.ini").read_text("utf-8")
        self.commit(self.ini("addopts = --no-such-option-cov=calc\n"), "coverage")
        out = self.rerun(expect=1)
        self.assertIn("ConfigError: unrecognized arguments: --no-such-option-cov=calc at pytest.ini", out)
        self.assertNotIn("D02", out)
        step = self.ordexa("next")[1]
        self.assertIn("Fix pytest.ini (ConfigError), commit, ordexa close M1.", step)
        self.commit({"pytest.ini": good}, "config fixed")
        self.assertIn("M1 rerun green", self.run_then())

    def test_carry4_control_other_output_is_not_a_config_failure(self):
        self.assertIsNone(runner.config_failure(".", "1 passed in 0.01s"))

    def test_carry5_commits_rewritten_with_the_same_trees_stay_inside_the_tasks(self):
        self.all_done()
        env = dict(os.environ, GIT_COMMITTER_DATE="2001-01-01T00:00:00", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        import subprocess
        base = self.git("rev-list", "--max-parents=0", "HEAD").strip()
        subprocess.run(["git", "rebase", "-q", "--force-rebase", base], cwd=str(self.root), env=env, check=True,
                       capture_output=True)
        self.rerun()
        text = self.package()
        outside = self.section(text, "Counted change outside any task")
        self.assertNotIn("src/calc", outside)
        self.assertIn("History was rewritten after the tasks recorded their runs", outside)

    def test_carry5_control_no_rewrite_no_note(self):
        self.all_done()
        self.rerun()
        self.assertNotIn("History was rewritten", self.package())

    def test_carry6_an_untokenized_failure_on_DONE_code_names_the_amendment(self):
        self.all_done()
        self.commit({"tests/test_smoke.py": "from calc.add import add\n\n\ndef test_add_negative():\n"
                     "    assert add(-2, -3) == -6\n"}, "smoke")
        self.rerun(expect=1)
        step = self.ordexa("next")[1]
        self.assertIn("Fix tests/test_smoke.py::test_add_negative (the code or the test)", step)
        self.assertIn("If the fix is in a DONE task's write scope (T-0001), reopen it with the amendment instead", step)
        self.assertIn('"reopen":["T-0001"]', step)

    def test_carry6_control_a_test_of_no_task_s_code_gets_no_amendment(self):
        self.all_done()
        self.commit({"tests/test_smoke.py": "def test_alone():\n    assert 1 == 2\n"}, "smoke")
        self.rerun(expect=1)
        self.assertNotIn("reopen", self.ordexa("next")[1])

    def test_carry6_the_package_marks_a_DONE_write_scope_changed_outside_an_amendment(self):
        self.all_done()
        self.commit({"src/calc/add.py": BACKDOOR, "README.md": "# calc\n"}, "outside any task")
        self.rerun()
        outside = self.section(self.package(), "Counted change outside any task")
        self.assertIn("src/calc/add.py (T-0001's write scope, outside an amendment)", outside)
        self.assertNotIn("README.md (", outside)                              # control: no task's scope

    def test_carry7_a_deselected_untokenized_test_is_listed_once_with_its_quotes(self):
        self.all_done()
        self.commit(dict(self.ini(SLOW), **{"tests/test_perf.py": "import pytest\n\n\n@pytest.mark.slow\n"
                                            "def test_many():\n    assert True\n"}), "a slow test")
        self.rerun()
        listed = self.section(self.package(), "Listed, not run or not collected")
        self.assertEqual(listed.count("test_perf.py"), 1, listed)
        self.assertIn('deselected by the test config (-m "not slow")', listed)

    def test_carry7_control_an_ignored_file_is_still_listed_as_not_collected(self):
        self.all_done()
        self.commit({"tests/test_fmt.py": MISC, "tests/conftest.py": "collect_ignore = ['test_fmt.py']\n"}, "ignore")
        self.assertIn("listed: tests/test_fmt.py (has tests but the rerun collected none", self.rerun())

    def test_carry8_State_is_not_DONE_while_the_newest_rerun_failed(self):
        self.all_done()
        self.drive()
        self.assertIn("State: DONE", self.ordexa("next")[1])                  # control
        self.commit({"tests/test_misc.py": MISC.replace("== 2", "== 3")}, "fails")
        self.rerun(expect=1)
        self.assertNotIn("State: DONE", self.ordexa("next")[1])

