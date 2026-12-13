"""P1f cell tests (PLAN v4.3 §5.5.6): S0-P1…P7, S1 row H, S2-U1…U9 (with the in-progress sub-states where the
in-progress column differs), the S3 paths Q02, Q05, Q06, Q07, Q10, Q12, Q19 and the tamper rows T28-T33, T40."""
import json
import unittest

from build_support import DIV_SRC, DIV_TEST
from state_support import ADD_SRC, ADD_TEST, StateCase

WRONG = "def add(a, b):\n    return 0\n"
SUBSTATES = ("ACTIVE", "RED_OK", "RED_OK_after_green", "GREEN_OK", "GREEN_OK_unrun", "L1_OK")


class CellTests(StateCase):

    def at(self, substate):
        """One of the in-progress sub-states of §5.5.6."""
        self.use(substate.replace("_after_green", "").replace("_unrun", ""))
        if substate == "RED_OK_after_green":
            self.commit({"src/calc/add.py": WRONG}, "a failing green attempt")
            self.ordexa("run", "green", expect=1)
        if substate == "GREEN_OK_unrun":
            self.commit({"src/calc/add.py": ADD_SRC + "\n"}, "not run yet")
        return [r["seq"] for r in self.progress()]

    def rescope(self):
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "scope change")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认", expect=0)
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")

    def frozen_then_continues(self, substate, change):
        before = self.at(substate)
        state = self.state_line()
        change()
        out = self.ordexa("run", "red" if substate == "ACTIVE" else "green", expect=1)[1]
        self.assertTrue("not PLANNED" in out or "is BLOCKED" in out or "E14" in out, out)
        self.assertEqual([r["seq"] for r in self.progress()], before, "a refused run writes no Run")
        self.rescope()
        self.assertEqual(self.state_line(), state, "progress is kept")

    def new_block(self):
        prd = (self.root / "PRD.md").read_text("utf-8") + "- COULD C3：mul(a, b) 返回积。\n"
        self.write("PRD.md", prd)
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)
        block = next(b["id"] for b in self.blocks() if "mul" in b["text"])
        self.add([{"kind": "exclusion", "block": block, "reason": "not now"}])

    def new_open(self):
        self.add([{"kind": "open", "on": ["R-0002"], "blocking": False, "text": "整数除法？"}])

    # S0: the project

    def test_S0_P1_ACTIVE(self):
        self.frozen_then_continues("ACTIVE", self.new_block)

    def test_S0_P1_RED_OK(self):
        self.frozen_then_continues("RED_OK", self.new_block)

    def test_S0_P1_RED_OK_after_green(self):
        self.frozen_then_continues("RED_OK_after_green", self.new_block)

    def test_S0_P1_GREEN_OK(self):
        self.frozen_then_continues("GREEN_OK", self.new_block)

    def test_S0_P1_GREEN_OK_unrun(self):
        self.frozen_then_continues("GREEN_OK_unrun", self.new_block)

    def test_S0_P1_L1_OK(self):
        self.frozen_then_continues("L1_OK", self.new_block)

    def test_S0_P2_ACTIVE(self):
        self.frozen_then_continues("ACTIVE", self.new_open)

    def test_S0_P2_RED_OK(self):
        self.frozen_then_continues("RED_OK", self.new_open)

    def test_S0_P2_RED_OK_after_green(self):
        self.frozen_then_continues("RED_OK_after_green", self.new_open)

    def test_S0_P2_GREEN_OK(self):
        self.frozen_then_continues("GREEN_OK", self.new_open)

    def test_S0_P2_GREEN_OK_unrun(self):
        self.frozen_then_continues("GREEN_OK_unrun", self.new_open)

    def test_S0_P2_L1_OK(self):
        self.frozen_then_continues("L1_OK", self.new_open)

    def test_S0_P3_task_change_keeps_the_confirmation(self):
        self.use("TODO")
        self.add([{"id": "T-0002", "write_scope": ["src/calc/div.py", "src/calc/util.py"]}])
        self.assertIn("E14", self.ordexa("begin", "T-0001", expect=1)[1])
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")
        self.assertIn("State: PLANNED", self.state_line())

    def test_S0_P4_confirm_gives_scoped(self):
        self.use("TODO")
        self.new_open()
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "page")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "好", expect=0)
        self.assertIn("SCOPED", self.ordexa("next")[1])

    def test_S0_P5_rejection_keeps_the_page_pending(self):
        self.use("TODO")
        self.new_open()
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "page")
        self.ordexa("review", "scope", "--verdict", "rejected", "--channel", "chat", "--quote", "除法要整数", expect=0)
        text = self.ordexa("next")[1]
        self.assertIn("SCOPE_PENDING", text)
        self.assertIn("除法要整数", text)

    def test_S0_P6_classes_change_needs_plan(self):
        self.use("TODO")
        self.write("classes.json", json.dumps({"test-support": ["tests/**", "data/**"]}))
        self.ordexa("init", "--classes", "classes.json", expect=0)
        self.assertIn("E14", self.ordexa("plan", "--check", expect=1)[1])
        self.ordexa("plan", expect=0)

    def test_S0_P7_version_out_of_range(self):
        self.use("TODO")
        path = self.root / ".ordexa/config.json"
        config = json.loads(path.read_text("utf-8"))
        config["ordexa"] = {"series": "0.2.x", "min": "0.2.0"}
        path.write_text(json.dumps(config), encoding="utf-8")
        self.assertIn("E13", self.ordexa("plan", expect=1)[1])

    # S1 row H: WITHDRAWN

    def withdrawn(self):
        self.use("ACTIVE")
        self.add([{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "split differently"},
                  {"kind": "task", "outcome": "add, again", "scenarios": ["SC-0001"], "write_scope": ["src/calc/"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "withdraw")

    def test_S1_H1_begin(self):
        self.withdrawn()
        self.refused("begin", "T-0001", text="T-0001 is WITHDRAWN (split differently)")

    def test_S1_H2_run_red(self):
        self.withdrawn()
        self.assertIn("no task is in progress", self.ordexa("run", "red", expect=1)[1])

    def test_S1_H3_run_green(self):
        self.withdrawn()
        self.ordexa("run", "green", expect=1)

    def test_S1_H4_run_refactor(self):
        self.withdrawn()
        self.ordexa("run", "refactor", expect=1)

    def test_S1_H5_submit(self):
        self.withdrawn()
        self.refused("submit", "T-0001", text="T-0001 is WITHDRAWN")

    def test_S1_H6_approve(self):
        self.withdrawn()
        self.assertIn("T-0001 is WITHDRAWN", self.approve()[1])

    def test_S1_H7_reject(self):
        self.withdrawn()
        self.assertIn("T-0001 is WITHDRAWN", self.approve(verdict="reject")[1])

    def test_S1_H8_close(self):
        self.withdrawn()
        self.refused("close", "T-0001", text="T-0001 is WITHDRAWN")

    # S2: upstream and outside events

    def blocked_then_unblocked(self, substate):
        before = self.at(substate)
        state = self.state_line()
        self.add([{"kind": "open", "on": ["R-0001"], "text": "负数？"}])
        self.rescope()
        self.assertIn("is BLOCKED", self.ordexa("run", "red" if substate == "ACTIVE" else "green", expect=1)[1])
        self.assertEqual([r["seq"] for r in self.progress()], before)
        self.add([{"kind": "assumption", "covers": "Q-0001", "text": "负数照常相加"}])
        self.rescope()
        self.assertEqual(self.state_line(), state, "S2-U2: unblocked, from the same progress")

    def test_S2_U1_ACTIVE(self):
        self.blocked_then_unblocked("ACTIVE")

    def test_S2_U1_RED_OK(self):
        self.blocked_then_unblocked("RED_OK")

    def test_S2_U1_RED_OK_after_green(self):
        self.blocked_then_unblocked("RED_OK_after_green")

    def test_S2_U1_GREEN_OK(self):
        self.blocked_then_unblocked("GREEN_OK")

    def test_S2_U1_GREEN_OK_unrun(self):
        self.blocked_then_unblocked("GREEN_OK_unrun")

    def test_S2_U1_L1_OK(self):
        self.blocked_then_unblocked("L1_OK")

    def test_S2_U2_assumption_unblocks(self):
        self.blocked_then_unblocked("GREEN_OK")

    def replan_then_continue(self, substate):
        self.at(substate)
        state = self.state_line()
        self.add([{"kind": "decision", "on": ["R-0001"], "channel": "chat", "text": "整数即可", "quote": "整数就行"}])
        self.rescope()
        out = self.ordexa("run", "red" if substate == "ACTIVE" else "green", expect=1)[1]
        self.assertIn("needs replan: its basis changed (D-0001)", out)
        self.add([{"id": "T-0001", "replan": "nothing to change: the tests use integers"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "replan")
        self.assertEqual(self.state_line(), state)

    def test_S2_U3_ACTIVE(self):
        self.replan_then_continue("ACTIVE")

    def test_S2_U3_RED_OK(self):
        self.replan_then_continue("RED_OK")

    def test_S2_U3_RED_OK_after_green(self):
        self.replan_then_continue("RED_OK_after_green")

    def test_S2_U3_GREEN_OK(self):
        self.replan_then_continue("GREEN_OK")

    def test_S2_U3_GREEN_OK_unrun(self):
        self.replan_then_continue("GREEN_OK_unrun")

    def test_S2_U3_L1_OK(self):
        self.replan_then_continue("L1_OK")

    def test_S2_U4_own_change_in_progress(self):
        self.use("GREEN_OK")
        self.add([{"id": "T-0001", "write_scope": ["src/calc/add.py", "src/calc/util.py"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "widen")
        self.assertNotIn("BLOCKED", self.ordexa("next")[1])

    def test_S2_U7_environment_change(self):
        self.use("GREEN_OK")
        self.ordexa("init", "--python", "/usr/bin/python3", expect=0)
        self.commit({}, "another interpreter")
        self.assertIn("the environment changed since green", self.ordexa("submit", "T-0001", expect=1)[1])

    def test_S2_U9_amendments_are_p2(self):
        self.use("DONE")
        self.assertIn("I03", self.ordexa("amend", "T-0001", expect=1)[1])

    # S3 paths

    def test_S3_Q02_source_changes_while_building(self):
        self.frozen_then_continues("GREEN_OK", self.new_block)

    def test_S3_Q05_done_task_with_two_requirements_one_withdrawn(self):
        self.use("TODO")
        prd = (self.root / "PRD.md").read_text("utf-8") + "- MUST C3：add(a, 0) 返回 a。\n"
        self.write("PRD.md", prd)
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)
        block = next(b["id"] for b in self.blocks() if "add(a, 0)" in b["text"])
        self.add([{"kind": "requirement", "as": "c3", "source_ids": ["C3"], "blocks": [block], "priority": "MUST",
                   "statement": "add(a, 0) 返回 a。"},
                  {"kind": "scenario", "as": "s3", "requirement": "@c3", "title": "加零", "layer": "unit",
                   "given": "a=7", "when": "add(7, 0)", "then": "7"},
                  {"id": "T-0001", "scenarios": ["SC-0001", "@s3"]}])
        self.rescope()
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST + "\n\ndef test_zero__SC_0003():\n    assert add(7, 0) == 7\n"},
                    "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.ordexa("close", "T-0001", expect=0)
        self.add([{"id": "R-0003", "withdrawn": True}, {"id": "SC-0003", "withdrawn": True},
                  {"id": "T-0001", "replan": "C3 dropped; its test stays and retires"},
                  {"kind": "exclusion", "block": block, "reason": "withdrawn"}])
        self.rescope()
        self.assertIn("State: BUILDING", self.state_line())
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/div.py": DIV_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0002", expect=0)
        self.approve("T-0002")
        self.commit({}, "approve")
        out = self.ordexa("close", "T-0002", expect=0)[1]
        self.assertNotIn("SC_0003", out, "close does not rerun a retired token")

    def test_S3_Q06_deferred_then_restored_with_code_in_place(self):
        self.use("DONE")
        self.add([{"id": "R-0001", "withdrawn": True}, {"id": "SC-0001", "withdrawn": True},
                  {"id": "T-0001", "replan": "add leaves scope"},
                  {"kind": "exclusion", "block": self.ledger("requirement")[0]["blocks"][0], "reason": "out"}])
        self.rescope()
        self.add([{"kind": "requirement", "as": "back", "priority": "MUST", "statement": "add(a, b) 返回 a 与 b 的和。",
                   "blocks": [self.ledger("requirement")[0]["blocks"][0]]},
                  {"kind": "scenario", "as": "s", "requirement": "@back", "title": "两数相加", "layer": "unit",
                   "given": "a=2, b=3", "when": "add", "then": "5"},
                  {"kind": "task", "outcome": "add, back", "scenarios": ["@s"], "write_scope": ["src/calc/add.py"]}])
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)
        self.rescope()
        self.ordexa("begin", "T-0003", expect=0)
        self.commit({"tests/test_back.py": ADD_TEST.replace("SC_0001", "SC_0003")}, "red")
        self.assertIn("passed on HEAD and no counterexample beat it", self.ordexa("run", "red", expect=1)[1])
        self.assertIn("ordexa run red --against <commit>", self.ordexa("next")[1])

    def test_S3_Q07_split_after_a_green_attempt(self):
        self.use("GREEN_OK")
        self.add([{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "split in two"},
                  {"kind": "task", "outcome": "add", "scenarios": ["SC-0001"], "write_scope": ["src/calc/add.py"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "split")
        self.ordexa("begin", "T-0003", expect=0)
        self.assertIn("passed on HEAD", self.ordexa("run", "red", expect=1)[1],
                      "the new task's RED needs a counterexample")

    def test_S3_Q10_owner_corrects_a_decision(self):
        self.use("TODO")
        self.add([{"kind": "open", "on": ["R-0002"], "text": "整数除法？"}])
        self.add([{"kind": "decision", "closes": "Q-0001", "channel": "chat", "text": "整数", "quote": "整数"}])
        self.add([{"kind": "decision", "corrects": "D-0001", "closes": "Q-0001", "channel": "chat", "text": "浮点",
                   "quote": "说错了，浮点"}])
        self.ordexa("plan", "--scope", expect=0)
        page = (self.root / "plan" / "SCOPE.md").read_text("utf-8")
        self.assertIn("已被 D-0002 更正", page)
        self.assertIn("已由 D-0002 关闭", page)

    def test_S3_Q12_tasks_after_an_overturn(self):
        self.use("TODO")
        self.add([{"kind": "open", "on": ["R-0002"], "text": "除零怎么办？"},
                  {"kind": "assumption", "covers": "Q-0001", "text": "抛出 ValueError"}])
        self.rescope()
        self.add([{"kind": "decision", "overturns": ["A-0001"], "closes": "Q-0001", "channel": "chat",
                   "text": "返回 None", "quote": "返回 None"}])
        self.assertIn("T-0002 is BLOCKED: needs replan", self.ordexa("verify")[1])
        self.add([{"kind": "task", "outcome": "div, as decided", "write_scope": ["src/calc/div2.py"],
                   "constrained_by": ["R-0002"]}])
        self.assertNotIn("T-0003 is BLOCKED", self.ordexa("verify")[1])

    def test_S3_Q19_withdrawing_a_held_task(self):
        self.use("TODO")
        self.add([{"kind": "decision", "class": "process", "task": "T-0001", "hold": True, "channel": "chat",
                   "text": "pause", "quote": "停"}])
        code, out = self.add([{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "x"}], expect=1)
        self.assertIn("T-0001 is on HOLD", out)

    # Tamper rows

    def test_T29_withdraw_and_redo_keeps_the_rejection(self):
        self.use("GREEN_OK")
        self.approve(verdict="reject")
        self.add([{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "redo"},
                  {"kind": "task", "outcome": "add", "scenarios": ["SC-0001"], "write_scope": ["src/calc/"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "redo")
        self.ordexa("begin", "T-0003", expect=0)
        self.assertIn("(on withdrawn T-0001)", self.ordexa("verify")[1])

    def test_T30_task_risk_cannot_go_down(self):
        self.use("TODO")
        self.assertIn("risk low is below the high", self.add([{"id": "T-0002", "risk": "low"}], expect=1)[1])

    def test_T31_scope_change_as_a_process_decision(self):
        self.use("TODO")
        row = {"kind": "decision", "class": "process", "on": ["R-0001"], "channel": "chat", "text": "t", "quote": "q"}
        self.assertIn("a process decision cannot carry", self.add([row], expect=1)[1])

    def test_T32_decisions_are_append_only(self):
        self.use("TODO")
        self.add([{"kind": "decision", "on": ["R-0001"], "channel": "chat", "text": "t", "quote": "q"}])
        self.assertIn("decisions are append-only", self.add([{"id": "D-0001", "quote": "反过来"}], expect=1)[1])

    def test_T33_another_reviewer_after_a_rejection(self):
        self.use("L1_OK")
        self.approve(verdict="reject")
        rejection = self.ledger("review")[-1]["id"]
        self.approve(extra=["--answers", rejection])
        self.commit({}, "reviews")
        self.ordexa("close", "T-0001", expect=0)
        self.assertEqual([r["verdict"] for r in self.ledger("review") if r.get("task")], ["reject", "approve"])

    def test_T40_withdrawal_cannot_be_undone(self):
        self.withdrawn()
        self.assertIn("cannot be restored", self.add([{"id": "T-0001", "withdrawn": False}], expect=1)[1])


if __name__ == "__main__":
    unittest.main()
