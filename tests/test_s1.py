"""S1 table (§5.5.3): one end-to-end test per cell, rows A-G (task states) x events 1-8. Refusal cells check
that no Run is written and that the hint leads to a ✓ or a designed wait (F3)."""
import unittest

from state_support import ADD_SRC, ADD_TEST, REFACTORED, STRONGER, StateCase


class S1Tests(StateCase):

    def assertState(self, expected, task="T-0001"):
        records = self.progress(task)
        ok = [r for r in records if r.get("ok")]
        phase = {"RED_OK": "red", "GREEN_OK": "green", "REFACTOR_OK": "refactor", "L1_OK": "l1", "DONE": "close",
                 "ACTIVE": "begin"}[expected]
        self.assertEqual(ok[-1]["phase"], phase, records[-1])

    def reviewed(self, verdict):
        before = len(self.ledger("review")) if (self.root / ".ordexa/ledger/project/review.jsonl").exists() else 0
        code, out = self.approve(verdict=verdict)
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.ledger("review")), before + 1)
        return self.ledger("review")[-1]

    # Row A: TODO
    def test_S1_A1_begin(self):
        self.use("TODO")
        self.refused("begin", "T-0002", text="dependencies are not DONE")
        self.assertState("ACTIVE")
        self.assertIn("**/.gitignore", self.progress()[-1]["classes"]["config"])
        self.assertNotIn("docs", self.progress()[-1]["classes"], "PLAN v4.1: no default docs class")
        self.assertTrue(self.progress()[-1]["env"]["pytest"])

    def test_S1_A2_run_red(self):
        self.use("TODO")
        self.refused("run", "red", text="no task is in progress")

    def test_S1_A3_run_green(self):
        self.use("TODO")
        self.refused("run", "green", text="no task is in progress")

    def test_S1_A4_run_refactor(self):
        self.use("TODO")
        self.refused("run", "refactor", text="no task is in progress")

    def test_S1_A5_submit(self):
        self.use("TODO")
        self.refused("submit", "T-0001", text="submit needs GREEN_OK or REFACTOR_OK")

    def test_S1_A6_review_approve(self):
        self.use("TODO")
        self.assertEqual(self.reviewed("approve")["verdict"], "approve")

    def test_S1_A7_review_reject(self):
        self.use("TODO")
        self.assertEqual(self.reviewed("reject")["verdict"], "reject")

    def test_S1_A8_close(self):
        self.use("TODO")
        self.refused("close", "T-0001", text="has not begun")

    # Row B: ACTIVE
    def test_S1_B1_begin(self):
        self.use("ACTIVE")
        self.refused("begin", "T-0002", text="T-0001 is in progress; one task at a time")

    def test_S1_B2_run_red(self):
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": "def test_adds__SC_0001():\n    assert True\n"}, "weak")
        self.ordexa("run", "red", expect=1)
        self.assertEqual(self.progress()[-1]["ok"], False, "a ✗ RED is written and stays ACTIVE")
        self.assertState("ACTIVE")
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.assertState("RED_OK")

    def test_S1_B2_red_on_the_begin_commit(self):
        self.use("TODO")
        self.commit({"tests/test_add.py": ADD_TEST}, "tests before begin")
        self.ordexa("begin", "T-0001", expect=0)
        self.ordexa("run", "red", expect=0)
        self.assertState("RED_OK")

    def test_S1_B3_run_green(self):
        self.use("ACTIVE")
        self.refused("run", "green", text="run red first")

    def test_S1_B4_run_refactor(self):
        self.use("ACTIVE")
        self.refused("run", "refactor", text="run red first")

    def test_S1_B5_submit(self):
        self.use("ACTIVE")
        self.refused("submit", "T-0001", text="submit needs GREEN_OK")

    def test_S1_B6_review_approve(self):
        self.use("ACTIVE")
        self.reviewed("approve")

    def test_S1_B7_review_reject(self):
        self.use("ACTIVE")
        self.reviewed("reject")

    def test_S1_B8_close(self):
        self.use("ACTIVE")
        self.refused("close", "T-0001", code="E16")

    # Row C: RED_OK
    def test_S1_C1_begin(self):
        self.use("RED_OK")
        self.refused("begin", "T-0002", text="one task at a time")

    def test_S1_C2_before_green_attempt(self):
        self.use("RED_OK")
        self.commit({"tests/test_add.py": ADD_TEST.replace("add(2, 3) == 5", "add(2, 2) == 4")}, "retest")
        self.assertIn("I02", self.ordexa("run", "red", "--unproven", "SC_0001", expect=1)[1],
                      "F08: no --unproven before the first GREEN attempt")
        self.ordexa("run", "red", expect=0)
        self.assertEqual(self.progress()[-1]["test_change"], [], "no test change before the first GREEN attempt")
        self.assertState("RED_OK")

    def test_S1_C2_after_green_attempt(self):
        self.use("RED_OK")
        self.commit({"src/calc/add.py": "def add(a, b):\n    return 0\n"}, "wrong")
        self.ordexa("run", "green", expect=1)
        self.commit({"tests/test_add.py": ADD_TEST.replace("add(2, 3) == 5", "add(2, 3) != 0")}, "retest")
        self.ordexa("run", "red", expect=0)
        self.assertIn("accepted test SC_0001 changed", self.progress()[-1]["test_change"])
        self.assertState("RED_OK")

    def test_S1_C3_run_green(self):
        self.use("RED_OK")
        self.commit({"src/calc/add.py": "def add(a, b):\n    return 0\n"}, "wrong")
        self.ordexa("run", "green", expect=1)
        self.assertState("RED_OK")
        self.commit({"src/calc/add.py": ADD_SRC}, "right")
        self.ordexa("run", "green", expect=0)
        self.assertState("GREEN_OK")

    def test_S1_C4_run_refactor(self):
        self.use("RED_OK")
        self.refused("run", "refactor", text="run green first")

    def test_S1_C5_submit(self):
        self.use("RED_OK")
        self.refused("submit", "T-0001", text="submit needs GREEN_OK")

    def test_S1_C6_review_approve(self):
        self.use("RED_OK")
        self.reviewed("approve")

    def test_S1_C7_review_reject(self):
        self.use("RED_OK")
        self.reviewed("reject")

    def test_S1_C8_close(self):
        self.use("RED_OK")
        self.refused("close", "T-0001", code="E16")

    # Row D: GREEN_OK
    def test_S1_D1_begin(self):
        self.use("GREEN_OK")
        self.refused("begin", "T-0002", text="one task at a time")

    def test_S1_D2_run_red(self):
        self.use("GREEN_OK")
        self.commit({"tests/test_add.py": STRONGER}, "stronger")
        self.ordexa("run", "red", "--unproven", "SC_0001", expect=0)
        self.assertState("RED_OK")
        self.assertIn("accepted test SC_0001 changed", self.progress()[-1]["test_change"])

    def test_S1_D3_run_green(self):
        self.use("GREEN_OK")
        self.commit({"src/calc/add.py": "def add(a, b):\n    return b + a\n"}, "again")
        self.ordexa("run", "green", expect=0)
        self.assertState("GREEN_OK")
        self.commit({"src/calc/add.py": "def add(a, b):\n    return 1\n"}, "broken")
        self.ordexa("run", "green", expect=1)
        self.assertState("GREEN_OK")
        self.refused("submit", "T-0001", text="HEAD has changes not run since green")

    def test_S1_D4_run_refactor(self):
        self.use("GREEN_OK")
        self.commit({"src/calc/add.py": REFACTORED}, "refactor")
        self.ordexa("run", "refactor", expect=0)
        self.assertState("REFACTOR_OK")

    def test_S1_D5_submit(self):
        self.use("GREEN_OK")
        self.assertIn("L1_OK", self.ordexa("submit", "T-0001", expect=0)[1])
        self.assertState("L1_OK")

    def test_S1_D5_submit_with_unrun_commits(self):
        self.use("GREEN_OK")
        self.commit({"src/calc/add.py": REFACTORED}, "unrun")
        self.refused("submit", "T-0001", text="HEAD has changes not run since green")

    def test_S1_D6_review_approve(self):
        self.use("GREEN_OK")
        self.reviewed("approve")

    def test_S1_D7_review_reject(self):
        self.use("GREEN_OK")
        self.reviewed("reject")
        out = self.ordexa("next")[1]
        self.assertIn("Rejected by fresh-session", out)

    def test_S1_D8_close(self):
        self.use("GREEN_OK")
        self.refused("close", "T-0001", code="E16")

    # Row E: REFACTOR_OK
    def test_S1_E1_begin(self):
        self.use("REFACTOR_OK")
        self.refused("begin", "T-0002", text="one task at a time")

    def test_S1_E2_run_red(self):
        self.use("REFACTOR_OK")
        self.commit({"tests/test_add.py": STRONGER}, "stronger")
        self.ordexa("run", "red", "--unproven", "SC_0001", expect=0)
        self.assertState("RED_OK")

    def test_S1_E3_run_green(self):
        self.use("REFACTOR_OK")
        self.commit({"src/calc/add.py": ADD_SRC}, "back")
        self.ordexa("run", "green", expect=0)
        self.assertState("GREEN_OK")

    def test_S1_E4_run_refactor(self):
        self.use("REFACTOR_OK")
        self.commit({"src/calc/add.py": "def add(a, b):\n    result = a + b\n    return result\n"}, "again")
        self.ordexa("run", "refactor", expect=0)
        self.assertState("REFACTOR_OK")

    def test_S1_E5_submit(self):
        self.use("REFACTOR_OK")
        self.ordexa("submit", "T-0001", expect=0)
        self.assertState("L1_OK")

    def test_S1_E6_review_approve(self):
        self.use("REFACTOR_OK")
        self.reviewed("approve")

    def test_S1_E7_review_reject(self):
        self.use("REFACTOR_OK")
        self.reviewed("reject")
        self.assertIn("Rejected by", self.ordexa("next")[1])

    def test_S1_E8_close(self):
        self.use("REFACTOR_OK")
        self.refused("close", "T-0001", code="E16")

    # Row F: L1_OK
    def test_S1_F1_begin(self):
        self.use("L1_OK")
        self.refused("begin", "T-0002", text="one task at a time")

    def test_S1_F2_run_red(self):
        self.use("L1_OK")
        self.commit({"tests/test_add.py": STRONGER}, "stronger")
        self.ordexa("run", "red", "--unproven", "SC_0001", expect=0)
        self.assertState("RED_OK")

    def test_S1_F3_run_green(self):
        self.use("L1_OK")
        self.commit({"src/calc/add.py": "def add(a, b):\n    return b + a\n"}, "again")
        self.ordexa("run", "green", expect=0)
        self.assertState("GREEN_OK")
        self.refused("close", "T-0001", code="E16")

    def test_S1_F4_run_refactor(self):
        self.use("L1_OK")
        self.commit({"src/calc/add.py": REFACTORED}, "refactor")
        self.ordexa("run", "refactor", expect=0)
        self.assertState("REFACTOR_OK")

    def test_S1_F5_submit(self):
        self.use("L1_OK")
        self.assertIn("already L1_OK", self.ordexa("submit", "T-0001", expect=0)[1])
        self.approve()
        self.commit({}, "a tool file only")
        self.assertIn("already L1_OK", self.ordexa("submit", "T-0001", expect=0)[1])
        self.commit({"src/calc/add.py": REFACTORED}, "unrun")
        self.refused("submit", "T-0001", text="HEAD has changes not run since L1")

    def test_S1_F6_review_approve(self):
        self.use("L1_OK")
        self.reviewed("approve")

    def test_S1_F7_review_reject(self):
        self.use("L1_OK")
        review = self.reviewed("reject")
        self.commit({}, "review")
        out = self.ordexa("next")[1]
        self.assertIn("needs a review (rejection)", out)
        self.assertIn("--answers " + review["id"], out)
        self.assertIn("Or rework", out)

    def test_S1_F8_close(self):
        self.use("L1_OK")
        self.assertIn("DONE@L1", self.ordexa("close", "T-0001", expect=0)[1])
        self.assertState("DONE")
        self.assertEqual(sorted(self.progress()[-1]["baseline"]), ["SC_0001"])

    # Row G: DONE@L1
    def test_S1_G1_begin(self):
        self.use("DONE")
        self.refused("begin", "T-0001", text="already DONE")

    def test_S1_G2_run_red(self):
        self.use("DONE")
        self.refused("run", "red", text="no task is in progress")

    def test_S1_G3_run_green(self):
        self.use("DONE")
        self.refused("run", "green", text="no task is in progress")

    def test_S1_G4_run_refactor(self):
        self.use("DONE")
        self.refused("run", "refactor", text="no task is in progress")

    def test_S1_G5_submit(self):
        self.use("DONE")
        self.refused("submit", "T-0001", text="submit needs GREEN_OK")

    def test_S1_G6_review_approve(self):
        self.use("DONE")
        self.reviewed("approve")

    def test_S1_G7_review_reject(self):
        self.use("DONE")
        self.reviewed("reject")
        self.commit({}, "review")
        self.assertIn("is DONE but was rejected (已完成的任务被驳回)", self.ordexa("verify")[1])

    def test_S1_G8_close(self):
        self.use("DONE")
        self.refused("close", "T-0001", text="already DONE")


if __name__ == "__main__":
    unittest.main()
