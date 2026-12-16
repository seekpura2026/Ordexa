"""P2c-1b (PLAN v4.31 §8 "P2c-1b 细则" items 1-15): the fix round after the P2c-1 review. One regression and one
control per item; every new or changed ``next`` step is walked, and each printed hint is followed until accepted.
The flows come from the testers' reports (PA-…, PN-…) and the lead's variants (MS…); the scripts are not copied."""
import os
import tempfile
import textwrap
import unittest

from build_support import DIV_SRC, DIV_TEST, PYTHON
from state_support import ADD_TEST
from support import REPO
from test_p2c1 import APPROVE, BROKEN, MISC, REJECT, Events, delivery, milestone_records

from ordexa import milestone, runner  # noqa: E402  (test_p2c1 put the repository on the path)

ORDER = ("STATE = []\n\n\ndef test_b_first():\n    STATE.append(1)\n\n\n"
         "def test_c_second():\n    assert STATE == []\n")
BACKDOOR = "def add(a, b):\n    if a == 42:\n        return 0\n    return a + b\n"


class Case(Events):

    def package(self, name="M1"):
        self.ordexa("next")
        return (self.root / ".ordexa/local/review/{}.md".format(name)).read_text("utf-8")

    def section(self, text, title):
        return text.split("### " + title)[1].split("###")[0].split("## ")[0]

    def rejected_m2(self):
        """T-0001 DONE in M2, rejected by a fresh session; T-0002 TODO in M3."""
        self.use("DONE")
        self.add([{"id": "T-0001", "milestone": "M2"}, {"id": "T-0002", "milestone": "M3"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "M2, M3")
        self.rerun("M2")
        self.review(REJECT, "M2")
        self.commit({}, "M2 rejected")


class Item1(Case):
    """C6 compares effective milestones (PA-02, MS1)."""

    def test_item1_null_the_default_written_out_case_and_a_new_name_are_moves(self):
        self.rejected_m2()
        for value in (None, "M1", "m2", "M9"):
            out = self.add([{"id": "T-0001", "milestone": value}], expect=1)[1]
            self.assertIn("I02", out, value)
        self.assertIn("M2 has the open rejection RV-0002: answer it first (ordexa next)",
                      self.add([{"id": "T-0001", "milestone": None}], expect=1)[1])
        self.assertIn("RV-0002 rejected M2", self.ordexa("next")[1])           # the hint leads to R.rej

    def test_item1_control_same_milestone_moving_in_and_no_rejection(self):
        self.rejected_m2()
        self.add([{"id": "T-0001", "milestone": "M2"}])                      # already in M2
        self.add([{"id": "T-0002", "milestone": None}])                      # M3 has no rejection
        self.add([{"id": "T-0002", "milestone": "M2"}])                      # into a rejected milestone
        self.use("DONE")
        self.add([{"id": "T-0001", "milestone": None}])                      # M1 written as null: no move
        self.add([{"id": "T-0001", "milestone": "M1"}])


class Item2(Case):
    """Delivery from approved reruns only; the package's diff and the commits outside any task (PA-01, MS11)."""

    def test_item2_a_member_moved_out_and_back_cannot_make_unreviewed_code_deliverable(self):
        self.all_done()
        self.assertIn("Everything is done", self.drive())
        self.commit({"src/calc/add.py": BACKDOOR}, "tidy, outside any task")
        self.move("T-0002", "M2")
        self.rerun()                                                         # M1 = {T-0001}: green, unreviewed
        self.move("T-0002", "M1")
        self.assertIn("counted files changed since the full rerun", delivery(self.root))
        out = self.ordexa("next")[1]
        self.assertIn("Rerun M1", out)                                       # 16.1, the re-close
        self.walk(out)
        self.assertIn("ordexa review milestone M1", self.ordexa("next")[1])
        diff = self.package().split("## Counted diff")[1]
        self.assertIn("if a == 42", diff)
        self.assertIn("Everything is done", self.drive())

    def test_item2_a_commit_between_milestones_is_in_the_next_package(self):
        self.closed()
        self.commit({"src/calc/add.py": BACKDOOR}, "tidy, before T-0002 begins")
        self.finish_t2()
        self.commit({}, "T-0002 closed")
        self.rerun("M2")
        text = self.package("M2")
        outside = self.section(text, "Counted change outside any task")
        self.assertIn("src/calc/add.py", outside)
        self.assertIn("if a == 42", text.split("## Counted diff")[1])

    def test_item2_control_two_milestones_with_no_commit_outside_tasks(self):
        self.closed()
        self.finish_t2()
        self.commit({}, "T-0002 closed")
        self.rerun("M2")
        self.assertIn("- none", self.section(self.package("M2"), "Counted change outside any task"))

    def test_item2_control_one_milestone_diff_starts_at_the_first_begin(self):
        self.all_done()
        self.rerun()
        from ordexa import evidence
        begin = next(r for r in evidence.read_runs(self.root)["T-0001"] if r["phase"] == "begin")
        self.assertIn("## Counted diff from the milestone base {}".format(begin["commit"][:12]), self.package())
        self.assertIn("- none", self.section(self.package(), "Counted change outside any task"))

    def test_item13_control_a_README_commit_after_delivery_asks_for_a_rerun(self):
        self.all_done()
        self.drive()
        self.commit({"README.md": "# calc\n"}, "docs")
        self.assertIn("Rerun M1", self.ordexa("next")[1])
        self.assertIn("finish the docs before the last review", (REPO / "help/milestone.md").read_text("utf-8"))


class Item3(Case):
    """Every approval after a non-self rejection answers the last one (PN-01)."""

    def test_item3_after_an_answered_rejection_the_printed_approval_counts(self):
        self.ready()
        self.rerun()
        self.review(REJECT)
        self.commit({}, "rejected")
        self.review(APPROVE + ("--answers", "RV-0002"))
        self.commit({}, "answered")
        self.assertEqual(self.now(), "CLOSED")
        self.counted_commit()
        self.rerun()
        out = self.ordexa("next")[1]
        self.assertIn("--answers RV-0002", out)
        self.assertIn("--answers RV-0002", self.package().split("Record: ")[1].splitlines()[0])
        refused = self.ordexa("review", "milestone", "M1", *APPROVE, expect=1)[1]
        self.assertIn("I02 --answers - M1 had the rejection RV-0002: an approval answers it", refused)
        hint = next(x.strip()[2:] for x in refused.splitlines() if x.strip().startswith("$ ordexa"))
        import shlex
        self.ordexa(*shlex.split(hint)[1:], expect=0)                         # the printed command counts
        self.assertEqual(self.now(), "CLOSED")

    def test_item3_control_no_rejection_no_answers(self):
        self.ready()
        self.rerun()
        self.assertNotIn("--answers", self.ordexa("next")[1])
        self.assertNotIn("--answers", self.package())

    def test_item3_an_approval_before_the_last_rejection_does_not_count(self):
        self.closed()
        self.review(REJECT)
        self.commit({}, "rejected after the approval")
        self.assertNotEqual(self.now(), "CLOSED")


class Item4(Case):
    """The full-order round's failures run twice more, alone (PN-08, PN-02)."""

    def test_item4_passes_alone_is_never_the_reopen_and_still_fails(self):
        self.all_done()
        self.commit({"tests/test_order.py": ORDER}, "an order-dependent pair")
        out = self.rerun(expect=1)
        self.assertIn("tests/test_order.py::test_c_second failed (2/3 runs passed)", out)
        self.assertIn("passes alone or only sometimes", out)
        step = self.ordexa("next")[1]
        self.assertIn("passes alone or only sometimes: a test that runs before it may leave state behind, or the "
                      "test is flaky: fix it (the test or the code), commit, ordexa close M1.", step)
        self.assertNotIn("reopen", step)
        self.assertNotIn("a pass counts", step)
        self.assertIn("failed (2/3 runs passed)", self.ordexa(*self.then(step).split()[1:], expect=1)[1])
        self.commit({"tests/test_order.py": ORDER.replace("STATE == []", "STATE in ([], [1])")}, "the fix")
        self.assertIn("M1 rerun green", self.ordexa(*self.then(self.ordexa("next")[1]).split()[1:], expect=0)[1])

    def test_item4_a_real_failure_fails_all_three_runs_and_reopens(self):
        self.ready()
        self.commit({"src/calc/add.py": BROKEN}, "add broken outside a task")
        self.assertIn("SC_0001 failed (0/3 runs passed) (T-0001)", self.rerun(expect=1))
        self.assertIn('"reopen":["T-0001"]', self.ordexa("next")[1])

    def test_item4_control_a_test_that_fails_once_goes_green_in_the_next_rerun(self):
        self.all_done()
        marker = os.path.join(tempfile.gettempdir(), "ordexa-once-{}".format(os.getpid()))
        self.commit({"tests/test_once.py": "import os\n\n\ndef test_once():\n    if not os.path.exists({0!r}):\n"
                     "        open({0!r}, 'w').close()\n        assert False\n".format(marker)}, "fails once")
        self.addCleanup(lambda: os.path.exists(marker) and os.unlink(marker))
        self.assertIn("failed (2/3 runs passed)", self.rerun(expect=1))   # the same rerun: still a failure
        self.assertIn("M1 rerun green", self.rerun())


class Item5(Case):
    """A failed rerun says why (PN-03, MS2, MS3, MS7, PA-03)."""

    def test_item5a_close_prints_class_place_and_message_next_class_and_place(self):
        self.ready()
        self.commit({"src/calc/add.py": BROKEN}, "broken")
        out = self.rerun(expect=1)
        self.assertIn("SC_0001 failed (0/3 runs passed) (T-0001): AssertionError: assert -1 == 5", out)  # P2c-1c
        self.assertIn("at tests/test_add.py:", out)
        self.assertIn(": assert -1 == 5", out)
        step = self.ordexa("next")[1]
        self.assertIn("SC_0001: AssertionError at tests/test_add.py:", step)
        self.assertNotIn("assert -1", step)                                   # C11: no message in next or batch lines

    def test_item5b_a_test_file_that_does_not_parse_fails_once_every_task_is_DONE(self):
        self.all_done()
        self.commit({"tests/test_report.py": "def test_report(:\n    pass\n"}, "<<<<<<< leftover")
        out = self.rerun(expect=1)
        self.assertIn("E22 tests/test_report.py - tests/test_report.py failed (0/0 runs passed): SyntaxError", out)
        step = self.ordexa("next")[1]
        self.assertIn("Fix tests/test_report.py:1 (SyntaxError), commit, ordexa close M1.", step)  # by origin (P2c-1c)
        self.commit({"tests/test_report.py": MISC}, "fixed")
        self.assertIn("M1 rerun green", self.ordexa(*self.then(self.ordexa("next")[1]).split()[1:], expect=0)[1])

    def test_item5b_control_listed_while_a_task_is_unfinished(self):
        self.ready()
        self.commit({"tests/test_report.py": "def test_report(:\n    pass\n"}, "leftover")
        self.assertIn("listed: tests/test_report.py (fails while T-0002 is not DONE)", self.rerun())

    def test_item5b_control_an_import_error_in_an_untokenized_test_still_fails(self):
        self.all_done()
        self.commit({"tests/test_legacy.py": "from calc.legacy import parse\n\n\ndef test_legacy():\n"
                     "    assert parse('1') == 1\n"}, "a test of code that is gone")
        self.assertIn("E22 tests/test_legacy.py", self.rerun(expect=1))

    def test_item5c_a_conftest_failing_at_collection_is_fixed_not_reopened(self):
        self.all_done()
        self.commit({"tests/conftest.py": "import helpers_not_written_yet  # noqa\n"}, "a conftest")
        self.rerun(expect=1)
        step = self.ordexa("next")[1]
        self.assertRegex(step, r"Fix tests/conftest.py(:1)? \(ModuleNotFoundError\), commit, ordexa close M1.")
        self.assertNotIn("reopen", step)
        self.commit({"tests/conftest.py": ""}, "conftest fixed")
        self.assertIn("M1 rerun green", self.ordexa(*self.then(self.ordexa("next")[1]).split()[1:], expect=0)[1])

    def test_item5d_inventory_reasons_each_get_their_own_step(self):
        self.all_done()
        skipped = ADD_TEST.replace("    assert", "    import pytest\n    pytest.skip('later')\n    assert")
        cases = (({"tests/test_add.py": skipped}, "was skipped or did not execute at run time: make it run"),
                 ({"tests/test_add2.py": ADD_TEST.replace("test_adds__", "test_adds_again__")},
                  "it is on two tests (tests/test_add.py::test_adds__SC_0001 and "
                  "tests/test_add2.py::test_adds_again__SC_0001): keep one"),
                 ({"tests/test_add.py": "import pytest\n" + ADD_TEST.replace("def test",
                                                                             "@pytest.mark.skip\ndef test")},
                  "has a skip or xfail mark: remove the mark"))
        for files, why in cases:
            self.commit(files, "inventory problem")
            self.assertIn(why, self.rerun(expect=1))
            step = self.ordexa("next")[1]
            self.assertIn(why, step)
            self.assertNotIn("reopen", step)
            if os.path.exists(self.root / "tests/test_add2.py"):
                (self.root / "tests/test_add2.py").unlink()
            self.commit({"tests/test_add.py": ADD_TEST}, "restored")
            then = self.then(self.ordexa("next")[1])                         # the rerun, or R.unrev at a green K
            self.assertTrue(then.startswith(("ordexa close M1", "ordexa review milestone M1")), then)
            if then.startswith("ordexa close"):
                self.assertIn("M1 rerun green", self.ordexa(*then.split()[1:], expect=0)[1])
        (self.root / "tests/test_add.py").unlink()
        self.commit({}, "deleted")
        self.assertIn("no test carries it: restore the token in its test file", self.rerun(expect=1))

    def test_item5e_a_file_only_in_the_working_tree(self):
        self.all_done()
        self.write(".gitignore", (self.root / ".gitignore").read_text("utf-8") + "build/\n")
        self.write("build/version.txt", "1.0\n")
        self.commit({"tests/test_generated.py": "def test_version_file():\n"
                     "    assert open('build/version.txt').read() == '1.0\\n'\n"}, "a test reads a generated file")
        self.rerun(expect=1)
        step = self.ordexa("next")[1]
        self.assertIn("build/version.txt exists only in the working tree (uncommitted or git-ignored): commit it "
                      "(git add -f) or have the test create it.", step)
        self.git("add", "-f", "build/version.txt")
        self.git("commit", "-q", "-m", "committed")
        self.assertIn("M1 rerun green", self.ordexa(*self.then(self.ordexa("next")[1]).split()[1:], expect=0)[1])


class Item6(Case):
    """A test file with tests that the rerun did not collect is listed (PA-07)."""

    def test_item6_collect_ignore_is_listed_in_the_record_and_package(self):
        self.ready()
        self.commit({"tests/test_fmt.py": MISC.replace("== 2", "== 3"),
                     "tests/conftest.py": "collect_ignore = ['test_fmt.py']\n"}, "ignored")
        out = self.rerun()
        self.assertIn("listed: tests/test_fmt.py (has tests but the rerun collected none", out)
        self.assertIn("tests/test_fmt.py: has tests", self.section(self.package(), "Listed, not run or not collected"))

    def test_item6_control_all_skipped_and_helpers_are_not_listed(self):
        self.ready()
        self.commit({"tests/test_later.py": "import pytest\n\n\n@pytest.mark.skip\ndef test_later():\n"
                     "    assert False\n", "tests/helpers.py": "def check(v):\n    assert v\n"}, "skip and helper")
        out = self.rerun()
        self.assertNotIn("test_later", out)
        self.assertNotIn("helpers", out)


class Item7(Case):
    """A milestone name shaped like a task ID is I02 (PA-04, MS6)."""

    def test_item7_task_shaped_names_are_refused(self):
        self.use("TODO")
        for value in ("T-0003", "t-12", "T-0001"):
            self.assertIn("I02", self.add([{"id": "T-0001", "milestone": value}], expect=1)[1], value)

    def test_item7_control_other_names_pass(self):
        self.use("TODO")
        for value in ("T1", "Team-2", "T-1a"):
            self.add([{"id": "T-0001", "milestone": value}])


class Item8(unittest.TestCase):
    """Weak proofs: `not-implemented` exactly, plus the two signals (PN-05)."""

    def test_item8_not_implemented_then_assertion_is_not_weak(self):
        self.assertFalse(milestone.weak_proof("not-implemented, then assertion (green c00000000002)", []))
        self.assertFalse(milestone.weak_proof("assertion", ["assertion (frame not recorded)"]))

    def test_item8_control_not_implemented_and_the_signals_are_weak(self):
        self.assertTrue(milestone.weak_proof("not-implemented", []))
        self.assertTrue(milestone.weak_proof("assertion", ["went green with no src change"]))
        self.assertTrue(milestone.weak_proof("assertion", ["assertion outside the test function (t.py:1)"]))


class Item9(Case):
    """The R.rej reopen names the member that closed last, by record time (PN-06)."""

    def test_item9_the_last_close_by_time(self):
        self.all_done()                                                      # T-0002 closed after T-0001
        self.rerun()
        self.review(REJECT)
        self.commit({}, "rejected")
        self.assertIn('"reopen":["T-0002"]', self.ordexa("next")[1])

    def test_item9_control_the_only_member(self):
        self.ready()
        self.rerun()
        self.review(REJECT)
        self.commit({}, "rejected")
        self.assertIn('"reopen":["T-0001"]', self.ordexa("next")[1])


class Item10(Case):
    """Result-changing code on the members' closes, with the task review's disposition (PA-05)."""

    def test_item10_an_autouse_fixture_and_its_disposition(self):
        self.use("DONE")
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/div/test_div.py": DIV_TEST, "tests/div/conftest.py": "import pytest\n\n\n"
                     "@pytest.fixture(autouse=True)\ndef _quiet():\n    yield\n"}, "red 2 with an autouse fixture")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green 2")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0002", expect=0)
        self.approve("T-0002", extra=("--dispose", "autouse:_quiet@tests/div/conftest.py=harmless, it only yields"))
        self.commit({}, "approved 2")
        self.ordexa("close", "T-0002", expect=0)
        self.rerun()
        code = self.section(self.package(), "Result-changing code on the members' closes")
        self.assertIn("- autouse:_quiet@tests/div/conftest.py (T-0002): harmless, it only yields", code)
        self.assertNotIn("T-0001", code)                                     # control: no such code on T-0001

    def test_item10_the_a2_limit_is_stated(self):
        self.assertIn("even a comment, silences", " ".join((REPO / "help/failures.md").read_text("utf-8").split()))


