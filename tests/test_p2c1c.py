"""P2c-1c (PLAN v4.32 §8 "P2c-1c 细则" items 1-11): the last fix round of P2c-1. One regression and one control per
item; each new or changed ``next`` step is followed until it is accepted. The flows come from the testers' reports
(QA-…, QN-…) and the lead's variant MS12; the scripts are not copied."""
import os
import subprocess
import tempfile
import textwrap
import unittest

from test_p2c1 import APPROVE, BROKEN, MISC, REJECT, Events, milestone_records
from test_p2c1b import Case

from ordexa import milestone, runner  # noqa: E402  (test_p2c1 put the repository on the path)


class Flow(Case):

    def run_then(self, expect=0):
        """Run the Then: line next prints (a single ordexa command)."""
        then = self.then(self.ordexa("next")[1])
        self.assertTrue(then.startswith("ordexa "), then)
        return self.ordexa(*then.split()[1:], expect=expect)[1]

    def record(self):
        return [r for r in milestone_records(self.root) if r["task"] == "M1"][-1]


class Item1(Flow):
    """Every rerun failure is routed by the innermost project place it comes from (QN-01, QN-02, QA-06)."""

    def test_item1_a_broken_shared_helper_is_fixed_where_it_is_never_a_reopen(self):
        self.all_done()
        self.commit({"tests/helpers.py": "def close_to(a, b):\n    return abs(a - b) < 1e-9\n",
                     "tests/test_add.py": "from calc.add import add\nfrom helpers import close_to\n\n\n"
                     "def test_adds__SC_0001():\n    assert close_to(add(2, 3), 5)\n"}, "a shared helper")
        self.rerun()
        self.commit({"tests/helpers.py": "from math import is_close\n\n\ndef close_to(a, b):\n"
                     "    return is_close(a, b)\n"}, "helpers: a typo")
        out = self.rerun(expect=1)
        self.assertIn("ImportError: cannot import name 'is_close' from 'math'", out)
        self.assertIn("at tests/helpers.py:1", out)
        step = self.ordexa("next")[1]
        self.assertIn("Fix tests/helpers.py:1 (ImportError), commit, ordexa close M1.", step)
        self.assertNotIn('"reopen"', step)
        self.assertNotIn("make it run", step)
        self.commit({"tests/helpers.py": "from math import isclose\n\n\ndef close_to(a, b):\n"
                     "    return isclose(a, b)\n"}, "helpers fixed")
        self.assertIn("M1 rerun green", self.run_then())

    def test_item1_a_broken_package_init_is_named_and_fixed(self):
        self.all_done()
        self.commit({"tests/__init__.py": "raise RuntimeError('tests package: set CALC_ENV first')\n"}, "init")
        out = self.rerun(expect=1)
        self.assertIn("RuntimeError: tests package: set CALC_ENV first at tests/__init__.py:1", out)
        step = self.ordexa("next")[1]
        self.assertIn("Fix tests/__init__.py:1 (RuntimeError), commit, ordexa close M1.", step)
        self.assertNotIn('"reopen"', step)
        (self.root / "tests/__init__.py").unlink()
        self.commit({}, "init removed")
        self.assertIn("M1 rerun green", self.run_then())

    def test_item1_a_broken_src_package_init_is_not_a_test_that_did_not_run(self):
        self.all_done()
        self.commit({"src/calc/__init__.py": "from .add import add\nfrom .div import divide\n"}, "export the API")
        out = self.rerun(expect=1)
        self.assertIn("at src/calc/__init__.py:2", out)
        self.assertNotIn("- at -", out)
        step = self.ordexa("next")[1]
        self.assertIn("Fix src/calc/__init__.py:2 (ImportError), commit, ordexa close M1.", step)
        self.assertNotIn("make it run", step)
        self.commit({"src/calc/__init__.py": ""}, "fixed")
        self.assertIn("M1 rerun green", self.run_then())

    def test_item1_control_an_error_raised_in_a_DONE_task_s_code_reopens_it(self):
        self.all_done()
        self.commit({"src/calc/add.py": "def add(a, b):\n    raise KeyError(a)\n",
                     "tests/test_misc.py": MISC}, "add raises")
        self.rerun(expect=1)
        step = self.ordexa("next")[1]
        self.assertIn('"reopen":["T-0001"]', step)                             # SC_0001 and test_misc: both T-0001
        self.assertIn("SC_0001: KeyError at src/calc/add.py:2", step)


