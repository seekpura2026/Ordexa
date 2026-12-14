"""P1f: the planning side (PLAN v4.3 §5.5 S0/S2, S1 row H, S3 paths): replanning, withdrawal, decisions, WAITING,
derived risk, statement marks and display. The meeting-room PRD is test data."""
import os
import unittest

from build_support import DIV_TEST
from state_support import StateCase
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

    # A. Derived task risk

    def test_D11_task_risk_is_derived(self):
        self.meeting_planned()
        high = next(r["id"] for r in self.ledger("requirement") if r.get("risk") == "high")
        task = next(t["id"] for t in self.ledger("task") if self.requirement_of(t["id"]) == high
                    or any(s["requirement"] == high for s in self.ledger("scenario") if s["id"] in t["scenarios"]))
        code, out = self.add([{"id": task, "risk": "low"}], expect=1)
        self.assertIn("{}: risk low is below the high its requirements give".format(task), out)
        self.assertIn("风险: high（来自 {}）".format(high), self.card(task))
        self.assertIn("高风险：该需求的任务要全新会话评审，场景默认跑 3 次", (self.root / "plan" / "SCOPE.md").read_text(
            "utf-8"))

    # F. Statement marks (D-02)

    def test_D02_statement_marks(self):
        self.start()
        self.add(self.fixture("meeting_scope.jsonl"))
        line = {b["line"]: b["id"] for b in self.blocks()}
        r4 = "员工可以预订某会议室的一个时间段；时间段以 15 分钟为粒度，最短 15 分钟，最长 4 小时，只能预订未来 30 天内、" \
             "工作日 08:00–20:00。"
        self.add([{"kind": "requirement", "as": "a", "priority": "MUST", "blocks": [line[39]],
                   "statement": "SSO 用公司现有的 OIDC"},
                  {"kind": "requirement", "as": "b", "priority": "MUST", "blocks": [line[8]], "statement": "查看全部预订"},
                  {"kind": "requirement", "as": "c", "priority": "MUST", "blocks": [line[18], line[7]],
                   "statement": r4},
                  {"kind": "scenario", "requirement": "@a", "title": "a", "layer": "unit"},
                  {"kind": "scenario", "requirement": "@b", "title": "b", "layer": "unit"},
                  {"kind": "scenario", "requirement": "@c", "title": "c", "layer": "unit"}])
        out = self.ordexa("verify")[1]
        self.assertIn("statement: excerpt (SSO 用公司现有的 OIDC，还是先用账号密码？)", out)
        self.assertIn("statement: excerpt (行政管理员（ADMIN）：管理会议室（增删改、停用），查看全部预订，可代取消任何预订。)", out)
        self.assertIn("statement: extra (1 docs/PRD.md:7 “", out)  # PF-06: with the block's text
        self.assertNotIn("R-0004 statement", out, "a verbatim statement after its label is not marked")
        self.ordexa("plan", "--scope", expect=0)
        page = (self.root / "plan" / "SCOPE.md").read_text("utf-8")
        self.assertIn("SSO 用公司现有的 OIDC（节选）", page)
        self.assertIn("另引 1 块，未写进陈述：docs/PRD.md:7 “", page)

    # G. Hints, display and doc gaps

    def test_G_display(self):
        self.meeting_planned()
        self.add([OVERTURN, {"id": "T-0002", "replan": "OIDC"}, {"id": "T-0005", "replan": "same"}])
        self.ordexa("plan", "--scope", expect=0)
        page = (self.root / "plan" / "SCOPE.md").read_text("utf-8")
        changes = page.split("ordexa:meta", 1)[1]
        self.assertIn("关闭于：- → D-0001", changes, "the change list shows the closure")
        self.assertIn("推翻于：- → D-0001", changes)
        self.assertIn("Q-0001 [已由 D-0001 关闭", page, "a closed OPEN is not tagged 阻塞")
        self.assertNotIn("外部引用引用", page)
        self.assertNotIn("。；", page)
        self.confirm_and_plan()
        self.assertIn("- A-0001 (已被 D-0001 推翻)", self.card("T-0002"))
        self.assertIn("- Q-0001 (已由 D-0001 关闭)", self.card("T-0002"))

    def test_G_waiting_lists_every_dependency_and_owner_deferral(self):
        self.meeting_planned()
        self.add([{"kind": "open", "on": ["R-0001"], "text": "which rooms?"},
                  {"kind": "open", "on": ["R-0004"], "text": "which slots?"},
                  {"kind": "task", "outcome": "both", "write_scope": ["src/both.py"],
                   "depends_on": ["T-0001", "T-0002"], "constrained_by": ["R-0013"]}])
        out = self.ordexa("verify")[1]
        self.assertIn("is waiting: depends on T-0001 (", out)
        self.assertIn("; depends on T-0002 (", out)
        deferrable = next(r["id"] for r in self.ledger("requirement") if r["priority"] == "SHOULD")
        self.add([{"id": deferrable, "deferred": "later", "priority_source": "owner"}] + [
            {"id": s["id"], "withdrawn": True} for s in self.ledger("scenario") if s["requirement"] == deferrable] + [
            {"id": t["id"], "replan": "deferred"} for t in self.ledger("task") if set(t["scenarios"]) & {
                s["id"] for s in self.ledger("scenario") if s["requirement"] == deferrable}])

    def test_G_config_tmp_wins_over_tmpdir(self):  # reversed in PLAN v4.8 (PF-02)
        self.start()
        self.ordexa("init", "--tmp", str(self.root.parent / "elsewhere"), expect=0)
        out = self.ordexa("doctor", env={"TMPDIR": str(self.root / "t")})[1]
        self.assertIn("tmp     {} (config tmp".format(os.path.realpath(str(self.root.parent / "elsewhere"))), out)

    # H. Cards and write commands

    def test_H_cards_and_next_after_writes(self):
        self.meeting_planned()
        card = self.card("T-0001")
        self.assertRegex(card, r"- R-0001 \(R1, MUST\): .* \(prd:13\)")
        self.assertIn("## 后续任务（不要在本任务里做）", card)
        self.assertIn("- T-0002: ", card)
        out = self.add([{"kind": "open", "on": ["R-0010"], "text": "names?"}])[1]
        self.assertIn("State: ", out, "a write command prints the step next would print")
        self.assertNotIn("Run `ordexa next`", out)

    def test_replanned_for_is_gone(self):
        self.meeting_planned()
        code, out = self.add([{"id": "T-0002", "replanned_for": ["D-0001"]}], expect=1)
        self.assertIn("unknown field(s) for task: replanned_for", out)


    # C. Decisions

    def test_D07_decision_rules(self):
        self.meeting_planned()
        bad = {"kind": "decision", "class": "process", "closes": "Q-0001", "channel": "chat", "text": "t", "quote": "q"}
        self.assertIn("a process decision cannot carry closes", self.add([bad], expect=1)[1])
        self.add([{"kind": "decision", "class": "process", "channel": "chat", "text": "use SQLite",
                   "quote": "用 SQLite"}])
        self.assertIn("decisions are append-only", self.add([{"id": "D-0001", "text": "x"}], expect=1)[1])
        code, out = self.add([{"kind": "decision", "corrects": "D-0001", "channel": "chat", "text": "t", "quote": "q"}],
                             expect=1)
        self.assertIn("corrects must name a decision of the same class", out)
        self.ordexa("plan", expect=0)
        self.assertNotIn("use SQLite", (self.root / "plan" / "SCOPE.md").read_text("utf-8"))
        self.assertNotIn("Confirm the scope", self.ordexa("next")[1])

    def test_D07_corrects_voids_the_old_decision(self):
        self.meeting_planned()
        self.add([{"kind": "decision", "closes": "Q-0002", "channel": "chat", "text": "15 minutes", "quote": "15 分钟"}])
        self.add([{"kind": "decision", "corrects": "D-0001", "channel": "chat", "text": "not decided yet",
                   "quote": "还没定"}])
        self.ordexa("plan", "--scope", expect=0)
        page = (self.root / "plan" / "SCOPE.md").read_text("utf-8")
        self.assertIn("已被 D-0002 更正", page)
        self.assertIn("Q-0002 [不阻塞, 未关闭]", page, "the corrected decision no longer closes Q-0002")