@unittest.skipUnless(PYTHON, "set ORDEXA_TEST_PYTHON to a Python with pytest to run the building tests")
class Item11(unittest.TestCase):
    """(a1) counts closures and the same-named function of a decorator without wraps as the test's own (PN-07,
    PA-06); fixtures, teardowns, module level and helpers stay marked (MS4)."""

    FORMS = """
        import pytest
        from helpers import check
        def plain(f):
            def inner(*a, **k):
                return f(*a, **k)
            inner.__name__ = f.__name__
            return inner
        @pytest.fixture
        def teardown_fails():
            yield 1
            assert False
        def local_helper(v):
            assert v == 1
        def test_closure():
            def check_slug(v):
                assert v == 1
            check_slug(2)
        @plain
        def test_plain_decorator():
            assert 1 == 2
        def test_teardown(teardown_fails):
            pass
        def test_helper_other_file():
            check(2)
        def test_helper_same_file():
            local_helper(2)
        """

    def test_item11_closures_and_plain_decorators_are_the_test_s_own(self):
        with tempfile.TemporaryDirectory() as root:
            for rel, text in (("pytest.ini", "[pytest]\npythonpath = src\n"), ("src/calc/__init__.py", ""),
                              ("tests/helpers.py", "def check(v):\n    assert v == 1\n"),
                              ("tests/test_forms.py", textwrap.dedent(self.FORMS))):
                os.makedirs(os.path.dirname(os.path.join(root, rel)) or root, exist_ok=True)
                with open(os.path.join(root, rel), "w", encoding="utf-8") as handle:
                    handle.write(text)

            class Classes:
                scopes = []

                def of(self, path):
                    return "src" if path.startswith("src/") else "test"
            run = runner.Runner(root, {"python": PYTHON})
            frames = runner.project_frames(root, Classes())
            items, _report, scope = runner.collect(run, root, [], frames)
            by = {i["nodeid"]: i for i in items}
            rounds, _argvs, _meta = runner.execute(run, root, by, {})
            results = runner.summarize(by, rounds, scope, frames)
        own = {k.rpartition("::")[2]: (v["class"], v.get("own")) for k, v in results.items()}
        self.assertEqual(own["test_closure"], ("ASSERTION", True))
        self.assertEqual(own["test_plain_decorator"], ("ASSERTION", True))
        for name in ("test_teardown", "test_helper_other_file", "test_helper_same_file"):
            self.assertEqual(own[name], ("ASSERTION", False), name)           # still marked

    def test_item11_the_weak_section_says_what_to_check(self):
        text = (REPO / "ordexa/milestone.py").read_text("utf-8")
        self.assertIn("Check: would this test fail on a wrong implementation of its scenario?", text)


