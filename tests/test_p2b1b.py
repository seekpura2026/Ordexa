"""P2b-1b regressions (PLAN v4.20 §8 "P2b-1b 细则", items 1-12): fixes after the P2b-1 review. Every walk goes
through ``next`` and the refusals' paths only (``walk``, or the command ``next``'s Then line prints)."""
import json
import re

from build_support import DIV_SRC, DIV_TEST
from state_support import ADD_SRC, ADD_TEST, dollar_lines
from test_p2b1 import EXACT_SRC, EXACT_TEST, THEN, P2b1Case


class P2b1bCase(P2b1Case):

    def then(self):
        """Run the one command ``next``'s Then line prints (the agent's step when Write names nothing to write)."""
        line = next(x for x in self.ordexa("next")[1].splitlines() if x.startswith("Then:"))[6:].strip()
        self.assertNotIn("<", line, line)
        return self.ordexa(*line.split()[1:])[1]

    def to_review(self, task="T-0001", answers=None):
        """From L1_OK through next: the review, then the close next prints."""
        self.assertIn("needs a review", self.ordexa("next")[1])
        self.approve(task, extra=("--answers", answers) if answers else ())
        self.commit({}, "approved")
        self.assertEqual(self.walk(self.ordexa("next")[1]), "ok")
        self.assertEqual(self.state_line(), "State: BUILDING (profile DELIVERY)")

    def moved_in(self, change=None):
        """T-0002 DONE too; an amendment moves SC-0002 into T-0001 (changing it); T-0001 begun again."""
        self.use("DONE")
        self.finish_t2()
        rows = [{"id": "T-0001", "scenarios": ["SC-0001", "SC-0002"], "write_scope": ["src/calc/add.py",
                                                                                     "src/calc/div.py"]},
                {"id": "T-0002", "scenarios": []}] + ([dict(change, id="SC-0002")] if change else [])
        self.walk(self.add(rows, expect=1)[1])
        self.walk(self.ordexa("next")[1])


