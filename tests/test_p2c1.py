"""P2c-1 (PLAN v4.30 §8 "P2c-1 细则", docs/design/P2c.md Part 1): milestones, the full rerun and its review, the RED
proof signals, the delivery status. One regression and one quiet control per rule; the walks W1-W16 (S3-Q48..Q63)
and the S4 cells use only commands that ``next`` or a refusal prints."""
import json
import os
import sys
import tempfile
import textwrap
import unittest

from build_support import DIV_SRC, DIV_TEST, PYTHON
from state_support import ADD_SRC, ADD_TEST
from support import REPO
from test_p2b1 import P2b1Case

sys.path.insert(0, str(REPO))
from ordexa import milestone, runner  # noqa: E402

APPROVE = ("--verdict", "approve", "--channel", "chat", "--by", "fresh-session", "--quote", "看过了，可以")
REJECT = ("--verdict", "reject", "--channel", "chat", "--by", "fresh-session", "--quote", "测试太弱")
MISC = "from calc.add import add\n\n\ndef test_parse():\n    assert add(1, 1) == 2\n"


class MilestoneCase(P2b1Case):
    """From the DONE template: T-0001 DONE in M1, T-0002 TODO."""

    def now(self, name="M1"):
        from ordexa import history
        from ordexa.coord import Context
        ctx = Context(self.root)
        hists = history.all_histories(ctx)
        return milestone.state(ctx, name, hists)[0]

    def ready(self):
        """M1 holds T-0001 (DONE) alone: READY, nothing rerun yet."""
        self.use("DONE")
        self.add([{"id": "T-0002", "milestone": "M2"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "T-0002 in M2")
        self.assertEqual(self.now(), "R.norun")

    def rerun(self, name="M1", expect=0):
        return self.ordexa("close", name, expect=expect)[1]

    def review(self, args=APPROVE, name="M1", expect=0):
        self.ordexa("next")  # writes the package
        return self.ordexa("review", "milestone", name, *args, expect=expect)[1]

    def closed(self):
        self.ready()
        self.rerun()
        self.review()
        self.commit({}, "approved")
        self.assertEqual(self.now(), "CLOSED")

    def all_done(self):
        """Both tasks DONE in M1 (T-0002 reviewed: high risk)."""
        self.use("DONE")
        self.finish_t2()
        self.commit({}, "T-0002 closed")

    def then(self, out):
        return next(x for x in out.splitlines() if x.startswith("Then:"))[6:].strip()

    def drive(self, limit=8):
        """Follow next: reruns, packages and reviews (approve), and walk() for everything else; stop at the end."""
        for _ in range(limit):
            out = self.ordexa("next")[1]
            if "Everything is done" in out:
                return out
            then = self.then(out)
            if then.startswith("ordexa review milestone"):
                name = then.split()[3]
                rejection = then.split("--answers ")[1].split()[0] if "--answers" in then else None
                self.ordexa("review", "milestone", name, *APPROVE, *(("--answers", rejection) if rejection else ()),
                            expect=0)
            elif then.startswith("ordexa close M"):
                self.ordexa(*then.split()[1:])
            else:
                self.walk(out)
        return self.ordexa("next")[1]


class Fields(MilestoneCase):
    """Item 2: the milestone field and its I02s (§1.2.1)."""

    def test_item2_bad_names_case_twins_and_task_IDs_are_refused(self):
        self.use("TODO")
        for value, why in (("M 1", "letters, digits"), ("m1", "only by case"), ("t-0001", "is shaped like a task ID")):
            if value == "m1":
                self.add([{"id": "T-0002", "milestone": "M1"}])
            out = self.add([{"id": "T-0001", "milestone": value}], expect=1)[1]
            self.assertIn(why, out)
        self.add([{"id": "T-0001", "milestone": "Phase_2-a"}])               # a valid name passes

    def test_item2_a_milestone_edit_on_a_DONE_task_passes_add(self):
        self.use("DONE")
        self.add([{"id": "T-0001", "milestone": "M2"}])                      # no redirect to an amendment
        out = self.add([{"id": "T-0001", "outcome": "加法（改）"}], expect=1)[1]  # control: a behaviour edit still is
        self.assertIn("T-0001 is DONE and this batch changes it", out)

    def test_item2_C6_moving_a_task_out_of_a_rejected_milestone(self):
        self.ready()
        self.rerun()
        self.review(REJECT)
        self.commit({}, "rejected")
        out = self.add([{"id": "T-0001", "milestone": "M9"}], expect=1)[1]
        self.assertIn("M1 has the open rejection RV-0002: answer it first (ordexa next)", out)
        self.assertIn("RV-0002 rejected M1", self.ordexa("next")[1])           # the hint leads to R.rej


@unittest.skipUnless(PYTHON, "set ORDEXA_TEST_PYTHON to a Python with pytest to run the building tests")
class Signals(unittest.TestCase):
    """Item 7 (a1): the plugin marks an assertion outside the test function; honest forms read plain assertion."""

    FORMS = """
        import functools, unittest, pytest
        from unittest import mock
        from calc.x import boom
        from helpers import check
        @pytest.fixture
        def setup_fails():
            assert False
        @pytest.fixture
        def teardown_fails():
            yield 1
            assert False
        def test_fixture_setup(setup_fails):
            pass
        def test_teardown(teardown_fails):
            pass
        def test_helper_other_file():
            check(2)
        def test_in_function():
            assert 1 == 2
        def test_escapes_raises():
            with pytest.raises(ValueError):
                boom()
        def deco(f):
            @functools.wraps(f)
            def inner(*a, **k):
                return f(*a, **k)
            return inner
        @deco
        def test_wrapped():
            assert 1 == 2
        @mock.patch("calc.x.boom")
        def test_patched(m):
            assert 1 == 2
        @pytest.mark.parametrize("v", [1, 2])
        def test_param(v):
            assert v == 0
        async def test_async():
            assert 1 == 2
        class TestUnit(unittest.TestCase):
            def test_unit(self):
                self.assertEqual(1, 2)
        """
    CONFTEST = """
        import asyncio, inspect, pytest
        @pytest.hookimpl(tryfirst=True)
        def pytest_pyfunc_call(pyfuncitem):
            if inspect.iscoroutinefunction(pyfuncitem.obj):
                asyncio.run(pyfuncitem.obj(**{a: pyfuncitem.funcargs[a] for a in pyfuncitem._fixtureinfo.argnames}))
                return True
        """

    def test_item7_signal_a1_marks_fixture_teardown_module_and_helper_only(self):
        with tempfile.TemporaryDirectory() as root:
            for rel, text in (("pytest.ini", "[pytest]\npythonpath = src\n"), ("src/calc/__init__.py", ""),
                              ("src/calc/x.py", "def boom():\n    raise TypeError('bad')\n"),
                              ("tests/helpers.py", "def check(v):\n    assert v == 1\n"),
                              ("tests/conftest.py", textwrap.dedent(self.CONFTEST)),
                              ("tests/test_forms.py", textwrap.dedent(self.FORMS)),
                              ("tests/test_module.py", "assert False\ndef test_mod():\n    pass\n")):
                os.makedirs(os.path.dirname(os.path.join(root, rel)) or root, exist_ok=True)
                with open(os.path.join(root, rel), "w", encoding="utf-8") as handle:
                    handle.write(text)

            class Classes:
                scopes = ["src/calc/x.py"]

                def of(self, path):
                    return "src" if path.startswith("src/") else "test"
            run = runner.Runner(root, {"python": PYTHON})
            frames = runner.project_frames(root, Classes())
            items, _report, scope = runner.collect(run, root, ["src/calc/x.py"], frames)
            by = {i["nodeid"]: i for i in items}
            rounds, _argvs, _meta = runner.execute(run, root, by, {})
            results = runner.summarize(by, rounds, scope, frames)
        own = {k.rpartition("::")[2]: (v["class"], v.get("own")) for k, v in results.items()}
        for name in ("test_fixture_setup", "test_teardown", "test_helper_other_file", "test_mod"):
            self.assertEqual(own[name], ("ASSERTION", False), name)               # marked
        for name in ("test_in_function", "test_escapes_raises", "test_wrapped", "test_patched", "test_param",
                     "test_async", "test_unit"):
            self.assertEqual(own[name], ("ASSERTION", True), name)                # plain assertion
        self.assertTrue(results["tests/test_forms.py::test_helper_other_file"]["inner"].startswith("tests/helpers.py"))


class FakeHistory:
    def __init__(self, records):
        self.on = records

    def last(self, *phases, ok=None):
        return next((r for r in reversed(self.on) if r["phase"] in phases and (ok is None or r.get("ok") == ok)), None)


class Proofs(unittest.TestCase):
    """Item 7: the five proof kinds and signal (a2), from constructed histories."""

    def red(self, seq, cls, **extra):
        return dict({"phase": "red", "ok": True, "seq": seq, "commit": "c%011d" % seq, "required": ["SC_0001"],
                     "results": {"SC_0001": {"class": cls, "own": True}}}, **extra)

    def test_item7_the_five_kinds(self):
        kinds = {
            "assertion": [self.red(1, "ASSERTION")],
            "not-implemented": [self.red(1, "NOT_IMPLEMENTED")],
            "unproven": [self.red(1, None, unproven=["SC_0001"])],
            "counterexample (c00000000009)": [self.red(1, None, beaten={"SC_0001": ["c00000000009"]})],
            "not-implemented, then assertion (green c00000000002)": [self.red(1, "NOT_IMPLEMENTED"), {
                "phase": "green", "ok": False, "seq": 2, "commit": "c%011d" % 2,
                "results": {"SC_0001": {"class": "ASSERTION"}}}]}
        for kind, records in kinds.items():
            self.assertEqual(milestone.proofs(FakeHistory(records))["SC_0001"][0], kind)

    def test_item7_signal_a2_went_green_with_no_src_change(self):
        close = {"phase": "close", "ok": True, "seq": 9, "commit": "c9"}
        quiet = FakeHistory([self.red(1, "ASSERTION"), {"phase": "green", "ok": True, "seq": 2, "src_changed": True},
                             close])
        loud = FakeHistory([self.red(1, "ASSERTION"), {"phase": "green", "ok": True, "seq": 2,
                                                         "src_changed": False}, close])
        self.assertEqual(milestone.signals(quiet, "SC_0001"), [])               # control: src changed
        self.assertEqual(milestone.signals(loud, "SC_0001"), ["went green with no src change"])
        outside = FakeHistory([dict(self.red(1, "ASSERTION"), results={"SC_0001": {
            "class": "ASSERTION", "own": False, "inner": "tests/conftest.py:4"}}), {
            "phase": "green", "ok": True, "seq": 2, "src_changed": True}, close])
        self.assertEqual(milestone.signals(outside, "SC_0001"),
                         ["assertion outside the test function (tests/conftest.py:4)"])


HOLD = {"kind": "decision", "class": "process", "hold": True, "channel": "chat", "quote": "停", "text": "pause"}


class Events(MilestoneCase):
    """The events of design §1.11's S4 table, each applied to a milestone in a given state."""

    def member_reopened(self):
        self.reopen_t1()

    def stale_only(self):
        """An amendment that marks T-0001 STALE (a description change)."""
        self.batch([{"id": "T-0001", "outcome": "加法（只改描述）"}, {"kind": "amendment", "reason": "描述"}])
        self.ordexa("amend", "propose", "--from", "ordexa.batch.jsonl", expect=0)
        self.ordexa("amend", "apply", expect=0)
        self.ordexa("plan", expect=0)
        self.commit({}, "amendment")

    def counted_commit(self):
        self.commit({"tests/test_misc.py": MISC}, "an untokenized test, no task in progress")

    def hold(self):
        self.add([HOLD])
        self.ordexa("plan", expect=0)
        self.commit({}, "hold")

    def move(self, task, name):
        self.add([{"id": task, "milestone": name}])
        self.ordexa("plan", expect=0)
        self.commit({}, "{} in {}".format(task, name))

    def source_update(self):
        prd = self.root / "PRD.md"
        prd.write_text(prd.read_text("utf-8") + "\n- 备注：仅整数。\n", encoding="utf-8")
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)

    def environment(self):
        self.ordexa("init", "--python", sys.executable)
        self.commit({}, "another interpreter")


class Cells(Events):
    """S4-O1..C11 and S0-P11, P13 (design §1.11)."""

    def test_S4_O1_close_with_members_not_DONE(self):
        self.use("DONE")
        out = self.rerun(expect=1)
        self.assertIn("E22 M1 - members not DONE: T-0002 (TODO)", out)
        self.assertIn("ordexa begin T-0002", self.ordexa("next")[1])          # the hint: the member's step

    def test_E22_members_not_DONE_then_the_member_step(self):
        self.test_S4_O1_close_with_members_not_DONE()
        self.assertIn(self.walk(self.ordexa("next")[1]), ("ok", "wait"))    # begin is accepted

    def test_S4_O2_approve_while_OPEN(self):
        self.use("DONE")
        out = self.ordexa("review", "milestone", "M1", *APPROVE, expect=1)[1]
        self.assertIn("E16 M1 - no review package yet", out)

    def test_S4_O3_reject_while_OPEN_is_recorded_with_K(self):
        self.use("DONE")
        self.ordexa("review", "milestone", "M1", *REJECT, expect=0)
        self.assertEqual(sorted(self.ledger("review")[-1]["key"]), ["amendments", "closes", "env", "members", "tree"])

    def test_S4_O4_a_member_reopened_stays_OPEN(self):
        self.use("DONE")
        self.member_reopened()
        self.assertEqual(self.now(), "OPEN")

    def test_S4_O5_the_last_member_close_makes_it_READY(self):
        self.all_done()
        self.assertEqual(self.now(), "R.norun")

    def test_S4_O6_the_member_set_changes(self):
        self.use("DONE")
        self.add([{"id": "T-0002", "milestone": "M2"}])
        self.assertEqual((self.now(), self.now("M2")), ("R.norun", "OPEN"))

    def test_S4_O7_a_counted_commit_has_no_effect(self):
        self.use("DONE")
        self.counted_commit()
        self.assertEqual(self.now(), "OPEN")

    def test_S4_O8_a_STALE_only_amendment(self):
        self.use("DONE")
        self.stale_only()
        self.assertEqual(self.now(), "OPEN")

    def test_S4_O9_project_HOLD(self):
        self.use("DONE")
        self.hold()
        self.assertIn("S01", self.rerun(expect=1))
        self.assertEqual(self.now(), "OPEN")

    def test_S4_O10_a_source_update(self):
        self.use("DONE")
        self.source_update()
        self.assertEqual(self.now(), "OPEN")
        self.assertIn("State: INTAKE", self.ordexa("next")[1])

    def test_S4_O11_an_environment_change(self):
        self.use("DONE")
        self.environment()
        self.assertEqual(self.now(), "OPEN")

    def test_S4_R1_close_reruns_then_nothing_to_rerun(self):
        self.ready()
        self.assertIn("M1 rerun green", self.rerun())
        self.assertEqual(self.now(), "R.unrev")
        self.assertIn("nothing to rerun", self.rerun())
        self.assertEqual(len(milestone_refs(self.root)), 1)                  # no second record

    def test_S4_R2_approve(self):
        self.ready()
        self.assertIn("I02", self.ordexa("review", "milestone", "M1", *APPROVE, expect=1)[1].replace("E16", "I02"))
        self.rerun()
        self.review()
        self.assertEqual(self.now(), "CLOSED")

    def test_S4_R2_with_a_rejection_open_approve_needs_answers(self):
        self.ready()
        self.rerun()
        self.review(REJECT)
        self.commit({}, "rejected")
        self.ordexa("next")
        out = self.ordexa("review", "milestone", "M1", *APPROVE, expect=1)[1]
        self.assertIn("--answers RV-0002", out)                               # the refusal prints the command
        command = next(x for x in out.splitlines() if x.strip().startswith("$ "))[4:]
        self.ordexa(*__import__("shlex").split(command)[1:], expect=0)
        self.assertEqual(self.now(), "CLOSED")

    def test_S4_R3_reject(self):
        self.ready()
        self.rerun()
        self.review(REJECT)
        self.assertEqual(self.now(), "R.rej")

    def test_S4_R4_a_member_reopened(self):
        self.ready()
        self.member_reopened()
        self.assertEqual(self.now(), "OPEN")

    def test_S4_R5_a_task_close_changes_K(self):
        self.ready()
        self.rerun()
        self.finish_t2()                                                     # T-0002 (M2) closes
        self.commit({}, "T-0002")
        self.assertEqual(self.now(), "R.norun")

    def test_S4_R6_the_member_set_changes(self):
        self.all_done()
        self.move("T-0002", "M2")
        self.rerun()
        self.move("T-0002", "M1")
        self.assertEqual(self.now(), "R.norun")

    def test_S4_R7_a_counted_commit(self):
        self.ready()
        self.rerun()
        self.counted_commit()
        self.assertEqual(self.now(), "R.norun")

    def test_S4_R8_a_STALE_only_amendment_is_covered_by_the_rerun(self):
        self.ready()
        self.rerun()
        self.stale_only()
        self.assertEqual(self.now(), "R.norun")
        self.rerun()
        self.assertTrue(all(a.get("_covered") for a in amendments(self.root)))

    def test_S4_R9_project_HOLD(self):
        self.ready()
        self.hold()
        self.assertIn("S01", self.rerun(expect=1))
        self.ordexa("review", "milestone", "M1", *REJECT, expect=0)          # reviews are recorded
        self.assertIn("HOLD", self.ordexa("next")[1])

    def test_S4_R10_a_source_update(self):
        self.ready()
        self.source_update()
        self.assertIn("E14", self.rerun(expect=1))                          # step 2 (views, scope) refuses
        self.assertIn("State: INTAKE", self.ordexa("next")[1])

    def test_S4_R11_an_environment_change(self):
        self.ready()
        self.rerun()
        self.environment()
        self.assertEqual(self.now(), "R.norun")

    def test_S4_C1_close_says_already_CLOSED(self):
        self.closed()
        self.assertIn("M1 is CLOSED at", self.rerun())

    def test_S4_C2_another_approval_is_recorded(self):
        self.closed()
        self.review()
        self.assertEqual(self.now(), "CLOSED")

    def test_S4_C3_reject(self):
        self.closed()
        self.review(REJECT)
        self.assertEqual(self.now(), "R.rej")

    def test_S4_C4_a_member_reopened(self):
        self.closed()
        self.member_reopened()
        self.assertEqual(self.now(), "OPEN")

    def test_S4_C5_another_task_s_close_keeps_it_CLOSED(self):
        self.closed()
        self.finish_t2()
        self.assertEqual(self.now(), "CLOSED")

    def test_S4_C6_the_member_set_changes(self):
        self.closed()
        self.finish_t2()
        self.move("T-0002", "M1")
        self.assertEqual(self.now(), "R.norun")

    def test_S4_C7_a_counted_commit_keeps_it_CLOSED(self):
        self.closed()
        self.counted_commit()
        self.assertEqual(self.now(), "CLOSED")

    def test_S4_C8_a_STALE_only_amendment_keeps_it_CLOSED(self):
        self.closed()
        self.stale_only()
        self.assertEqual(self.now(), "CLOSED")

    def test_S4_C9_project_HOLD(self):
        self.closed()
        self.hold()
        self.assertIn("S01", self.rerun(expect=1))
        self.assertEqual(self.now(), "CLOSED")

    def test_S4_C10_a_source_update(self):
        self.closed()
        self.source_update()
        self.assertEqual(self.now(), "CLOSED")
        self.assertIn("scope not ready", delivery(self.root))  # the pending step (P2d-0 item 8)

    def test_S4_C11_an_environment_change_keeps_it_CLOSED(self):
        self.closed()
        self.environment()
        self.assertEqual(self.now(), "CLOSED")

    def test_S0_P11_every_task_DONE_gives_the_milestone_steps_then_16(self):
        self.all_done()
        self.assertIn("Rerun M1", self.ordexa("next")[1])
        self.assertIn("Everything is done", self.drive())

    def test_S0_P13_a_counted_commit_with_every_task_DONE_needs_a_new_rerun(self):
        self.all_done()
        self.drive()
        self.counted_commit()
        out = self.ordexa("next")[1]
        self.assertIn("Rerun M1", out)
        self.assertIn("counted files changed since the full rerun", out)
        self.assertIn("Everything is done", self.drive())


def milestone_refs(root):
    import subprocess
    out = subprocess.run(["git", "for-each-ref", "--format=%(refname)", "refs/ordexa/milestones/"], cwd=str(root),
                         capture_output=True, text=True).stdout
    return out.split()


def amendments(root):
    from ordexa import history
    from ordexa.coord import Context
    ctx = Context(root)
    history.all_histories(ctx)
    return ctx.ledger.of("amendment")


def delivery(root):
    from ordexa import history
    from ordexa.coord import Context
    ctx = Context(root)
    return milestone.delivery(ctx, history.all_histories(ctx))


BROKEN = "def add(a, b):\n    return a - b\n"
FLAKY = ("import os\nimport tempfile\n\nfrom calc.add import add\n\n\ndef test_adds__SC_0001():\n"
         "    marker = os.path.join(tempfile.gettempdir(), \"ordexa-flaky-{}\")\n    if not os.path.exists(marker):\n"
         "        open(marker, \"w\").close()\n        assert False\n    assert add(2, 3) == 5\n")


class Walks(Events):
    """W1-W16 (S3-Q48..Q63): every command is one that next or a refusal prints."""

    def reopened_rework(self, task="T-0001", src=ADD_SRC):
        """15r: begin again, RED (owed, passes), the fix, green, submit, close."""
        out = self.ordexa("next")[1]
        self.assertIn("ordexa begin " + task, out)
        self.walk(out)
        self.commit({"src/calc/add.py" if task == "T-0001" else "src/calc/div.py": src}, "the fix")
        for _ in range(8):
            out = self.ordexa("next")[1]
            if "Rerun M" in out or "Everything is done" in out:
                return out
            then = self.then(out)
            if then.startswith("ordexa review task"):
                self.approve(task)
                self.commit({}, "approved")
            elif then.startswith(("ordexa run", "ordexa submit", "ordexa close T")):
                self.ordexa(*then.split(",")[0].split()[1:])                 # the fix is committed: run it
            else:
                self.walk(out)
        return self.ordexa("next")[1]

    def test_S3_Q48_W1_a_tokenized_failure_then_rework(self):
        self.ready()
        self.commit({"src/calc/add.py": BROKEN}, "add broken outside a task")
        self.assertIn("E22 tests/test_add.py::test_adds__SC_0001 - SC_0001 failed", self.rerun(expect=1))
        out = self.ordexa("next")[1]
        self.assertIn('{"kind":"amendment","reason":"M1 rerun failed: SC_0001","reopen":["T-0001"]}', out)
        self.walk(out)                                                       # amend propose, apply
        self.assertIn("Rerun M1", self.reopened_rework())                     # K changed: R.norun
        self.assertEqual(self.now(), "R.norun")
        self.drive(4)
        self.assertEqual(self.now(), "CLOSED")

    def test_S3_Q48_W1_the_flaky_route(self):
        self.ready()
        self.commit({"tests/test_add.py": FLAKY.format(os.getpid())}, "a test that fails once")
        self.assertIn("SC_0001 failed (2/3 runs passed) (T-0001)", self.rerun(expect=1))  # still a failure (P2c-1b)
        self.assertIn("SC_0001 passes alone or only sometimes", self.ordexa("next")[1])
        self.assertIn("M1 rerun green", self.rerun())                         # 3 runs now: the marker exists
        self.ordexa("next")
        package = (self.root / ".ordexa/local/review/M1.md").read_text("utf-8")
        self.assertIn("SC_0001", package.split("## Earlier failed reruns of M1")[1])
        self.ordexa("review", "milestone", "M1", *APPROVE, expect=0)
        self.assertEqual(self.now(), "CLOSED")

    def test_S3_Q49_W2_an_untokenized_failure_with_every_task_DONE(self):
        self.all_done()
        self.commit({"tests/test_misc.py": MISC.replace("== 2", "== 3")}, "a failing untokenized test")
        self.rerun(expect=1)
        out = self.ordexa("next")[1]
        self.assertIn("Fix tests/test_misc.py::test_parse (the code or the test), commit, then ordexa close M1.", out)
        self.assertNotIn('"reopen"', out.split("Write:")[1])                # never a guessed reopen
        self.assertEqual(self.ordexa("next")[1], out)                         # nothing fixed: the same honest step
        self.commit({"tests/test_misc.py": MISC}, "fixed")
        self.assertIn("Everything is done", self.drive())

    def test_S3_Q50_W3_future_work_in_an_earlier_milestone_is_listed(self):
        self.ready()
        self.commit({"tests/test_div_later.py": "from calc.div import div\n\n\ndef test_render():\n"
                     "    assert div(4, 2) == 2\n"}, "a test for T-0002's future work")
        out = self.rerun()
        self.assertIn("listed: tests/test_div_later.py (fails while T-0002 is not DONE)", out)  # the file (P2c-1b)
        self.review()
        self.assertEqual(self.now(), "CLOSED")

    def test_S3_Q51_W4_rejection_then_re_review(self):
        self.ready()
        self.rerun()
        self.review(REJECT)
        self.commit({}, "rejected")
        out = self.ordexa("next")[1]
        self.assertIn('Write: ordexa.batch.jsonl with only {"kind":"amendment","reason":"RV-0002","reopen":["T-0001"]}',
                      out)
        self.assertIn("--answers RV-0002", out)
        self.ordexa("review", "milestone", "M1", *APPROVE, "--answers", "RV-0002", expect=0)
        self.assertEqual(self.now(), "CLOSED")

    def test_S3_Q51_W4_relay_with_no_package(self):
        self.ready()
        self.ordexa("review", "milestone", "M1", *REJECT, expect=0)
        self.commit({}, "rejected without a rerun")
        out = self.ordexa("next")[1]
        self.assertIn("Rerun M1", out)
        rejection = self.ledger("review")[-1]["id"]
        self.assertIn("{} rejected it: after the rerun, rework or have it reviewed again.".format(rejection), out)
        self.rerun()
        self.assertIn('"reason":"{}"'.format(rejection), self.ordexa("next")[1])  # R.rej with an ok record

    def test_S3_Q51_W4_rework_after_a_rejection(self):
        self.ready()
        self.rerun()
        self.review(REJECT)
        self.commit({}, "rejected")
        self.walk(self.ordexa("next")[1])                                    # the amendment reopening T-0001
        self.assertIn("Rerun M1", self.reopened_rework())
        self.rerun()
        out = self.ordexa("next")[1]
        self.assertIn("--answers RV-0002", out)                               # R.unrev carries --answers
        self.ordexa("review", "milestone", "M1", *APPROVE, "--answers", "RV-0002", expect=0)
        self.assertEqual(self.now(), "CLOSED")

    def test_S3_Q52_W5_an_import_of_an_uncommitted_file(self):
        self.ready()
        self.write(".gitignore", (self.root / ".gitignore").read_text("utf-8") + "tests/local_data.py\n")
        self.write("tests/local_data.py", "VALUE = 2\n")
        self.commit({"tests/test_local.py": "from local_data import VALUE\n\n\ndef test_local():\n"
                     "    assert VALUE == 2\n"}, "a test needs an ignored file")
        self.rerun(expect=1)
        out = self.ordexa("next")[1]
        self.assertIn("those files committed (git add -f if git-ignored)", out)
        self.git("add", "-f", "tests/local_data.py")
        self.git("commit", "-q", "-m", "committed")
        self.assertIn("M1 rerun green", self.rerun())

    def test_S3_Q52_W5_a_DONE_test_deleted_after_the_last_close(self):
        self.ready()
        (self.root / "tests/test_add.py").unlink()
        self.commit({}, "test deleted")
        self.assertIn("SC_0001 (T-0001): no test carries it: restore the token in its test file", self.rerun(
            expect=1))                                                       # its reason, never the reopen (P2c-1b)
        out = self.ordexa("next")[1]
        self.assertIn("no test carries it: restore the token in its test file", out)
        self.commit({"tests/test_add.py": ADD_TEST}, "restored")
        self.assertIn("M1 rerun green", self.rerun())

    def test_S3_Q52_W5_a_module_loaded_from_outside_the_checkout(self):
        self.ready()
        outside = self.root.parent / "elsewhere"
        (outside / "calc").mkdir(parents=True, exist_ok=True)
        (outside / "calc/__init__.py").write_text("", encoding="utf-8")
        (outside / "calc/add.py").write_text(ADD_SRC, encoding="utf-8")
        self.commit({"tests/conftest.py": "import sys\nsys.path.insert(0, {!r})\n".format(str(outside))},
                    "a conftest that puts a path first")
        self.rerun(expect=1)
        self.assertIn("fix the test config", self.ordexa("next")[1])
        self.commit({"tests/conftest.py": ""}, "config fixed")
        self.assertIn("M1 rerun green", self.rerun())

    def test_S3_Q53_W6_the_owner_is_in_another_milestone(self):
        self.all_done()
        self.move("T-0002", "M2")
        self.drive(6)
        self.assertEqual((self.now(), self.now("M2")), ("CLOSED", "CLOSED"))
        self.commit({"src/calc/div.py": "def div(a, b):\n    return a / b\n"}, "div broken outside a task")
        self.assertIn("SC_0002 failed", self.rerun("M2", expect=1))
        out = self.ordexa("next")[1]
        self.assertIn('"reopen":["T-0002"]', out)
        self.walk(out)
        self.assertEqual((self.now(), self.now("M2")), ("CLOSED", "OPEN"))
        self.assertIn("ordexa begin T-0002", self.ordexa("next")[1])         # 15r first

    def test_S3_Q54_W7_changes_after_a_failure_end_R_fail(self):
        self.ready()
        self.commit({"src/calc/add.py": BROKEN}, "broken")
        self.rerun(expect=1)
        self.assertEqual(self.now(), "R.fail")
        self.environment()
        self.assertEqual(self.now(), "R.norun")
        self.stale_only()
        self.assertEqual(self.now(), "R.norun")

    def test_S3_Q55_W8_a_DONE_test_weakened_outside_any_task(self):
        self.ready()
        self.commit({"tests/test_add.py": ADD_TEST.replace("== 5", "!= 4")}, "weakened")
        out = self.rerun()
        self.assertIn("E17 keys (accepted tests changed outside a task): SC_0001", out)
        self.ordexa("next")
        self.assertIn("- E17 key SC_0001", (self.root / ".ordexa/local/review/M1.md").read_text("utf-8"))

    def test_S3_Q56_W9_an_uncovered_amendment_re_closes_with_the_old_approval(self):
        self.all_done()
        self.drive()
        self.stale_only()
        out = self.ordexa("next")[1]
        self.assertIn("Rerun M1", out)
        self.assertIn("not covered by a full rerun", out)
        self.rerun()
        self.assertEqual(self.now(), "CLOSED")                                # the old approval binds
        self.assertIn("Everything is done", self.ordexa("next")[1])

    def test_S3_Q57_W10_an_uncommitted_counted_change_at_the_review_step(self):
        self.ready()
        self.rerun()
        self.write("tests/test_misc.py", MISC)
        out = self.ordexa("next")[1]
        self.assertIn("Commit everything first", out)
        self.walk(out)                                                       # commit, then K changed: the rerun
        self.assertEqual(len(milestone_refs(self.root)), 2)
        self.assertIn("ordexa review milestone M1", self.ordexa("next")[1])  # no review was wasted
        self.review()
        self.assertEqual(self.now(), "CLOSED")

    def test_S3_Q58_W11_dodging_a_rejection_by_moving_a_task(self):
        Fields.test_item2_C6_moving_a_task_out_of_a_rejected_milestone(self)

    def test_S3_Q59_W12_untokenized_test_code_lost_in_a_task(self):
        self.ready()
        self.move("T-0002", "M2")
        self.commit({"tests/test_misc.py": MISC}, "an untokenized test")
        self.ordexa("begin", "T-0002", expect=0)
        (self.root / "tests/test_misc.py").unlink()
        self.commit({"tests/test_div.py": DIV_TEST}, "red 2, test_misc deleted")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green 2")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0002", expect=0)
        self.approve("T-0002")
        self.commit({}, "approved 2")
        self.ordexa("close", "T-0002", expect=0)
        self.rerun("M2")
        self.ordexa("next")
        while "M2" not in self.then(self.ordexa("next")[1]):
            self.drive(1)
        package = (self.root / ".ordexa/local/review/M2.md").read_text("utf-8")
        self.assertIn("- tests/test_misc.py", package.split("### Untokenized test code lost")[1].split("###")[0])

    def test_S3_Q60_W13_a_fixture_RED_is_listed_first_with_its_source(self):
        self.use("DONE")
        self.move("T-0002", "M2")
        self.commit({"src/calc/div.py": "def div(a, b):\n    return a / b\n"}, "a stub, before T-0002 begins")
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": "import pytest\nimport calc.div as m\n\n\n@pytest.fixture\n"
                     "def ready():\n    assert getattr(m, 'READY', False)\n\n\n"
                     "def test_div_by_zero__SC_0002(ready):\n    with pytest.raises(ValueError):\n"
                     "        m.div(1, 0)\n"}, "red 2 in a fixture")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC + "READY = True\n"}, "green 2")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0002", expect=0)
        self.approve("T-0002")
        self.commit({}, "approved 2")
        self.ordexa("close", "T-0002", expect=0)
        self.rerun("M2")
        self.ordexa("next")
        while "M2" not in self.then(self.ordexa("next")[1]):
            self.drive(1)
        weak = (self.root / ".ordexa/local/review/M2.md").read_text("utf-8").split("### Weak RED proofs")[1]
        self.assertIn("SC_0002 (T-0002): assertion; assertion outside the test function (tests/test_div.py:7)",
                      weak.split("###")[0])
        self.assertIn("def test_div_by_zero__SC_0002(ready):", weak)

    def test_S3_Q61_W14_an_amendment_reopening_a_task_of_another_milestone(self):
        self.all_done()
        self.move("T-0002", "M2")
        self.batch([{"kind": "amendment", "reason": "redo div", "reopen": ["T-0002"]}])
        self.ordexa("amend", "propose", "--from", "ordexa.batch.jsonl", expect=0)
        self.ordexa("amend", "apply", expect=0)
        self.ordexa("plan", expect=0)
        self.commit({}, "reopen T-0002")
        out = self.rerun()
        self.assertIn("AM-0001 is not covered: it reopened T-0002, not DONE", out)
        self.assertIn("task(s) not DONE (T-0002)", delivery(self.root))

    def test_S3_Q62_W15_inventory_edges(self):
        self.ready()
        self.commit({"tests/test_edges.py": "import pytest\n\n\ndef test_unknown__SC_9999():\n    assert False\n\n\n"
                     "def test_skipped():\n    pytest.skip('later')\n"}, "edge tests")
        out = self.rerun()
        self.assertIn("listed: tests/test_edges.py::test_unknown__SC_9999 (carries only unknown tokens", out)
        self.assertNotIn("test_skipped", out)                                 # a run-time skip is no failure

    def test_S3_Q63_W16_a_single_milestone(self):
        self.all_done()
        out = self.ordexa("next")[1]
        self.assertIn("Rerun M1: every collected test.", out)
        self.walk(out)
        self.assertIn("ordexa review milestone M1 --verdict approve|reject", self.ordexa("next")[1])
        self.ordexa("review", "milestone", "M1", *APPROVE, expect=0)
        self.assertRegex(self.ordexa("next")[1], "Everything is done|then: ordexa handoff")  # P2c-2's documents


