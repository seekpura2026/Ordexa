"""P1f-2 M1: every S2 row's in-progress column at all six sub-states (PLAN v4.4 §5.5.6). Each test makes the event,
then walks the printed hints with ``follow()`` until a success or a designed wait (a loop fails the test)."""
import json
import unittest

from state_support import ADD_SRC, StateCase

WRONG = "def add(a, b):\n    return 0\n"


class SubstateTests(StateCase):

    def at(self, substate):
        self.use(substate.replace("_after_green", "").replace("_unrun", ""))
        if substate == "RED_OK_after_green":
            self.commit({"src/calc/add.py": WRONG}, "a failing green attempt")
            self.ordexa("run", "green", expect=1)
        if substate == "GREEN_OK_unrun":
            self.commit({"src/calc/add.py": ADD_SRC + "\n"}, "not run yet")

    def rescope(self):
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "scope change")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认", expect=0)
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")

    def walk(self, expect=("ok", "wait")):
        text = self.ordexa("next")[1]
        self.assertIn(self.follow(text), expect, text)
        return text

    def row(self, substate, event):
        self.at(substate)
        getattr(self, "event_" + event)()

    # The events

    def event_U1(self):
        self.add([{"kind": "open", "on": ["R-0001"], "text": "负数怎么处理？"}])
        self.rescope()
        text = self.walk(("wait",))
        self.assertIn("T-0001 is blocked by Q-0001: “负数怎么处理？”", text)

    def event_U2(self):
        self.add([{"kind": "open", "on": ["R-0001"], "text": "负数怎么处理？"}])
        self.rescope()
        self.add([{"kind": "decision", "closes": "Q-0001", "channel": "chat", "text": "照常相加", "quote": "照常加"}])
        self.rescope()
        self.assertNotIn("blocked", self.walk())

    def event_U3(self):
        self.add([{"kind": "decision", "on": ["R-0001"], "channel": "chat", "text": "整数即可", "quote": "整数就行"}])
        self.rescope()
        text = self.walk(("wait",))
        self.assertIn('{"id":"T-0001","replan":', text)
        self.add([{"id": "T-0001", "replan": "nothing to change: the tests use integers"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "replan")
        self.walk()

    def event_U4(self):
        self.add([{"id": "T-0001", "write_scope": ["src/calc/add.py", "src/calc/util.py"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "widen")
        self.walk()

    def event_U5(self):
        block = self.ledger("requirement")[0]["blocks"][0]
        self.add([{"id": "R-0001", "withdrawn": True}, {"id": "SC-0001", "withdrawn": True},
                  {"id": "T-0001", "replan": "add leaves the scope"},
                  {"kind": "exclusion", "block": block, "reason": "withdrawn"}])
        self.rescope()
        text = self.walk(("wait",))
        self.assertIn('{"id":"T-0001","withdrawn":true,"withdrawn_reason":', text)

    def event_U6(self):
        self.add([{"kind": "scenario", "as": "s", "requirement": "R-0001", "title": "零加零", "layer": "unit",
                   "given": "a=0, b=0", "when": "add", "then": "0"}, {"id": "T-0001", "scenarios": ["SC-0001", "@s"],
                                                                     "replan": "a second scenario"}])
        self.rescope()
        self.walk(("wait",))
        self.assertIn("SC_0003", self.ordexa("next")[1], "the new scenario is named while its test is missing")

    def event_U7(self):
        self.ordexa("init", "--python", "/usr/bin/python3", expect=0)
        self.commit({}, "another interpreter")
        text = self.ordexa("next")[1]
        self.assertIn("WARNING D01", text)

    def event_U8(self):
        self.add([{"kind": "decision", "class": "process", "task": "T-0001", "hold": True, "channel": "chat",
                   "text": "pause", "quote": "先停一下"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "hold")
        text = self.walk(("wait",))
        self.assertIn("“先停一下”", text)
        self.assertIn("the whole project stops", text)

    def event_U9(self):
        self.assertIn("I03", self.ordexa("amend", "T-0001", expect=1)[1])

    # S2-U1 … U9 × ACTIVE, RED_OK, RED_OK after a GREEN attempt, GREEN_OK, GREEN_OK with an unrun commit, L1_OK

    def test_S2_U1_ACTIVE(self): self.row("ACTIVE", "U1")  # noqa: E704
    def test_S2_U1_RED_OK(self): self.row("RED_OK", "U1")  # noqa: E704
    def test_S2_U1_RED_OK_after_green(self): self.row("RED_OK_after_green", "U1")  # noqa: E704
    def test_S2_U1_GREEN_OK(self): self.row("GREEN_OK", "U1")  # noqa: E704
    def test_S2_U1_GREEN_OK_unrun(self): self.row("GREEN_OK_unrun", "U1")  # noqa: E704
    def test_S2_U1_L1_OK(self): self.row("L1_OK", "U1")  # noqa: E704
    def test_S2_U2_ACTIVE(self): self.row("ACTIVE", "U2")  # noqa: E704
    def test_S2_U2_RED_OK(self): self.row("RED_OK", "U2")  # noqa: E704
    def test_S2_U2_RED_OK_after_green(self): self.row("RED_OK_after_green", "U2")  # noqa: E704
    def test_S2_U2_GREEN_OK(self): self.row("GREEN_OK", "U2")  # noqa: E704
    def test_S2_U2_GREEN_OK_unrun(self): self.row("GREEN_OK_unrun", "U2")  # noqa: E704
    def test_S2_U2_L1_OK(self): self.row("L1_OK", "U2")  # noqa: E704
    def test_S2_U3_ACTIVE_follow(self): self.row("ACTIVE", "U3")  # noqa: E704
    def test_S2_U3_RED_OK_follow(self): self.row("RED_OK", "U3")  # noqa: E704
    def test_S2_U3_RED_OK_after_green_follow(self): self.row("RED_OK_after_green", "U3")  # noqa: E704
    def test_S2_U3_GREEN_OK_follow(self): self.row("GREEN_OK", "U3")  # noqa: E704
    def test_S2_U3_GREEN_OK_unrun_follow(self): self.row("GREEN_OK_unrun", "U3")  # noqa: E704
    def test_S2_U3_L1_OK_follow(self): self.row("L1_OK", "U3")  # noqa: E704
    def test_S2_U4_ACTIVE(self): self.row("ACTIVE", "U4")  # noqa: E704
    def test_S2_U4_RED_OK(self): self.row("RED_OK", "U4")  # noqa: E704
    def test_S2_U4_RED_OK_after_green(self): self.row("RED_OK_after_green", "U4")  # noqa: E704
    def test_S2_U4_GREEN_OK(self): self.row("GREEN_OK", "U4")  # noqa: E704
    def test_S2_U4_GREEN_OK_unrun(self): self.row("GREEN_OK_unrun", "U4")  # noqa: E704
    def test_S2_U4_L1_OK(self): self.row("L1_OK", "U4")  # noqa: E704
    def test_S2_U5_ACTIVE(self): self.row("ACTIVE", "U5")  # noqa: E704
    def test_S2_U5_RED_OK(self): self.row("RED_OK", "U5")  # noqa: E704
    def test_S2_U5_RED_OK_after_green(self): self.row("RED_OK_after_green", "U5")  # noqa: E704
    def test_S2_U5_GREEN_OK(self): self.row("GREEN_OK", "U5")  # noqa: E704
    def test_S2_U5_GREEN_OK_unrun(self): self.row("GREEN_OK_unrun", "U5")  # noqa: E704
    def test_S2_U5_L1_OK(self): self.row("L1_OK", "U5")  # noqa: E704
    def test_S2_U6_ACTIVE(self): self.row("ACTIVE", "U6")  # noqa: E704
    def test_S2_U6_RED_OK(self): self.row("RED_OK", "U6")  # noqa: E704
    def test_S2_U6_RED_OK_after_green(self): self.row("RED_OK_after_green", "U6")  # noqa: E704
    def test_S2_U6_GREEN_OK(self): self.row("GREEN_OK", "U6")  # noqa: E704
    def test_S2_U6_GREEN_OK_unrun(self): self.row("GREEN_OK_unrun", "U6")  # noqa: E704
    def test_S2_U6_L1_OK(self): self.row("L1_OK", "U6")  # noqa: E704
    def test_S2_U7_ACTIVE(self): self.row("ACTIVE", "U7")  # noqa: E704
    def test_S2_U7_RED_OK(self): self.row("RED_OK", "U7")  # noqa: E704
    def test_S2_U7_RED_OK_after_green(self): self.row("RED_OK_after_green", "U7")  # noqa: E704
    def test_S2_U7_GREEN_OK(self): self.row("GREEN_OK", "U7")  # noqa: E704
    def test_S2_U7_GREEN_OK_unrun(self): self.row("GREEN_OK_unrun", "U7")  # noqa: E704
    def test_S2_U7_L1_OK(self): self.row("L1_OK", "U7")  # noqa: E704
    def test_S2_U8_ACTIVE(self): self.row("ACTIVE", "U8")  # noqa: E704
    def test_S2_U8_RED_OK(self): self.row("RED_OK", "U8")  # noqa: E704
    def test_S2_U8_RED_OK_after_green(self): self.row("RED_OK_after_green", "U8")  # noqa: E704
    def test_S2_U8_GREEN_OK(self): self.row("GREEN_OK", "U8")  # noqa: E704
    def test_S2_U8_GREEN_OK_unrun(self): self.row("GREEN_OK_unrun", "U8")  # noqa: E704
    def test_S2_U8_L1_OK(self): self.row("L1_OK", "U8")  # noqa: E704
    def test_S2_U9_ACTIVE(self): self.row("ACTIVE", "U9")  # noqa: E704
    def test_S2_U9_RED_OK(self): self.row("RED_OK", "U9")  # noqa: E704
    def test_S2_U9_RED_OK_after_green(self): self.row("RED_OK_after_green", "U9")  # noqa: E704
    def test_S2_U9_GREEN_OK(self): self.row("GREEN_OK", "U9")  # noqa: E704
    def test_S2_U9_GREEN_OK_unrun(self): self.row("GREEN_OK_unrun", "U9")  # noqa: E704
    def test_S2_U9_L1_OK(self): self.row("L1_OK", "U9")  # noqa: E704


if __name__ == "__main__":
    unittest.main()