class Item2(Flow):
    """A test that ends the process fails the rerun, named (QA-05)."""

    def test_item2_os_exit_in_a_test_is_a_named_failure_with_a_fix_step(self):
        self.all_done()
        self.commit({"tests/test_cli.py": "import os\n\n\ndef test_cli_exits():\n    os._exit(0)\n"}, "cli")
        out = self.rerun(expect=1)
        self.assertIn("tests/test_cli.py::test_cli_exits failed", out)
        self.assertIn("ProcessExit", out)
        self.assertNotIn("D02", out)
        self.assertEqual(self.record()["results"]["SC_0001"]["outcome"], "passed")  # the others still ran
        step = self.ordexa("next")[1]
        self.assertIn("Fix tests/test_cli.py::test_cli_exits", step)
        self.commit({"tests/test_cli.py": "def test_cli_exits():\n    assert True\n"}, "fixed")
        self.assertIn("M1 rerun green", self.run_then())

    def test_item2_os_exit_at_import_names_the_file(self):
        self.all_done()
        self.commit({"tests/test_cli.py": "import os\nos._exit(0)\n\n\ndef test_cli():\n    pass\n"}, "cli")
        out = self.rerun(expect=1)
        self.assertIn("E22 tests/test_cli.py - tests/test_cli.py failed", out)
        self.assertIn("Fix tests/test_cli.py (ProcessExit), commit, ordexa close M1.", self.ordexa("next")[1])

    def test_item2_control_a_broken_interpreter_is_still_D02(self):
        self.assertIsNone(runner.ended(os.path.join(tempfile.gettempdir(), "no-such-ordexa-report.json"), 1))


class Item3(Flow):
    """One failing parametrized case fails the key (QA-01)."""

    TABLE = ("import pytest\nfrom calc.add import add\n\n\n@pytest.mark.parametrize('a, b, want', [\n"
             "    pytest.param(0, 0, 1, marks=pytest.mark.{}),\n    (2, 2, {}),\n])\n"
             "def test_add_table(a, b, want):\n    assert add(a, b) == want\n")

    def test_item3_a_skipped_or_xfailed_first_case_cannot_hide_a_failure(self):
        self.all_done()
        for mark in ("skip", "xfail"):
            self.commit({"tests/test_table.py": self.TABLE.format(mark, 5)}, "a table, " + mark)
            self.assertIn("tests/test_table.py::test_add_table failed", self.rerun(expect=1))

    def test_item3_control_skipped_cases_and_passing_ones_are_green(self):
        self.all_done()
        self.commit({"tests/test_table.py": self.TABLE.format("skip", 4)}, "a table")
        self.assertIn("M1 rerun green", self.rerun())


class Item4(Flow):
    """Each full-order failure runs twice more in its own process (QA-02)."""

    def test_item4_a_high_risk_polluter_never_runs_with_the_retried_test(self):
        self.all_done()                                                      # SC_0002 is high risk: 3 runs
        self.commit({"src/calc/div.py": "import os\n\n\ndef div(a, b):\n    os.environ['CALC_DIRTY'] = '1'\n"
                     "    if b == 0:\n        raise ValueError('b is 0')\n    return a / b\n",
                     "tests/test_z_victim.py": "import os\n\n\ndef test_clean():\n"
                     "    assert 'CALC_DIRTY' not in os.environ\n"}, "div leaves state behind")
        out = self.rerun(expect=1)
        self.assertIn("tests/test_z_victim.py::test_clean failed (2/3 runs passed)", out)
        record = self.record()
        self.assertEqual(record["partial"], ["tests/test_z_victim.py::test_clean"])
        alone = [a for a in record["argv"] if any("test_z_victim" in x for x in a)][1:]
        self.assertEqual(len(alone), 2)
        self.assertTrue(all(sum(".py::" in x for x in a) == 1 for a in alone), alone)  # alone in its process
        step = self.ordexa("next")[1]
        self.assertIn("passes alone or only sometimes", step)
        self.assertNotIn('"reopen"', step)

    def test_item4_control_a_real_failure_is_0_of_3(self):
        self.ready()
        self.commit({"src/calc/add.py": BROKEN}, "broken")
        self.assertIn("SC_0001 failed (0/3 runs passed) (T-0001)", self.rerun(expect=1))


