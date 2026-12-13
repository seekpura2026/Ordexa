"""P1b-2 §A: answers to the P1b-1 questions, end to end."""
import unittest

from support import MEETING_PRD, ProjectCase


class AnswerTests(ProjectCase):

    def scope(self):
        return (self.root / "plan" / "SCOPE.md").read_text("utf-8")

    def scoped(self):
        self.start()
        self.add(self.fixture("meeting_scope.jsonl"))
        self.ordexa("plan", "--scope", expect=0)

    def test_A1_owner_priority_source_is_shown(self):
        self.scoped()
        self.ordexa("review", "scope", "--verdict", "rejected", "--channel", "chat", "--quote", "R9 改成 MUST", expect=0)
        self.add([{"id": "R-0009", "priority": "MUST", "priority_source": "owner", "deferred": None},
                  {"kind": "scenario", "requirement": "R-0009", "title": "自动释放", "layer": "unit"}])
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("| R-0009 | R9 | MUST（负责人定） |", self.scope())
        self.assertIn("“负责人定”表示负责人在评审中设定或修改", self.scope())

    def test_A2_reference_covers_the_blocks_it_quotes(self):
        self.start()
        rows = self.fixture("meeting_scope.jsonl")
        rows = [r for r in rows if "1a92765b" not in r]
        self.add(rows[:-4] + [{"kind": "reference", "text": "OPEN Q1/Q2", "target": "IT 的 SSO 答复",
                               "blocks": ["prd#1a92765b@47ea5930", "prd#1a92765b@e9a5f2b5"]}])
        code, out = self.ordexa("verify")
        self.assertNotIn("E05", out)
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("(引用块 prd:39, prd:40)", self.scope())
        self.assertIn("覆盖：共 21 个块：需求引用 15，外部引用引用 2，待定问题引用 0，排除 4，未覆盖 0。", self.scope())

    def test_A3_change_section_lists_exclusions_and_scenario_counts(self):
        self.scoped()
        self.ordexa("review", "scope", "--verdict", "rejected", "--channel", "chat", "--quote", "再看看", expect=0)
        self.add([{"id": "EX-0001", "reason": "背景"},
                  {"id": "R-0003", "deferred": None},
                  {"kind": "scenario", "requirement": "R-0003", "title": "按容量筛选", "layer": "unit"},
                  {"kind": "scenario", "requirement": "R-0001", "title": "停用会议室", "layer": "unit"}])
        self.ordexa("plan", "--scope", expect=0)
        changes = self.scope().split("自上次评审以来的变化")[1]
        self.assertIn("- 变化 EX-0001：reason：背景说明，非需求 → 背景", changes)
        self.assertIn("- 场景数变化: R-0001 1→2, R-0003 0→1", changes)
        self.assertIn("- 新增 SC-0012：按容量筛选", changes)

    def test_A4_withdrawn_target_message(self):
        self.scoped()
        code, out = self.add([{"id": "R-0001", "withdrawn": True}], expect=1)
        self.assertIn("SC-0001 scenario.requirement refers to withdrawn R-0001; withdraw SC-0001 too or move it", out)

    def test_A5_blocker_reasons_follow_lang(self):
        self.ordexa("init", "--lang", "en", expect=0)
        self.write("docs/PRD.md", MEETING_PRD.read_text("utf-8"))
        self.ordexa("intake", "add", "docs/PRD.md", "--kind", "prd", expect=0)
        self.commit({}, "source")
        rows = [r.replace('{"kind": "assumption"', '{"kind": "conflict", "on": ["R-0001"]').replace(
            '"covers": "@q1", ', '') for r in self.fixture("meeting_scope.jsonl")]
        self.add(rows)
        self.ordexa("plan", "--scope", expect=0)
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "ok", expect=0)
        self.add(self.fixture("meeting_tasks.jsonl"))
        self.ordexa("plan", expect=0)
        card = (self.root / "plan" / "tasks" / "T-0005.md").read_text("utf-8")
        self.assertIn("Blocked (from the ledger): Q-0001 is open and has no confirmed assumption", card)


if __name__ == "__main__":
    unittest.main()