class Item12(Case):
    """The header's environment, the effective risk, and 3 runs after any milestone's failure (PN-09, PA-08)."""

    def test_item12_environment_line_and_effective_risk(self):
        self.all_done()
        self.rerun()
        text = self.package()
        self.assertRegex(text.splitlines()[2], r"\(python \d+\.\d+\.\d+, pytest \d+\.\d+")
        self.assertIn("| T-0002 | ", text)
        row = next(x for x in text.splitlines() if x.startswith("| T-0002 |"))
        self.assertEqual(row.split(" | ")[2], "high")                          # the card's risk
        row = next(x for x in text.splitlines() if x.startswith("| T-0001 |"))
        self.assertEqual(row.split(" | ")[2], "normal")                        # control

    def test_item12_an_untokenized_failure_in_another_milestone_runs_three_times(self):
        self.all_done()
        self.move("T-0002", "M2")
        self.commit({"tests/test_misc.py": MISC.replace("== 2", "== 3")}, "fails")
        self.rerun("M2", expect=1)
        self.commit({"tests/test_misc.py": MISC}, "fixed")
        self.rerun("M1")
        newest = [r for r in milestone_records(self.root) if r["task"] == "M1"][-1]
        self.assertEqual(newest["results"]["tests/test_misc.py::test_parse"]["runs"], 3)
        self.assertEqual(newest["results"]["SC_0001"]["runs"], 1)              # control: never failed


class Item14(Case):
    """Two package lines: the src question and the MUST requirements tested only at the unit layer."""

    def test_item14_the_two_lines(self):
        self.ready()
        self.rerun()
        check = self.package().split("## What to check")[1].split("### Weak")[0]
        self.assertIn("Does src hold placeholders, hard-coded answers, or mocks standing in for real behaviour?",
                      check)
        self.assertRegex(check, r"MUST requirements whose scenarios are all `unit` layer[^\n]*: (R-\d+|none)")

    def test_item14_control_a_requirement_with_an_integration_scenario_is_not_listed(self):
        self.use("DONE")
        from ordexa.coord import Context
        task = [Context(self.root).ledger.get("task", "T-0001")]
        self.assertEqual(milestone.unit_only(Context(self.root).ledger, task), ["R-0001"])
        self.add([{"kind": "scenario", "requirement": "R-0001", "title": "整条流程", "layer": "integration",
                   "given": "a=1, b=1", "when": "调用 add", "then": "返回 2"}])
        self.add([{"id": "T-0002", "scenarios": ["SC-0002", "SC-0003"]}])  # held by a live task (P2c-1c item 10)
        self.assertEqual(milestone.unit_only(Context(self.root).ledger, task), [])