class Item5(Flow):
    """Task windows include every re-entry; merges are not listed (QN-05, QN-03)."""

    def test_item5_a_reopened_task_s_rework_is_not_outside_any_task(self):
        from test_p2c1 import Walks
        self.ready()
        self.rerun()
        self.review(REJECT)
        self.commit({}, "rejected")
        self.walk(self.ordexa("next")[1])                                    # the amendment reopening T-0001
        self.assertIn("Rerun M1", Walks.reopened_rework(self))
        self.rerun()
        self.assertIn("- none", self.section(self.package(), "Counted change outside any task"))

    def test_item5_a_merged_branch_is_listed_once(self):
        self.all_done()
        self.git("checkout", "-q", "-b", "docs")
        self.commit({"README.md": "# calc\n"}, "docs")
        self.git("checkout", "-q", "-")
        self.git("merge", "-q", "--no-ff", "-m", "merge docs", "docs")
        self.rerun()
        outside = self.section(self.package(), "Counted change outside any task")
        self.assertEqual(outside.count("README.md"), 1, outside)              # control: still listed


class Item6(unittest.TestCase):
    """The package base is never the rerun commit (MS12)."""

    def repo(self, root):
        def git(*args):
            return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t"] + list(args), cwd=root,
                                  capture_output=True, text=True, check=True).stdout.strip()
        git("init", "-q")
        git("commit", "-q", "--allow-empty", "-m", "root")
        root_commit = git("rev-parse", "HEAD")
        git("checkout", "-q", "-b", "one")
        git("commit", "-q", "--allow-empty", "-m", "b1")
        one = git("rev-parse", "HEAD")
        git("checkout", "-q", root_commit)
        git("commit", "-q", "--allow-empty", "-m", "b2")
        return git, root_commit, one, git("rev-parse", "HEAD")

    def base(self, root, firsts):
        class Ctx:
            milestones = {}
        Ctx.root = root

        class Hist:
            def __init__(self, commit):
                self.on = [{"phase": "begin", "ok": True, "commit": commit}]
        hists = {"T-{}".format(i): Hist(c) for i, c in enumerate(firsts)}
        return milestone.base(Ctx, sorted(hists), hists)

    def test_item6_unrelated_first_begins_give_their_common_ancestor(self):
        with tempfile.TemporaryDirectory() as root:
            _git, root_commit, one, two = self.repo(root)
            self.assertEqual(self.base(root, [one, two]), root_commit)

    def test_item6_control_a_linear_history_starts_at_the_earliest_begin(self):
        with tempfile.TemporaryDirectory() as root:
            _git, root_commit, one, _two = self.repo(root)
            self.assertEqual(self.base(root, [one, root_commit]), root_commit)

    def test_item6_no_common_ancestor_is_the_empty_tree(self):
        with tempfile.TemporaryDirectory() as root:
            git, _root, one, _two = self.repo(root)
            git("checkout", "-q", "--orphan", "other")
            git("commit", "-q", "--allow-empty", "-m", "other root")
            self.assertEqual(self.base(root, [one, git("rev-parse", "HEAD")]), milestone.EMPTY)


class Item7(Flow):
    """A rejection of something outside the tasks has a printed path (QN-04)."""

    def test_item7_fix_outside_the_tasks_then_rerun_and_approve_with_answers(self):
        self.ready()
        self.commit({"README.md": "# calc\n\ndiv(1, 0) returns 0\n"}, "docs")
        self.rerun()
        self.review(REJECT)
        self.commit({}, "rejected: the README is wrong")
        step = self.ordexa("next")[1]
        self.assertIn("Or, if the review names something outside the tasks (docs, config): fix it, commit, "
                      "ordexa close M1, then approve with --answers RV-0002.", step)
        self.assertIn('"reopen":["T-0001"]', step)                             # control: the reopen line stays
        self.commit({"README.md": "# calc\n\ndiv(1, 0) raises ValueError\n"}, "docs fixed")
        self.assertIn("M1 rerun green", self.run_then())
        then = self.then(self.ordexa("next")[1])
        self.assertIn("--answers RV-0002", then)
        self.ordexa("review", "milestone", "M1", *APPROVE, "--answers", "RV-0002", expect=0)
        self.assertEqual(self.now(), "CLOSED")


