"""P1f: the planning side (PLAN v4.3 §5.5 S0/S2, S1 row H, S3 paths): replanning, withdrawal, decisions, WAITING,
derived risk, statement marks and display. The meeting-room PRD is test data."""
import unittest

from support import ProjectCase

OVERTURN = {"kind": "decision", "closes": "Q-0001", "overturns": ["A-0001"], "channel": "chat",
            "text": "Use OIDC from day one", "quote": "用 OIDC"}


class P1fPlanTests(ProjectCase):

    def card(self, ident):
        return (self.root / "plan" / "tasks" / (ident + ".md")).read_text("utf-8")

    def confirm_and_plan(self):
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "ledger")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认", expect=0)
        self.ordexa("plan", expect=0)

    def requirement_of(self, task_id):
        task = next(t for t in self.ledger("task") if t["id"] == task_id)
        return next(s["requirement"] for s in self.ledger("scenario") if s["id"] == task["scenarios"][0])

    # B. Task basis and replanning

    def test_S2_U3_basis_change_blocks_until_replan(self):
        self.meeting_planned()
        self.assertTrue(all(t.get("basis") for t in self.ledger("task")), "the tool writes the basis at creation")
        self.add([OVERTURN])
        out = self.ordexa("verify")[1]
        self.assertIn("T-0002 is BLOCKED: needs replan: its basis changed (A-0001, D-0001)", out)
        self.assertIn('{"id":"T-0002","replan":', out, "the reason gives the replan batch")
        self.add([{"id": "T-0002", "replan": "OIDC replaces the local accounts"},
                  {"id": "T-0005", "replan": "nothing to change"}])
        self.assertNotIn("needs replan", self.ordexa("verify")[1])
        self.confirm_and_plan()
        card = self.card("T-0002")
        self.assertIn("OIDC replaces the local accounts", card)
        self.assertIn("- A-0001: ", card)
        self.assertIn("overturned", card)

    def test_S2_U3_same_batch_and_blocked_edits_need_replan(self):
        self.meeting_planned()
        code, out = self.add([OVERTURN, {"id": "T-0002", "write_scope": ["src/auth/"]}], expect=1)
        self.assertIn("T-0002: its basis changed (A-0001, D-0001); add \"replan\"", out)
        self.add([OVERTURN])
        code, out = self.add([{"id": "T-0002", "write_scope": ["src/auth/"]}], expect=1)
        self.assertIn("add \"replan\"", out, "while blocked for replanning, edits need replan")
        self.add([{"id": "T-0002", "write_scope": ["src/auth/"], "replan": "auth moves to its own package"}])

    def test_S2_U4_S3_Q12_tasks_written_after_the_change_are_not_blocked(self):
        self.meeting_planned()
        self.add([OVERTURN, {"id": "T-0002", "replan": "OIDC"}, {"id": "T-0005", "replan": "unchanged"}])
        self.add([{"kind": "task", "outcome": "OIDC callback", "write_scope": ["src/oidc.py"],
                   "constrained_by": [self.requirement_of("T-0002")]}])
        self.assertNotIn("T-0006 is BLOCKED", self.ordexa("verify")[1])

    def test_S2_U4_own_changes_update_only_their_elements(self):
        self.meeting_planned()
        self.add([{"id": "T-0001", "write_scope": ["src/rooms/"]}])
        self.assertNotIn("needs replan", self.ordexa("verify")[1])

    def test_T28_replan_only_when_the_basis_changed(self):
        self.meeting_planned()
        code, out = self.add([{"id": "T-0002", "replan": "just in case"}], expect=1)
        self.assertIn("replan is accepted only when its basis changed; nothing changed", out)
        self.add([OVERTURN])
        self.add([{"id": "T-0002", "replan": "nothing to change"}, {"id": "T-0005", "replan": "same"}])
        self.assertNotIn("needs replan", self.ordexa("verify")[1], "a note alone passes; the card shows it (T28)")

    def test_replanned_for_is_gone(self):
        self.meeting_planned()
        code, out = self.add([{"id": "T-0002", "replanned_for": ["D-0001"]}], expect=1)
        self.assertIn("unknown field(s) for task: replanned_for", out)


if __name__ == "__main__":
    unittest.main()