class P1fBuildTests(StateCase):
    """Withdrawal, retired tokens and HOLD on the calc fixture (T-0001 add, T-0002 div)."""

    def rescope(self):
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "scope change")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认", expect=0)
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")

    def test_S1_H_withdrawn_task_refuses_everything(self):
        self.use("ACTIVE")
        code, out = self.add([{"id": "T-0001", "withdrawn": True}], expect=1)
        self.assertIn("withdrawing a task needs \"withdrawn_reason\"", out)
        self.add([{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "split differently"},
                  {"kind": "task", "outcome": "add, again", "scenarios": ["SC-0001"], "write_scope": ["src/calc/"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "withdraw")
        for args in (("begin", "T-0001"), ("submit", "T-0001"), ("close", "T-0001")):
            self.assertIn("T-0001 is WITHDRAWN (split differently)", self.ordexa(*args, expect=1)[1], args)
        for phase in ("red", "green", "refactor"):
            self.ordexa("run", phase, expect=1)
        self.ordexa("review", "task", "T-0001", "--verdict", "approve", "--channel", "chat", "--by",
                    "fresh-session", "--commit", "HEAD", "--quote", "ok", expect=1)
        code, out = self.add([{"id": "T-0001", "withdrawn": False}], expect=1)
        self.assertIn("a withdrawn task cannot be restored", out)

    def test_withdrawn_tasks_rejections_move_to_the_successor(self):
        self.use("GREEN_OK")
        self.approve(verdict="reject")
        self.add([{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "redo"},
                  {"kind": "task", "outcome": "add, again", "scenarios": ["SC-0001"], "write_scope": ["src/calc/"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "withdraw and take over")
        self.ordexa("begin", "T-0003", expect=0)
        self.assertIn("T-0003 review trigger: rejection: RV-0002 by fresh-session (on withdrawn T-0001)",
                      self.ordexa("verify")[1])

    def test_S2_U3_E_done_task_with_a_changed_basis_does_not_hold_up_others(self):
        self.use("DONE")
        out = self.add([{"kind": "decision", "on": ["R-0001"], "channel": "chat", "text": "add also takes floats",
                         "quote": "浮点也要"}], expect=1)[1]
        self.walk(out)  # P2b-1: a DONE task's basis changes through a one-line amendment
        self.rescope()
        self.assertIn("T-0001 is STALE since AM-0001", self.ordexa("verify")[1])
        self.ordexa("begin", "T-0002", expect=0)

    def test_S2_U6_in_progress_dependency_and_write_scope(self):
        self.use("GREEN_OK")
        self.add([{"kind": "task", "outcome": "later", "write_scope": ["src/later.py"],
                   "constrained_by": ["R-0001"]}])
        code, out = self.add([{"id": "T-0001", "depends_on": ["T-0003"]}], expect=1)
        self.assertIn("T-0001 is in progress: a new dependency T-0003 must be DONE", out)
        code, out = self.add([{"id": "T-0001", "write_scope": ["src/calc/other.py"]}], expect=1)
        self.assertIn("T-0001 already changed src/calc/add.py, outside the new write scope", out)

    def test_S2_U5_requirement_withdrawn_after_done(self):
        self.use("DONE")
        code, out = self.add([{"id": "R-0001", "withdrawn": True}], expect=1)
        self.assertIn("R-0001 leaves scope: in the same batch, withdraw its scenarios SC-0001", out)
        self.assertNotIn("add a replan line for T-0001", out, "F16: DONE holders need no replan")
        self.add([{"id": "R-0001", "withdrawn": True}, {"id": "SC-0001", "withdrawn": True},
                  {"kind": "exclusion", "block": self.ledger("requirement")[0]["blocks"][0], "reason": "withdrawn"}])
        code, out = self.add([{"id": "SC-0001", "withdrawn": False}], expect=1)
        self.assertIn("a withdrawn scenario cannot be restored", out)
        self.assertNotIn("E01", self.ordexa("verify")[1])
        self.rescope()
        self.ordexa("begin", "T-0002", expect=0)
        self.commit({"tests/test_div.py": DIV_TEST, "src/calc/add.py": "def add(a, b):\n    return 0\n"}, "red")
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertNotIn("O07", out, "a retired token is not unknown")

    def test_S2_U5_task_without_live_scenario_is_withdrawn(self):
        self.use("TODO")
        self.add([{"id": "R-0001", "withdrawn": True}, {"id": "SC-0001", "withdrawn": True},
                  {"id": "T-0001", "replan": "nothing left to build"},
                  {"kind": "exclusion", "block": self.ledger("requirement")[0]["blocks"][0], "reason": "withdrawn"}])
        self.rescope()
        self.assertIn("has no live scenario (all retired)", self.ordexa("begin", "T-0001", expect=1)[1])
        text = self.ordexa("next")[1]
        self.assertIn("T-0001 has no live scenario (all retired); withdraw it", text)
        self.assertIn('"withdrawn":true,"withdrawn_reason":', text)


    def test_S2_U8_S3_Q19_hold_and_release(self):
        self.use("TODO")
        self.add([{"kind": "decision", "class": "process", "task": "T-0001", "hold": True, "channel": "chat",
                   "text": "wait for the new API", "quote": "先停一下"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "hold")
        self.assertIn("on HOLD by the owner's decision D-0001: “先停一下”", self.ordexa("begin", "T-0001", expect=1)[1])
        self.assertIn("State: HOLD", self.ordexa("next")[1])
        self.assertIn("先停一下", self.ordexa("next")[1])
        code, out = self.add([{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "x"}], expect=1)
        self.assertIn("T-0001 is on HOLD by D-0001 (“先停一下”): it cannot be withdrawn", out)
        self.add([{"kind": "decision", "class": "process", "task": "T-0001", "hold": False, "corrects": "D-0001",
                   "channel": "chat", "text": "go on", "quote": "继续"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "release")
        self.ordexa("begin", "T-0001", expect=0)

    def test_D07_owner_review_counts(self):
        self.use("L1_OK")
        self.approve(verdict="reject")
        rejection = self.ledger("review")[-1]["id"]
        self.approve(by="owner", extra=["--answers", rejection])
        self.commit({}, "reviews")
        self.assertIn("DONE@L1", self.ordexa("close", "T-0001", expect=0)[1])

if __name__ == "__main__":
    unittest.main()