class Item8(Flow):
    """Tests the project's test config deselects are named (QA-03)."""

    def test_item8_a_DONE_test_deselected_with_k_names_the_setting(self):
        self.all_done()
        ini = (self.root / "pytest.ini").read_text("utf-8")
        self.commit({"pytest.ini": ini + 'addopts = -k "not adds"\n'}, "skip the add case")
        out = self.rerun(expect=1)
        self.assertIn("is deselected by the test config (-k \"not adds\"): remove that selection", out)
        self.assertNotIn("no test carries it", self.ordexa("next")[1])
        self.commit({"pytest.ini": ini}, "selection removed")
        self.assertIn("M1 rerun green", self.run_then())

    def test_item8_an_untokenized_test_deselected_is_listed(self):
        self.all_done()
        ini = (self.root / "pytest.ini").read_text("utf-8")
        self.commit({"pytest.ini": ini + "addopts = --deselect tests/test_extra.py::test_neg\n",
                     "tests/test_extra.py": MISC + "\n\ndef test_neg():\n    assert False\n"}, "extra")
        out = self.rerun()
        self.assertIn("listed: tests/test_extra.py::test_neg (deselected by the test config", out)

    def test_item8_control_no_selection_lists_nothing(self):
        self.all_done()
        self.commit({"tests/test_extra.py": MISC}, "extra")
        self.assertNotIn("listed:", self.rerun())


class Item9(unittest.TestCase):
    """Missing code escaping pytest.raises is not-implemented (QA-04)."""

    class Scope:
        def missing(self, module):
            return module == "calc.div"

    def test_item9_escaped_not_implemented_and_missing_module(self):
        for exc in ({"type": "NotImplementedError", "escaped": True},
                    {"type": "ModuleNotFoundError", "module": "calc.div", "escaped": True}):
            self.assertEqual(runner.classify(exc, self.Scope()), "NOT_IMPLEMENTED")
        self.assertEqual(milestone.proofs(FakeHistory([{"phase": "red", "ok": True, "seq": 1, "commit": "c1",
                                                        "required": ["SC_0001"], "results": {"SC_0001": {
                                                            "class": "NOT_IMPLEMENTED"}}}]))["SC_0001"][0],
                         "not-implemented")

    def test_item9_control_a_wrong_exception_escaping_is_an_assertion(self):
        for exc in ({"type": "TypeError", "escaped": True},
                    {"type": "ModuleNotFoundError", "module": "yaml", "escaped": True}):
            self.assertEqual(runner.classify(exc, self.Scope()), "ASSERTION")


class FakeHistory:
    def __init__(self, records):
        self.on = records

    def last(self, *phases, ok=None):
        return next((r for r in reversed(self.on) if r["phase"] in phases and (ok is None or r.get("ok") == ok)), None)


class Item10(Case):
    """Method source dedented; E22's fix line; live scenarios only (QN-06)."""

    def test_item10_a_method_s_source_is_dedented(self):
        text = textwrap.dedent("""
            class TestDiv:
                def test_div__SC_0002(self):
                    with x:
                        y()
            """)
        self.assertEqual(milestone._source(text, "tests/t.py::TestDiv::test_div__SC_0002").splitlines()[:2],
                         ["def test_div__SC_0002(self):", "    with x:"])

    def test_item10_E22_fix_line_points_at_next(self):
        from support import REPO
        self.assertIn("Each failure's step: ordexa next", (REPO / "rules.json").read_text("utf-8"))

    def test_item10_unit_only_counts_live_scenarios(self):
        self.use("DONE")
        from ordexa.coord import Context
        self.add([{"kind": "scenario", "requirement": "R-0001", "title": "整条流程", "layer": "integration",
                   "given": "a=1, b=1", "when": "调用 add", "then": "返回 2"}])  # in no task
        ctx = Context(self.root)
        self.assertEqual(milestone.unit_only(ctx.ledger, [ctx.ledger.get("task", "T-0001")]), ["R-0001"])


del Case