class ItemTests(P2b1bCase):

    def test_1_a_moved_in_scenario_is_a_new_test(self):
        self.moved_in({"then": "抛出 ValueError（说明 b 为 0）"})
        entry = [r for r in self.progress() if "reopen" in r][-1]
        self.assertEqual(list(entry["collected"]), ["SC_0001"], "only the tokens it held at its last close")
        text = self.ordexa("next")[1]
        self.assertIn("SC_0002 is new to T-0001: its test must fail on HEAD", text)
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertIn("passed on HEAD and no counterexample beat it", out)
        self.assertNotIn("unchanged", out)
        self.assertNotIn("--unproven", out.split("  fix:")[0])
        self.refused("submit", "T-0001", code="S01")

    def test_1_a_rebound_token_is_a_new_test(self):
        self.use("DONE")
        self.walk(self.redirect([{"id": "SC-0001", "token": "SC_9001"}], "SC-0001 token"))
        self.walk(self.ordexa("next")[1])
        self.assertEqual([r for r in self.progress() if "reopen" in r][-1]["collected"], {})
        self.commit({"tests/test_add.py": ADD_TEST.replace("SC_0001", "SC_9001")}, "rebound")
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertNotIn("--unproven SC_9001", out)
        self.assertNotIn("unchanged", out)

    def test_2_after_a_failed_red_next_offers_what_E09_offered(self):
        self.use("DONE")
        self.reopen_t1()
        self.commit({"src/calc/add.py": EXACT_SRC}, "src")
        self.then()
        self.assertIn("E09", self.then())
        text = self.ordexa("next")[1]
        self.assertIn("Then:  ordexa run red --unproven SC_0001", text)
        self.assertNotIn("--against", text)

    def test_3_a_line_that_changes_nothing_is_not_redirected(self):
        self.use("DONE")
        task = self.ledger("task")[0]
        self.add([{"id": "T-0001", "outcome": task["outcome"]}, {"id": "SC-0001", "then": "返回 5"}])
        out = self.ordexa("amend", "propose", "--from", self.batch([{"id": "T-0001", "outcome": task["outcome"]},
                                                                    {"kind": "amendment", "reason": "r"}]),
                          expect=1)[1]
        self.assertIn("nothing here needs an amendment: remove the amendment line and run ordexa add", out)
        self.add([{"id": "T-0001", "outcome": task["outcome"]}])

    def test_4_removing_a_retired_test_is_no_E17_key(self):
        self.use("DONE")
        self.ordexa("begin", "T-0002", expect=0)
        self.add([{"id": "SC-0001", "withdrawn": True}, {"id": "R-0001", "withdrawn": True},
                  {"kind": "exclusion", "block": self.ledger("requirement")[0]["blocks"][0], "reason": "out"}])
        self.ordexa("plan", "--scope", expect=0)
        self.confirm()
        self.ordexa("plan", expect=0)
        (self.root / "tests/test_add.py").unlink()
        self.commit({"tests/test_div.py": DIV_TEST}, "red 2, the retired test goes")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green 2")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0002", expect=0)
        self.assertNotIn("E17", self.ordexa("next")[1])

    def test_5_an_amendment_cannot_withdraw_a_DONE_task(self):
        self.use("DONE")
        rows = [{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "split"},
                {"kind": "amendment", "reason": "drop"}]
        out = self.ordexa("amend", "propose", "--from", self.batch(rows), expect=1)[1]
        self.assertIn('T-0001 is DONE and cannot be withdrawn: reopen it first with an amendment ({"kind":"amendment",'
                      '"reason":"<why>","reopen":["T-0001"]})', out)
        out = self.add(rows[:1], expect=1)[1]
        self.assertIn("reopen it first with an amendment", out)
        self.assertIn("fix: A DONE task changes only through an amendment", out)

    def test_6_propose_refuses_new_E04_E06(self):
        self.use("DONE")
        rows = [{"kind": "requirement", "statement": "新需求", "priority": "MUST"},
                {"id": "SC-0001", "then": THEN}, {"kind": "amendment", "reason": "r"}]
        out = self.ordexa("amend", "propose", "--from", self.batch(rows), expect=1)[1]
        self.assertIn("E06", out)

    def test_7_waiting_is_transitive_through_DONE_tasks(self):
        self.use("DONE")
        self.finish_t2()
        self.add([{"kind": "task", "outcome": "后续", "scenarios": [], "write_scope": ["src/calc/later.py"],
                   "depends_on": ["T-0002"], "constrained_by": ["R-0002"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "T-0003")
        self.walk(self.redirect([{"id": "SC-0001", "then": THEN}], "SC-0001 then"))
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")
        out = self.ordexa("verify")[1]
        self.assertIn("T-0003 is waiting: depends on T-0001 (REOPENED)", out)

    def test_8_a_tests_only_amendment_changes_no_view(self):
        CellTestsShim.e17_then_revise(self)
        self.assertNotIn("replan", json.dumps(self.ledger("task")[0]))
        self.assertIn("State: BUILDING", self.ordexa("next")[1])

    def test_9_tasks_reasons_and_their_refusals(self):
        self.use("DONE")
        rows = [{"id": "SC-0001", "then": THEN}, {"kind": "amendment", "reason": "r", "tasks": {"T-0002": "x"}}]
        out = self.ordexa("amend", "propose", "--from", self.batch(rows), expect=1)[1]
        self.assertIn("T-0002 is not DONE: drop it from tasks", out)
        rows[1]["tasks"] = {"T-0001": "owner: then"}
        self.ordexa("amend", "propose", "--from", self.batch(rows), expect=0)

    def test_10_same_work_candidates_and_the_config_line_rule(self):
        import sys
        from support import REPO
        sys.path.insert(0, str(REPO))
        from ordexa.history import _config_key
        self.assertFalse(_config_key("[flake8]\nmax = 1\n", "[flake8]\nmax = 1\nexclude = build\n"))
        self.assertTrue(_config_key("[pytest]\naddopts = -q\n", "[pytest]\naddopts = -q\nmarkers = x\n"))
        self.assertTrue(_config_key("[pytest]\naddopts = -q\n", "[pytest]\naddopts = -x\n"))

    def test_11_damaged_local_files_never_crash(self):
        self.use("TODO")
        target = self.root / ".ordexa/local/amend/proposal.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text('{"batch": "x', encoding="utf-8")
        self.assertNotIn("Traceback", self.ordexa("next")[1])
        out = self.ordexa("amend", "apply", expect=1)[1]
        self.assertIn("the stored proposal is damaged", out)
        self.assertIn("$ ordexa amend propose --from ordexa.batch.jsonl", out)
        path = self.root / ".ordexa/config.json"
        config = json.loads(path.read_text("utf-8"))
        config["ordexa"] = {"series": "x", "min": "abc"}
        path.write_text(json.dumps(config), encoding="utf-8")
        for args in (["next"], ["doctor"], ["add", "--from", self.batch([{"id": "R-0001", "risk": "low"}])]):
            self.assertNotIn("Traceback", self.ordexa(*args)[1])
        self.assertIn("Then:  ordexa doctor --migrate", self.ordexa("next")[1])
        self.assertIn("Migrated", self.ordexa("doctor", "--migrate", expect=0)[1])
        config["ordexa"] = {"series": "0.4.x", "min": "0.4.9"}
        path.write_text(json.dumps(config), encoding="utf-8")
        self.assertIn("newer than", self.ordexa("doctor", "--migrate", expect=1)[1])
        self.assertIn("wait: install ordexa", self.ordexa("next")[1])

    def test_12_one_line_reports_began_again_and_O04_per_cause(self):
        self.use("DONE")
        rows = [{"id": "SC-0001", "then": THEN, "given": "a=2, b=3（整数）"},
                {"kind": "amendment", "reason": "owner:\nfirst\nsecond"}]
        out = self.ordexa("amend", "propose", "--from", self.batch(rows), expect=0)[1]
        self.assertIn("owner: first second", out)
        self.ordexa("amend", "apply", expect=0)
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")
        self.assertIn("began again at RED_OK", self.ordexa("begin", "T-0001", expect=0)[1])
        bad = self.batch(["{not json", {"kind": "amendment", "reason": "r"}])
        out = self.ordexa("amend", "propose", "--from", bad, expect=1)[1]
        self.assertTrue(out.startswith("I01 ordexa.batch.jsonl:1"), out)


class CellTestsShim(P2b1bCase):
    def e17_then_revise(self):
        self.e17_at_l1()
        self.walk(self.ordexa("next")[1])


class WalkTests(P2b1bCase):
    """W3, W8 and W9 through next and the refusals' paths only."""

    def test_W3_src_first_the_old_test_still_passes(self):
        self.use("DONE")
        self.reopen_t1()
        self.commit({"src/calc/add.py": EXACT_SRC}, "src")
        self.assertIn("run GREEN", self.ordexa("next")[1])
        self.assertEqual(self.walk(self.ordexa("next")[1]), "ok")      # run green
        self.assertIn("run red once before submit", self.ordexa("next")[1])
        self.assertEqual(self.walk(self.ordexa("next")[1]), "ok")      # run red (E09) -> next -> --unproven
        red = [r for r in self.progress() if r["phase"] == "red"][-1]
        self.assertTrue(red["ok"] and red["unproven"] == ["SC_0001"], red.get("unproven"))
        self.then()                                                    # run green, as next prints
        self.assertEqual(self.walk(self.ordexa("next")[1]), "ok")      # submit
        self.to_review()

    def test_W8_the_counterexample_route_after_reentry(self):
        self.use("DONE")
        self.reopen_t1()
        self.commit({"src/calc/add.py": EXACT_SRC}, "src")
        self.assertEqual(self.walk(self.ordexa("next")[1]), "ok")      # run green
        self.commit({"tests/test_add.py": EXACT_TEST.replace("0.3", "0.30")}, "changed test, passes on HEAD")
        self.assertEqual(self.walk(self.ordexa("next")[1]), "wait")    # run red: E09 offers --against or --unproven
        then = next(x for x in self.ordexa("next")[1].splitlines() if x.startswith("Then:"))
        unproven = re.search(r"ordexa run red (--unproven \S+)", then).group(0)
        self.assertNotIn("Traceback", self.ordexa(*unproven.split()[1:], expect=0)[1])  # the printed --unproven
        self.then()                                                    # run green
        self.assertEqual(self.walk(self.ordexa("next")[1]), "ok")      # submit
        self.to_review()

    def test_W9_a_scenario_changed_at_L1_OK(self):
        self.use("DONE")
        self.reopen_t1()
        self.w1()
        self.assertEqual(self.walk(self.ordexa("next")[1]), "ok")      # submit
        self.approve()
        self.commit({}, "approved")
        self.add([{"id": "SC-0001", "then": THEN + "（再改）"}])
        self.assertEqual(self.walk(self.ordexa("next")[1]), "ok")      # plan
        self.commit({}, "changed at L1")
        self.assertIn("run red (L1 is voided)", self.ordexa("next")[1])
        self.assertIn("E09", self.then())                              # run red, as next prints: its test is unchanged
        self.assertEqual(self.walk(self.ordexa("next")[1]), "ok")      # next: --unproven
        self.then()                                                    # run green
        self.assertEqual(self.walk(self.ordexa("next")[1]), "ok")      # submit
        self.to_review()


_ = (re, ADD_SRC, dollar_lines)
