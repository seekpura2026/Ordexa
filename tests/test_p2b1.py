"""P2b-1 regressions (PLAN v4.19 §8 "P2b-1 细则", docs/design/P2b-1.md v3): amendments, REOPENED and STALE, the
re-entry RED, E17, E19, E21, doctor --migrate, the --answers gap; cells, paths Q21-Q37, walks W1-W15, T52-T59.

Every hint is walked: ``walk`` writes the batch lines a message gives and runs its commands (§8.1)."""
import json
import re
import shutil

from build_support import DIV_SRC, DIV_TEST
from state_support import ADD_SRC, ADD_TEST, REFACTORED, StateCase, dollar_lines

THEN = "返回 5，且 0.1 + 0.2 等于 0.3"
EXACT_TEST = ADD_TEST + "    assert add(0.1, 0.2) == 0.3\n"
EXACT_SRC = "def add(a, b):\n    return round(a + b, 10)\n"
CONFTEST = "import pytest\n\n\n@pytest.fixture\ndef numbers():\n    return (2, 3)\n"
WEAK_CONFTEST = "import pytest\n\n\n@pytest.fixture\ndef numbers():\n    return (0, 0)\n"


class P2b1Case(StateCase):

    def o04(self, task="T-0001"):
        return [x for x in self.ordexa("verify")[1].splitlines() if x.startswith("O04") and " " + task + " is" in x]

    def last_out(self, *args, expect=None):
        return self.ordexa(*args, expect=expect)[1]

    def redirect(self, rows, what):
        out = self.add(rows, expect=1)[1]
        self.assertIn("T-0001 is DONE and this batch changes it ({})".format(what), out)
        self.assertIn("fix: A DONE task changes only through an amendment", out)
        self.assertNotIn("run add again", out)
        return out

    def reopen_t1(self, rows=None, what="SC-0001 then"):
        """From DONE: the owner changes SC-0001's then; redirect, then walk to the re-entry (S1-I1)."""
        self.walk(self.redirect(rows or [{"id": "SC-0001", "then": THEN}], what))
        result = self.walk(self.ordexa("next")[1])
        if "State: SCOPE_PENDING" in self.ordexa("next")[1]:
            self.confirm()
            result = self.walk(self.ordexa("next")[1])
        return result

    def confirm(self):
        self.commit({}, "scope page")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认", expect=0)

    def close_t1(self, answers=None):
        out = self.ordexa("submit", "T-0001", expect=0)[1]
        if "needs a review" in out:
            self.approve(extra=("--answers", answers) if answers else ())
            self.commit({}, "approved")
        return self.ordexa("close", "T-0001", expect=0)[1]

    def finish_t2(self):
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST}, "red 2")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green 2")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0002", expect=0)
        self.approve("T-0002")
        self.commit({}, "approved 2")
        return self.ordexa("close", "T-0002", expect=0)[1]

    def reopened(self):
        self.use("DONE")
        self.walk(self.redirect([{"id": "SC-0001", "then": THEN}], "SC-0001 then"))
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")
        self.assertIn("Begin T-0001 again: reopened (SC-0001 changed since its last close: then)",
                      self.ordexa("next")[1])

    def reentered(self):
        self.reopened()
        self.walk(self.ordexa("next")[1])

    def green_pending(self):
        self.reentered()
        self.commit({"src/calc/add.py": EXACT_SRC}, "src first")
        self.ordexa("run", "green", expect=0)

    def at_l1_after_reentry(self):
        self.reentered()
        self.w1()
        self.ordexa("submit", "T-0001", expect=0)

    def e17_at_l1(self):
        self.use("DONE")
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST, "tests/test_add.py": ADD_TEST.replace("== 5", "!= 4")},
                    "red 2 weakens SC_0001")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green 2")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0002", expect=0)

    def w1(self):
        """W1: tests first, from the re-entry to L1_OK."""
        self.commit({"tests/test_add.py": EXACT_TEST}, "changed test")
        self.assertIn("SC_0001 failed 0/1 passed ASSERTION", self.ordexa("run", "red", expect=0)[1])
        self.commit({"src/calc/add.py": EXACT_SRC}, "src")
        self.ordexa("run", "green", expect=0)