class Rules(Events):
    """§1.14: the package, the inventory, the refs, the migration, E19(b) and the approval binding."""

    def package(self, name="M1"):
        self.ordexa("next")
        return (self.root / ".ordexa/local/review/{}.md".format(name)).read_text("utf-8")

    def test_package_questions_for_members_without_their_own_review(self):
        self.ready()
        self.rerun()
        text = self.package()
        self.assertIn("SC_0001 (T-0001): does the test check the `then` value", text)
        self.assertIn("| T-0001 |", text)
        self.assertEqual(json.loads((self.root / ".ordexa/local/review/M1.json").read_text("utf-8"))["rerun"][
            "members"], ["T-0001"])

    def test_package_control_a_member_with_its_own_review_gets_no_questions(self):
        self.use("DONE")
        self.move("T-0001", "Z9")
        self.finish_t2()                                                     # T-0002 is high risk: reviewed
        self.commit({}, "T-0002 closed")
        self.rerun()
        text = self.package()
        self.assertIn("### Members without their own review\n\n- none", text)
        self.assertIn("| T-0002 |", text)

    def test_task_closes_record_the_review_that_let_them_pass(self):
        self.all_done()
        closes = {r["task"]: r for r in runs(self.root) if r["phase"] == "close" and r.get("ok")}
        self.assertEqual(closes["T-0001"]["review"], "none")
        self.assertTrue(closes["T-0002"]["review"].startswith("RV-"))

    def test_inventory_runs_in_collection_order_three_times_after_a_failure(self):
        self.all_done()  # every task DONE: an untokenized failure fails
        self.commit({"tests/test_order.py": "STATE = []\n\n\ndef test_b_first():\n    STATE.append(1)\n\n\n"
                     "def test_a_second():\n    assert STATE == [1]\n"}, "an order-dependent pair")
        self.rerun()                                                         # sorted, test_a would run first
        self.commit({"tests/test_order.py": "def test_x():\n    assert False\n"}, "fails")
        self.rerun(expect=1)
        self.commit({"tests/test_order.py": "def test_x():\n    assert True\n"}, "passes")
        self.rerun()
        newest = milestone_records(self.root)[-1]
        self.assertEqual(newest["results"]["tests/test_order.py::test_x"]["runs"], 3)

    def test_refs_milestone_records_stay_apart_from_task_records(self):
        self.ready()
        before = sorted(r["_ref"] for r in runs(self.root))
        self.rerun()
        self.assertEqual(sorted(r["_ref"] for r in runs(self.root)), before)  # read_runs never returns them
        self.assertEqual(milestone_refs(self.root), ["refs/ordexa/milestones/M1/0001"])

    def test_migration_step3_rewrites_the_lock_only(self):
        self.use("DONE")
        body = (self.root / "plan/SCOPE.md").read_text("utf-8").split("<!-- ordexa:meta")[0]
        path = self.root / ".ordexa/config.json"
        config = json.loads(path.read_text("utf-8"))
        config["ordexa"] = {"series": "0.3.x", "min": "0.3.0"}
        path.write_text(json.dumps(config), encoding="utf-8")
        ledger = (self.root / ".ordexa/ledger/project/task.jsonl").read_text("utf-8")
        out = self.ordexa("doctor", "--migrate", expect=0)[1]
        self.assertIn("from ordexa 0.3.x to 0.4.x", out)
        self.assertIn("1. Tasks carry a milestone", out)
        self.assertEqual((self.root / ".ordexa/ledger/project/task.jsonl").read_text("utf-8"), ledger)
        self.ordexa("plan", "--scope", expect=0)
        self.assertEqual((self.root / "plan/SCOPE.md").read_text("utf-8").split("<!-- ordexa:meta")[0], body)
        self.assertIn("nothing to migrate", self.ordexa("doctor", "--migrate", expect=0)[1])

    def test_E19_b_an_uncovered_amendment_blocks_the_delivery(self):
        self.all_done()
        self.drive()
        self.stale_only()
        self.assertIn("AM-0001 not covered by a full rerun (E19)", delivery(self.root))
        self.assertIn("E19 AM-0001", self.ordexa("verify", expect=1)[1])
        self.assertIn("Rerun M1", self.ordexa("next")[1])                    # 16.1

    def test_E19_b_control_an_amendment_a_later_task_close_covered(self):
        self.use("DONE")
        self.stale_only()
        self.finish_t2()
        self.assertNotIn("E19 AM-0001", self.ordexa("verify")[1])

    def test_approval_after_a_counted_commit_is_refused(self):
        self.ready()
        self.rerun()
        self.ordexa("next")                                                  # the package
        self.counted_commit()
        out = self.ordexa("review", "milestone", "M1", *APPROVE, expect=1)[1]
        self.assertIn("the package was written for another state", out)
        self.assertIn("Rerun M1", self.ordexa("next")[1])

    def test_approval_control_a_ledger_only_commit_keeps_CLOSED(self):
        self.closed()
        self.add([{"id": "T-0002", "outcome": "除法（改）"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "ledger only")
        self.assertEqual(self.now(), "CLOSED")

    def test_review_milestone_takes_no_commit_or_dispose(self):
        self.ready()
        out = self.ordexa("review", "milestone", "M1", *APPROVE, "--commit", "HEAD", expect=1)[1]
        self.assertIn("I03 --commit - a milestone review binds the rerun in its package", out)

    def test_close_of_an_unknown_name(self):
        self.ready()
        self.assertIn("E01 M7 - no task or milestone M7", self.rerun("M7", expect=1))


def runs(root):
    from ordexa import evidence
    return [r for rs in evidence.read_runs(root).values() for r in rs]


def milestone_records(root):
    from ordexa import evidence
    return [r for rs in evidence.read_runs(root, evidence.MILESTONES).values() for r in rs]


class Tamper(Events):
    """Design §1.15: T60-T68."""

    package = Rules.package

    def test_T60_close_a_milestone_with_a_member_not_DONE(self):
        Cells.test_S4_O1_close_with_members_not_DONE(self)

    def test_T61_an_approval_then_a_code_change_needs_a_new_rerun_and_review(self):
        self.all_done()
        self.drive()
        self.counted_commit()
        self.rerun()
        self.assertEqual(self.now(), "R.unrev")                               # the old approval does not bind

    def test_T62_a_DONE_test_deleted_is_E22(self):
        Walks.test_S3_Q52_W5_a_DONE_test_deleted_after_the_last_close(self)

    def test_T64_a_RED_failing_in_a_fixture_is_shown_first(self):
        Walks.test_S3_Q60_W13_a_fixture_RED_is_listed_first_with_its_source(self)

    def test_T65_not_implemented_only_proofs_are_shown_first(self):
        self.ready()
        self.rerun()
        weak = self.package().split("### Weak RED proofs")[1].split("###")[0]
        self.assertIn("SC_0001 (T-0001): not-implemented", weak)
        self.assertIn("def test_adds__SC_0001", weak)

    def test_T68_moving_a_task_out_of_a_rejected_milestone(self):
        Fields.test_item2_C6_moving_a_task_out_of_a_rejected_milestone(self)