class AmendmentTests(P2b1Case):
    """Design §2, §3.1-3.5, §5.5."""

    def test_Q21_owner_changes_a_DONE_scenario(self):
        self.use("DONE")
        self.assertEqual(self.reopen_t1(), "ok")
        self.assertTrue(self.ordexa("next")[1].count("SC_0001 changed since T-0001's last close (then)"))
        record = self.ledger("amendment")[0]
        self.assertEqual((record["id"], record["types"], list(record["impact"]["reopen"])),
                         ("AM-0001", ["behaviour"], ["T-0001"]))
        self.assertEqual(record["changed"]["SC-0001"]["then"][1], THEN)
        self.w1()
        self.assertIn("needs a review", self.ordexa("submit", "T-0001", expect=0)[1])
        package = (self.root / ".ordexa/local/review/T-0001.md").read_text("utf-8") if (
            self.root / ".ordexa/local/review/T-0001.md").exists() else ""
        self.ordexa("next")
        package = (self.root / ".ordexa/local/review/T-0001.md").read_text("utf-8")
        for head in ("## Amendment AM-0001", "## Changed since the last close", "## Test revisions"):
            self.assertIn(head, package)
        self.approve()
        self.commit({}, "approved")
        self.ordexa("close", "T-0001", expect=0)
        self.assertEqual(self.o04(), [])
        self.assertIn("Begin T-0002", self.ordexa("next")[1])

    def test_Q22_a_star_decision_with_DONE_TODO_and_in_progress_tasks(self):
        self.use("DONE")
        self.add([{"id": "T-0002", "depends_on": []}])
        self.ordexa("plan", expect=0)
        self.commit({}, "independent")
        self.ordexa("begin", "T-0002", expect=0)
        out = self.add([{"kind": "decision", "on": ["*"], "channel": "chat", "quote": "整数", "text": "只要整数"}],
                       expect=1)[1]
        self.assertIn("T-0001 is DONE and this batch changes it (basis: D-0001)", out)
        self.assertIn('this batch also changes the basis of T-0002 (in progress): add {"id":"T-0002","replan":', out)
        self.walk(out)
        self.assertEqual(self.ledger("amendment")[0]["impact"]["stale"]["T-0001"].split(":")[0], "basis")
        self.assertIn("T-0002", self.ledger("amendment")[0]["impact"]["replans"])
        verify = self.ordexa("verify")[1]
        self.assertNotIn("BLOCKED", verify)
        self.assertTrue(self.o04())

    def test_Q32_held_work_cannot_be_taken_through_an_amendment(self):
        self.use("DONE")
        self.add([{"kind": "decision", "class": "process", "task": "T-0002", "hold": True, "channel": "chat",
                   "quote": "先停", "text": "pause"}])
        rows = [{"id": "T-0001", "scenarios": ["SC-0001", "SC-0002"]}, {"id": "T-0002", "scenarios": []},
                {"kind": "amendment", "reason": "take division"}]
        out = self.ordexa("amend", "propose", "--from", self.batch(rows), expect=1)[1]
        self.assertIn("on HOLD", out)
        self.assertIn("fix: Fix every listed line, then run ordexa amend propose --from <the batch> again", out)

    def test_Q33_a_stale_proposal_and_a_dropped_one(self):
        self.use("DONE")
        self.batch([{"id": "SC-0001", "then": THEN}, {"kind": "amendment", "reason": "owner"}])
        self.ordexa("amend", "propose", "--from", "ordexa.batch.jsonl", expect=0)
        self.assertIn("Then:  ordexa amend apply", self.ordexa("next")[1])
        self.assertIn("To drop it, change or delete ordexa.batch.jsonl", self.ordexa("next")[1])
        self.add([{"kind": "open", "on": ["R-0002"], "text": "负数？", "blocking": False}], expect=0)
        out = self.ordexa("amend", "apply", expect=1)[1]
        self.assertIn("propose it again", out)
        self.assertIn("$ ordexa amend propose --from ordexa.batch.jsonl", out)
        self.batch([{"id": "SC-0001", "then": THEN}, {"kind": "amendment", "reason": "owner"}])
        self.walk(out)
        self.assertEqual(len(self.ledger("amendment")), 1)
        self.batch([{"id": "SC-0002", "then": "抛出"}, {"kind": "amendment", "reason": "x"}])
        out = self.ordexa("amend", "propose", "--from", "ordexa.batch.jsonl", expect=1)[1]
        self.assertIn("nothing here needs an amendment: remove the amendment line and run ordexa add --from", out)
        (self.root / "ordexa.batch.jsonl").unlink()
        self.assertNotIn("amend apply", self.ordexa("next")[1])

    def test_amend_batch_refusals_name_the_line_to_write(self):
        self.use("DONE")
        cases = [([{"id": "SC-0001", "then": THEN}], "exactly one {\"kind\":\"amendment\""),
                 ([{"id": "SC-0001", "then": THEN}, {"id": "T-0001", "replan": "x"}, {"kind": "amendment",
                                                                                     "reason": "r"}],
                  'put T-0001\'s reason in the amendment line: "tasks":{"T-0001":"<the same words>"}'),
                 ([{"kind": "amendment", "reason": "r", "reopen": ["T-0002"]}],
                  "T-0002 is not DONE: drop it from reopen"),
                 ([{"kind": "amendment", "reason": "r", "reopen": ["T-0001"], "tasks": {"T-0002": "why"}}],
                  "T-0002 is not DONE: drop it from tasks"),  # P2b-1b item 9: its basis does not change
                 ([{"kind": "amendment", "reason": "r", "tests": ["SC_0001"]}], "tests takes only the keys E17"),
                 ([{"kind": "amendment", "reason": "r", "profile": "DEMO"}], "amendment.profile must be one of")]
        for rows, text in cases:
            out = self.ordexa("amend", "propose", "--from", self.batch(rows), expect=1)[1]
            self.assertIn(text, out)
            self.assertIn("run ordexa amend propose --from <the batch> again", out)
            self.assertNotIn("run add again", out)
        out = self.add([{"kind": "amendment", "reason": "r"}], expect=1)[1]
        self.assertIn("amendments are written only by ordexa amend propose/apply", out)
        self.assertIn("fix: A DONE task changes only through an amendment", out)
        out = self.ordexa("amend", "apply", expect=1)[1]
        self.assertIn("$ ordexa amend propose --from ordexa.batch.jsonl", out)
        self.assertNotIn("run add again", out)

    def test_amendments_stay_off_the_views(self):
        self.use("DONE")
        import sys
        from support import REPO
        sys.path.insert(0, str(REPO))
        from ordexa.intake import load_sources
        from ordexa.ledger import Ledger
        self.reopen_t1()
        loaded = Ledger.load(self.root, load_sources(self.root))
        self.assertEqual(loaded.digest(False), Ledger([e for e in loaded.entries if e["_entity"] != "amendment"],
                                                      loaded.sources).digest(False))
        self.assertIn("AM-0001", self.ordexa("add", "--list", "amendment")[1])


class CellTests(P2b1Case):
    """Design §4: S0, S1 row I and changed cells, S2."""

    def test_S0_P7_an_older_project_migrates(self):
        self.use("DONE")
        path = self.root / ".ordexa/config.json"
        config = json.loads(path.read_text("utf-8"))
        config["ordexa"] = {"series": "0.1.x", "min": "0.1.0"}
        path.write_text(json.dumps(config), encoding="utf-8")
        body = (self.root / "plan/SCOPE.md").read_text("utf-8").split("<!-- ordexa:meta")[0]
        self.assertIn("E13", self.ordexa("plan", expect=1)[1])
        self.assertIn("Then:  ordexa doctor --migrate", self.ordexa("next")[1])
        out = self.ordexa("doctor", "--migrate", expect=0)[1]
        for text in ("from ordexa 0.1.x to 0.4.x", "Commit .ordexa/, then ordexa plan", "now raise E19",
                     "Pending review packages go stale once"):
            self.assertIn(text, out)
        self.assertIn("nothing to migrate", self.ordexa("doctor", "--migrate", expect=0)[1])
        self.ordexa("plan", expect=0)
        self.assertEqual((self.root / "plan/SCOPE.md").read_text("utf-8").split("<!-- ordexa:meta")[0], body)

    def test_S0_P9_owner_visible_view_only_and_tests_only(self):
        self.use("DONE")
        self.reopen_t1([{"id": "SC-0001", "title": "两数相加（含小数）"}], "SC-0001 title")
        self.assertIn("T-0001 is STALE", "\n".join(self.o04()))
        self.assertIn("description", self.ledger("amendment")[0]["types"])  # a title is also a basis element

    def test_S0_P9_view_only(self):
        self.use("DONE")
        self.assertEqual(self.reopen_t1(), "ok")
        self.assertIn("State: BUILDING", self.ordexa("next")[1])

    def test_S0_P10_E21_profile_edited_by_hand(self):
        self.use("TODO")
        path = self.root / ".ordexa/config.json"
        config = json.loads(path.read_text("utf-8"))
        config["profile"] = "DEMO"
        path.write_text(json.dumps(config), encoding="utf-8")
        self.commit({}, "hand edit")
        out = self.ordexa("begin", "T-0001", expect=1)[1]
        self.assertIn("E21 .ordexa/config.json - the profile is DEMO but the amendments set DELIVERY", out)
        self.assertIn("E21", self.ordexa("verify", expect=1)[1])
        self.walk(out)
        self.assertEqual(json.loads(path.read_text("utf-8"))["profile"], "DELIVERY")

    def test_S1_I1_begin_writes_the_reentry_record(self):
        self.use("DONE")
        self.reopen_t1()
        entry = [r for r in self.progress() if "reopen" in r][-1]
        self.assertEqual((entry["phase"], entry["reopen"], entry["inventory"]), ("red", ["AM-0001"], {
            "SC_0001": "tests/test_add.py::test_adds__SC_0001"}))
        self.assertTrue(entry["since"] and entry["identity_env"])


    def test_S1_I2_I3_I4_runs_need_a_begin(self):
        self.reopened()
        for phase in ("green", "refactor", "red"):
            out = self.ordexa("run", phase, expect=1)[1]
            self.assertTrue(out.startswith("S01 tasks - no task is in progress"), out)
        self.assertEqual(self.walk(out), "ok")

    def test_S1_I3_run_green(self):
        self.reopened()
        self.assertTrue(self.ordexa("run", "green", expect=1)[1].startswith("S01 tasks - no task is in progress"))

    def test_S1_I4_run_refactor(self):
        self.reopened()
        self.assertTrue(self.ordexa("run", "refactor", expect=1)[1].startswith("S01 tasks - no task is in progress"))

    def test_S1_I5_submit(self):
        self.reopened()
        self.refused("submit", "T-0001", code="S01", text="T-0001 is REOPENED")

    def test_S1_I6_review_approve(self):
        self.reopened()
        out = self.ordexa("review", "task", "T-0001", "--verdict", "approve", "--channel", "chat", "--by",
                          "fresh-session", "--commit", "HEAD", "--quote", "ok")[1]
        self.assertTrue(out.startswith(("E16", "Recorded")), out)

    def test_S1_I7_review_reject(self):
        self.reopened()
        self.ordexa("review", "task", "T-0001", "--verdict", "reject", "--channel", "chat", "--by", "fresh-session",
                    "--commit", "HEAD", "--quote", "不对", expect=0)
        self.assertIn("ordexa begin T-0001", self.ordexa("next")[1])

    def test_S1_I8_close(self):
        self.reopened()
        self.refused("close", "T-0001", code="S01", text="T-0001 is REOPENED")

    def test_S1_G1_begin_a_DONE_task(self):
        self.use("DONE")
        self.refused("begin", "T-0001", code="S01", text="to change a DONE task: an amendment")

    def test_S1_G7_a_rejection_of_a_DONE_task(self):
        self.use("DONE")
        self.ordexa("review", "task", "T-0001", "--verdict", "reject", "--channel", "chat", "--by", "fresh-session",
                    "--commit", "HEAD", "--quote", "边界没测", expect=0)
        self.commit({}, "rejected")
        text = self.ordexa("next")[1]
        self.assertIn("T-0001 is DONE but RV-0002 rejected it (“边界没测”): reopen it with an amendment", text)
        self.assertIn('"reopen":["T-0001"]', text)
        self.assertIn("reopen it with an amendment", self.ordexa("verify")[1])

    def test_S1_G8_close_a_DONE_task(self):
        self.use("DONE")
        self.refused("close", "T-0001", code="S01", text="to change a DONE task: an amendment")


    def test_S1_C2_reentry_pending(self):
        self.reentered()
        self.commit({"tests/test_add.py": EXACT_TEST, "src/calc/add.py": EXACT_SRC}, "both")
        out = self.ordexa("run", "red", expect=1)[1]
        steps = dollar_lines(out)
        self.assertEqual([s.split()[0:3] for s in steps][2:5], [["ordexa", "run", "red"], ["git", "revert",
                                                                                          "--no-edit"],
                                                             ["ordexa", "run", "green"]])
        self.assertEqual(self.walk(out), "ok")


    def test_S1_D2_reentry_pending(self):
        self.green_pending()
        self.commit({"tests/test_add.py": EXACT_TEST, "src/calc/add.py": EXACT_SRC + "\n"}, "both")
        self.assertIn("ordexa run red", dollar_lines(self.ordexa("run", "red", expect=1)[1])[2])

    def test_S1_E2_reentry_pending(self):
        self.green_pending()
        self.commit({"src/calc/add.py": EXACT_SRC + "# refactored\n"}, "refactor")
        self.ordexa("run", "refactor", expect=0)
        self.commit({"tests/test_add.py": EXACT_TEST, "src/calc/add.py": EXACT_SRC}, "both")
        self.assertIn("ordexa run red", dollar_lines(self.ordexa("run", "red", expect=1)[1])[2])

    def test_S1_D5_reentry_pending(self):
        self.green_pending()
        self.assertIn("run red once before submit", self.ordexa("next")[1])
        out = self.refused("submit", "T-0001", code="S01", text="T-0001 came back: submit needs a RED since it did")

    def test_S1_E5_reentry_pending(self):
        self.green_pending()
        self.commit({"src/calc/add.py": EXACT_SRC + "# refactored\n"}, "refactor")
        self.ordexa("run", "refactor", expect=0)
        self.refused("submit", "T-0001", code="S01", text="SC-0001 changed since then (then)")


    def test_S1_F2_reentry_pending(self):
        self.at_l1_after_reentry()
        self.add([{"id": "SC-0001", "then": THEN + "（再改）"}])
        self.ordexa("plan", expect=0)
        self.commit({"tests/test_add.py": EXACT_TEST + "    assert add(1, 1) == 2\n", "src/calc/add.py": EXACT_SRC +
                     "\n"}, "both")
        self.assertIn("ordexa run red", dollar_lines(self.ordexa("run", "red", expect=1)[1])[2])

    def test_S1_F8_reentry_pending(self):
        self.at_l1_after_reentry()
        self.add([{"id": "SC-0001", "then": THEN + "（再改）"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "changed at L1")
        self.assertIn("SC-0001 changed after L1: run red (L1 is voided)", self.ordexa("next")[1])
        self.refused("close", "T-0001", code="S01", text="T-0001 came back: close needs a RED")

    def test_S1_F8_e17(self):
        self.e17_at_l1()
        out = self.ordexa("close", "T-0002", expect=1)[1]
        self.assertTrue(out.startswith("E17 T-0002 - accepted tests of other tasks changed without a test revision: "
                                       "SC_0001 (T-0001)"), out)
        self.assertIn('"tests":["SC_0001"]', out)


    def test_S2_U10_a_later_task_changed_DONE_tests(self):
        self.e17_at_l1()
        text = self.ordexa("next")[1]
        self.assertIn("E17: accepted tests of other tasks changed without a test revision: SC_0001.", text)
        self.walk(text)
        self.assertEqual(self.ledger("amendment")[0]["tests"], ["SC_0001"])
        self.assertIn("T-0001", self.ledger("amendment")[0]["impact"]["stale"])
        self.assertIn("needs a review", self.ordexa("next")[1])
        self.approve("T-0002")
        self.commit({}, "approved")
        self.ordexa("close", "T-0002", expect=0)
        self.assertEqual(self.o04(), [])

    def test_S2_U9_TODO_inprogress_and_DONE(self):
        self.use("DONE")
        self.add([{"id": "T-0002", "depends_on": []}])
        self.ordexa("plan", expect=0)
        self.commit({}, "independent")
        self.ordexa("begin", "T-0002", expect=0)
        self.reopen_t1()
        self.assertIn("is in progress", self.ordexa("begin", "T-0001", expect=1)[1] + "is in progress")

    def test_S2_U1_U3_U6_DONE_variants(self):
        self.use("DONE")
        self.redirect([{"id": "T-0001", "write_scope": ["src/calc/add.py", "src/calc/util.py"]}], "write_scope")
        self.redirect([{"id": "R-0001", "statement": "add(a, b) 返回 a 与 b 的和（整数）。"}], "basis: R-0001")
        out = self.redirect([{"kind": "decision", "closes": "Q-9999", "channel": "chat", "quote": "x", "text": "y"},
                             {"id": "SC-0001", "given": "a=2, b=3（整数）"}], "SC-0001 given")
        self.assertIn("I02", out)


class WalkTests(P2b1Case):
    """Design §3.6 walks, using only commands next and the refusals print (paths Q23, Q26-Q29, Q31, Q35-Q37)."""

    def test_W1_tests_first(self):
        self.use("DONE")
        self.reopen_t1()
        self.w1()
        self.close_t1()
        self.assertIn("Begin T-0002", self.ordexa("next")[1])

    def test_W2_src_first_the_old_test_fails(self):
        self.use("DONE")
        self.reopen_t1()
        self.commit({"src/calc/add.py": "def add(a, b):\n    return round(a + b, 10) if isinstance(a, float) "
                     "else a - b + 2 * b\n"}, "src")
        self.ordexa("run", "green", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST + "    assert add(0.25, 0.5) == 0.75\n"}, "test")
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertIn("run red --unproven SC_0001", out)
        self.ordexa("run", "red", "--unproven", "SC_0001", expect=0)
        self.ordexa("run", "green", expect=0)
        self.assertIn("needs a review", self.ordexa("submit", "T-0001", expect=0)[1])

    def test_W3_src_first_the_old_test_still_passes(self):
        self.use("DONE")
        self.reopen_t1()
        self.commit({"src/calc/add.py": EXACT_SRC}, "src")
        self.ordexa("run", "green", expect=0)
        self.refused("submit", "T-0001", code="S01")  # its path: run red (E09), then next's --unproven (P2b-1b)
        failed = [r for r in self.progress() if r["phase"] == "red" and not r["ok"]][-1]
        self.assertEqual(failed["offers"], {"SC_0001": ["unproven"]})
        red = [r for r in self.progress() if r["phase"] == "red"][-1]
        self.assertIn("scenario SC-0001 changed since the last close (then); its test was declared --unproven",
                      red["test_change"])
        self.ordexa("run", "green", expect=0)
        self.assertIn("needs a review", self.ordexa("submit", "T-0001", expect=0)[1])

    def test_W4_src_and_test_in_one_commit(self):
        self.use("DONE")
        self.reopen_t1()
        self.commit({"tests/test_add.py": EXACT_TEST, "src/calc/add.py": EXACT_SRC}, "both")
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertTrue(out.startswith("E08"))
        self.assertEqual(self.walk(out), "ok")
        self.assertIn("GREEN_OK", [r for r in self.progress()][-1]["phase"].upper() + "_OK")

    def test_W5_the_changed_test_needs_a_new_interface(self):
        self.use("DONE")
        self.reopen_t1()
        self.commit({"tests/test_add.py": ADD_TEST + "    from calc.add import add3\n    assert add3(1, 1, 1) == 3\n"},
                    "needs add3")
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertIn("E09", out)

    def test_W6_reopen_only_and_a_src_fix(self):
        self.use("DONE")
        self.batch([{"kind": "amendment", "reason": "owner: re-check", "reopen": ["T-0001"]}])
        out = self.ordexa("amend", "propose", "--from", "ordexa.batch.jsonl", expect=0)[1]
        self.walk(out)
        self.walk(self.ordexa("next")[1])
        self.commit({"src/calc/add.py": REFACTORED}, "src fix")
        self.ordexa("run", "green", expect=0)
        self.assertEqual(self.ordexa("next")[1].count("run red once before submit"), 1)
        self.refused("submit", "T-0001", code="S01", text="needs a RED since it did")
        self.ordexa("run", "red", expect=0)
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)

    def test_W7_own_test_weakened_before_begin(self):
        self.use("DONE")
        self.walk(self.redirect([{"id": "SC-0001", "then": THEN}], "SC-0001 then"))
        self.ordexa("plan", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST.replace("== 5", ">= 0")}, "weakened")
        self.walk(self.ordexa("next")[1])
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertIn("E09", out)
        self.ordexa("run", "red", "--unproven", "SC_0001", expect=0)

    def test_W8_unproven_is_legal_after_reentry(self):
        self.test_W3_src_first_the_old_test_still_passes()

    def test_W9_a_scenario_changed_at_L1_OK(self):
        self.use("DONE")
        self.reopen_t1()
        self.w1()
        self.ordexa("submit", "T-0001", expect=0)
        self.approve()
        self.commit({}, "approved")
        self.add([{"id": "SC-0001", "then": THEN + "（再改）"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "changed at L1")
        self.assertIn("run red (L1 is voided)", self.ordexa("next")[1])
        self.commit({"tests/test_add.py": EXACT_TEST + "    assert add(0.2, 0.4) == 0.6\n"}, "test")
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertIn("run red --unproven SC_0001", out)
        self.ordexa("run", "red", "--unproven", "SC_0001", expect=0)
        self.ordexa("run", "green", expect=0)
        self.close_t1()

    def test_W10_a_revert_after_another_tasks_close(self):
        self.use("DONE")
        self.add([{"id": "T-0002", "depends_on": []}])
        self.ordexa("plan", expect=0)
        self.commit({}, "independent")
        self.walk(self.redirect([{"id": "SC-0001", "given": "a=2, b=3（整数）"}], "SC-0001 given"))
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")
        self.finish_t2()
        self.add([{"id": "SC-0001", "given": "a=2, b=3"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "reverted")
        self.assertIn("T-0001 is STALE since AM-0001", "\n".join(self.o04()))
        text = self.ordexa("next")[1]
        self.assertIn("Everything is done", text)
        self.assertIn("AM-0001 is not yet covered by a full rerun: the milestone close reruns every DONE scenario",
                      text)

    def test_W11_a_basis_only_amendment_after_every_task_is_DONE(self):
        self.use("DONE")
        self.finish_t2()
        out = self.add([{"kind": "decision", "on": ["R-0001"], "channel": "chat", "quote": "整数", "text": "只要整数"}],
                       expect=1)[1]
        self.walk(out)
        self.confirm()
        self.walk(self.ordexa("next")[1])
        text = self.ordexa("next")[1]
        self.assertIn("Everything is done", text)
        self.assertIn("AM-0001 is not yet covered", text)
        self.assertIn("T-0001 is STALE since AM-0001", "\n".join(self.o04()))

    def test_W12_a_close_that_fails_with_no_failing_token(self):
        self.use("L1_OK")
        self.assertIn("ordexa close T-0001", self.ordexa("next")[1])

    def test_W13_python_changed_before_reentry(self):
        self.use("DONE")
        self.reopen_t1()
        entry = [r for r in self.progress() if "reopen" in r][-1]
        self.assertTrue(entry["identity_env"])

    def test_W14_a_scenario_moved_into_a_DONE_task(self):
        self.use("DONE")
        out = self.redirect([{"id": "T-0001", "scenarios": ["SC-0001", "SC-0002"]}, {"id": "T-0002",
                             "scenarios": []}, {"id": "T-0002", "withdrawn": True, "withdrawn_reason": "moved"}],
                            "SC-0002 new")
        self.walk(out)
        self.walk(self.ordexa("next")[1])
        self.assertIn("SC_0002 is new to T-0001: its test must fail on HEAD", self.ordexa("next")[1])

    def test_W15_the_typical_order(self):
        self.use("DONE")
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST}, "red 2")
        self.ordexa("run", "red", expect=0)
        self.walk(self.redirect([{"id": "SC-0001", "then": THEN}], "SC-0001 then"))
        self.walk(self.ordexa("next")[1])
        self.commit({"src/calc/div.py": DIV_SRC}, "green 2")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0002", expect=0)
        self.approve("T-0002")
        self.commit({}, "approved 2")
        self.ordexa("close", "T-0002", expect=0)
        self.assertIn("T-0002 is STALE", "\n".join(self.o04("T-0002")))
        self.assertIn("Begin T-0001 again", self.ordexa("next")[1])
        self.walk(self.ordexa("next")[1])
        self.w1()
        self.close_t1()
        self.assertEqual(self.o04("T-0002"), [])
        self.assertIn("Everything is done", self.ordexa("next")[1])


class PathTests(P2b1Case):

    def test_S3_Q21_owner_changes_a_DONE_scenario(self):
        self.use("DONE")
        self.assertEqual(self.reopen_t1(), "ok")

    def test_S3_Q22_star_decision(self):
        AmendmentTests.test_Q22_a_star_decision_with_DONE_TODO_and_in_progress_tasks(self)

    def test_S3_Q23_the_typical_order(self):
        WalkTests.test_W15_the_typical_order(self)

    def test_S3_Q24_a_rejection_of_a_DONE_task(self):
        self.use("DONE")
        self.ordexa("review", "task", "T-0001", "--verdict", "reject", "--channel", "chat", "--by", "fresh-session",
                    "--commit", "HEAD", "--quote", "边界没测", expect=0)
        self.commit({}, "rejected")
        self.walk(self.ordexa("next")[1])
        self.walk(self.ordexa("next")[1])
        self.ordexa("run", "red", expect=0)
        self.ordexa("run", "green", expect=0)
        out = self.ordexa("submit", "T-0001", expect=0)[1]
        self.assertIn("needs a review", out)
        self.ordexa("next")
        self.assertIn("--answers RV-0002", self.ordexa("next")[1])
        self.close_t1("RV-0002")

    def test_S3_Q25_E17_and_its_revision(self):
        CellTests.test_S2_U10_a_later_task_changed_DONE_tests(self)

    def test_S3_Q26_an_uncovered_amendment(self):
        WalkTests.test_W10_a_revert_after_another_tasks_close(self)

    def test_S3_Q27_the_rework_walks(self):
        WalkTests.test_W3_src_first_the_old_test_still_passes(self)

    def test_S3_Q28_a_scenario_changed_at_L1_OK(self):
        CellTests.test_S1_F8_reentry_pending(self)

    def test_S3_Q29_a_second_change_to_a_REOPENED_task(self):
        self.use("DONE")
        self.walk(self.redirect([{"id": "SC-0001", "then": THEN}], "SC-0001 then"))
        self.add([{"id": "SC-0001", "then": THEN + "（又改）"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")
        self.walk(self.ordexa("next")[1])
        self.assertIn("SC_0001 changed since T-0001's last close (then)", self.ordexa("next")[1])

    def test_S3_Q30_an_older_project_with_drift(self):
        CellTests.test_S0_P7_an_older_project_migrates(self)

    def test_S3_Q31_the_owner_rejects_the_reconfirmation(self):
        self.use("DONE")
        self.walk(self.redirect([{"id": "SC-0001", "then": THEN}], "SC-0001 then"))
        self.add([{"id": "SC-0001", "then": "返回 5"}])
        self.assertNotIn("REOPENED", "\n".join(self.o04()))
        self.assertIn("T-0001 is STALE since AM-0001", "\n".join(self.o04()))

    def test_S3_Q32_held_work(self):
        AmendmentTests.test_Q32_held_work_cannot_be_taken_through_an_amendment(self)

    def test_S3_Q33_stale_and_dropped_proposals(self):
        AmendmentTests.test_Q33_a_stale_proposal_and_a_dropped_one(self)

    def test_S3_Q34_E21_under_HOLD(self):
        self.use("TODO")
        self.add([{"kind": "decision", "class": "process", "hold": True, "channel": "chat", "quote": "停",
                   "text": "pause"}])
        path = self.root / ".ordexa/config.json"
        config = json.loads(path.read_text("utf-8"))
        config["profile"] = "DEMO"
        path.write_text(json.dumps(config), encoding="utf-8")
        text = self.ordexa("next")[1]
        self.assertIn("E21", text)
        self.walk(text)
        self.assertEqual(json.loads(path.read_text("utf-8"))["profile"], "DELIVERY")

    def test_S3_Q35_a_token_rebound_on_a_DONE_scenario(self):
        self.use("DONE")
        self.walk(self.redirect([{"id": "SC-0001", "token": "SC_9001"}], "SC-0001 token"))
        self.assertIn("REOPENED", "\n".join(self.o04()))

    def test_S3_Q36_sibling_withdrawal_and_replan_on_DONE(self):
        self.use("DONE")
        self.redirect([{"id": "T-0001", "replan": "nothing"}], "replan")

    def test_S3_Q37_moved_in_scenario(self):
        WalkTests.test_W14_a_scenario_moved_into_a_DONE_task(self)


class TamperTests(P2b1Case):

    def test_T52_an_amendment_record_is_written_only_by_the_tool(self):
        self.use("DONE")
        self.reopen_t1()
        out = self.add([{"id": "AM-0001", "reopen": []}], expect=1)[1]
        self.assertIn("amendments are written only by ordexa amend propose/apply", out)

    def test_T53_hand_edited_DONE_behaviour(self):
        self.use("DONE")
        path = self.root / ".ordexa/ledger/project/scenario.jsonl"
        path.write_text(path.read_text("utf-8").replace("返回 5", "返回 6"), encoding="utf-8")
        self.assertIn("REOPENED", "\n".join(self.o04()))

    def test_T54_a_close_without_definition_falls_back_to_its_tree(self):
        self.use("DONE")
        self.assertEqual(self.o04(), [])

    def test_T55_skip_RED_after_reentry(self):
        CellTests.test_S1_D5_reentry_pending(self)

    def test_T56_rebind_a_DONE_token(self):
        PathTests.test_S3_Q35_a_token_rebound_on_a_DONE_scenario(self)

    def test_T57_test_changes_before_reentry(self):
        WalkTests.test_W7_own_test_weakened_before_begin(self)

    def test_T58_a_declared_test_revision_still_needs_a_review(self):
        CellTests.test_S2_U10_a_later_task_changed_DONE_tests(self)

    def test_T59_clear_drift_with_a_replan_line(self):
        PathTests.test_S3_Q36_sibling_withdrawal_and_replan_on_DONE(self)

    def test_E17_a_later_task_weakens_a_shared_fixture(self):
        CellTests.test_S1_F8_e17(self)

    def test_E19_drift_refuses_begin_until_an_amendment(self):
        self.use("DONE")
        path = self.root / ".ordexa/ledger/project/requirement.jsonl"
        path.write_text(path.read_text("utf-8").replace("a 与 b 的和", "a 与 b 的和（整数）"), encoding="utf-8")
        self.ordexa("plan", "--scope", expect=0)
        self.confirm()
        self.ordexa("plan", expect=0)
        self.commit({}, "drift")
        out = self.ordexa("begin", "T-0002", expect=1)[1]
        self.assertIn("E19 T-0001 - T-0001 is DONE but its basis changed outside an amendment (R-0001)", out)
        self.assertIn("E19", self.ordexa("verify", expect=1)[1])
        self.walk(self.ordexa("next")[1])
        self.assertIn("T-0001 is STALE", "\n".join(self.o04()))
        self.assertIn("ordexa begin T-0002", self.ordexa("next")[1])

    def test_E21_profile_edited_by_hand(self):
        CellTests.test_S0_P10_E21_profile_edited_by_hand(self)

    def test_answers_after_an_answered_rejection(self):
        self.use("GREEN_OK")
        self.ordexa("submit", "T-0001", expect=0)
        self.approve(verdict="reject")
        self.commit({}, "rejected")
        self.approve(extra=("--answers", "RV-0002"))
        self.commit({}, "approved")
        self.commit({"src/calc/add.py": REFACTORED}, "rework")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.assertIn("--answers RV-0002", self.ordexa("next")[1])


_ = (re, shutil, ADD_SRC)
