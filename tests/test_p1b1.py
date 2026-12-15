"""P1b-1 fixes: one or more end-to-end tests per fix (A1-A11) and per answered plan question (B5-B7)."""
import json
import unittest

from support import MEETING_PRD, ProjectCase


def read(path):
    return path.read_text(encoding="utf-8")


class FixTests(ProjectCase):

    def scope(self):
        return read(self.root / "plan" / "SCOPE.md")

    def card(self, ident):
        return read(self.root / "plan" / "tasks" / (ident + ".md"))

    def confirm(self, quote="OK"):
        self.ordexa("plan", "--scope", expect=0)
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", quote, expect=0)

    def test_A1_D02_inserting_a_section_keeps_block_ids(self):
        self.start()
        before = [b["id"] for b in self.blocks()]
        text = read(MEETING_PRD).replace("## 1. 背景", "## 1. 术语\n- 办公区：楼层分区。\n\n## 2. 背景", 1)
        text = text.replace("### 3.2 预订", "### 3.4 预订")
        self.write("docs/PRD.md", text)
        code, out = self.ordexa("intake", "add", "docs/PRD.md", "--kind", "prd", expect=0)
        self.assertIn("22 blocks (1 new, 0 changed)", out)
        after = {b["id"] for b in self.blocks()}
        self.assertEqual(set(before) - after, set())

    def test_A1_heading_ids_and_exclusion_by_heading_id(self):
        self.start()
        ids = [b["id"] for b in self.blocks()]
        self.assertTrue(all(len(i.split("#")[1].split("@")[0]) == 8 for i in ids), ids)
        code, out = self.ordexa("intake", "blocks", expect=0)
        head = self.heading("1. 背景")
        self.assertIn("[{}] 1. 背景 (line 3)".format(head), out)
        self.add([{"kind": "exclusion", "heading": head, "reason": "背景"}])
        self.assertNotIn("docs/PRD.md:4 ", self.ordexa("verify")[1])

    def test_A1_same_text_twice_gets_occurrence_suffix(self):
        self.start("# T\n\n## A\n- 同一句\n- 同一句\n")
        ids = [b["id"] for b in self.blocks()]
        self.assertRegex(ids[0], r"-1of2\.[0-9a-f]{8}$")  # n copies: -<i>of<n>.<section> (P2b-2c)
        self.assertEqual(ids[1], ids[0].replace("-1of2.", "-2of2."))

    def test_A2_batch_reports_every_error_sorted_by_line(self):
        self.start()
        rows = ['{"kind":"requirement","statement":"s"}', "{bad", '{"kind":"scenario","requirement":"R-0099",'
                '"title":"x","layer":"unit"}', '{"kind":"nope"}']
        code, out = self.add(rows, expect=1)
        lines = [x for x in out.splitlines() if x[:3] in ("I01", "I02", "E01")]
        self.assertEqual([x.split()[1] for x in lines], ["ordexa.batch.jsonl:{}".format(n) for n in (1, 2, 3, 4)])
        self.assertFalse((self.root / ".ordexa" / "ledger" / "project").exists())
        code, out = self.add(['{"kind":"requirement"}'] * 60, expect=1)
        self.assertIn("... and 10 more error(s)", out)

    def test_A3_update_infers_kind_from_id(self):
        self.start()
        self.add([{"kind": "requirement", "statement": "s", "priority": "COULD"}])
        self.add([{"id": "R-0001", "priority": "SHOULD"}])
        self.assertEqual(self.ledger("requirement")[0]["priority"], "SHOULD")
        code, out = self.add([{"id": "R-0001", "kind": "task", "outcome": "x"}], expect=1)
        self.assertIn("R-0001 is a requirement, not a task", out)

    def test_A4_batch_file_at_project_root_is_gitignored(self):
        self.write(".gitignore", "node_modules/")
        self.ordexa("init", expect=0)
        self.ordexa("init", expect=0)
        self.assertEqual(read(self.root / ".gitignore"), "node_modules/\nordexa.batch.jsonl\n.venv/\n.ordexa/local/\n")
        self.write("docs/PRD.md", read(MEETING_PRD))
        self.ordexa("intake", "add", "docs/PRD.md", "--kind", "prd", expect=0)
        out = self.ordexa("next")[1]
        self.assertIn("Write: ordexa.batch.jsonl", out)
        self.assertNotIn(".ordexa/batch", out)

    def test_A5_assumed_priority_is_marked_on_scope_page(self):
        self.start()
        self.add([{"kind": "requirement", "statement": "无优先级的条目", "priority": "SHOULD",
                   "priority_source": "assumed"},
                  {"kind": "requirement", "statement": "有优先级", "priority": "COULD"}])
        self.ordexa("plan", "--scope", expect=0)
        scope = self.scope()
        self.assertIn("| R-0001 | - | SHOULD（假定） |", scope)
        self.assertIn("| R-0002 | - | COULD |", scope)
        self.assertIn("风险一栏是 agent 的判断", scope)
        self.assertEqual(self.ledger("requirement")[1]["priority_source"], "prd")

    def test_A6_reference_items(self):
        self.start(read(MEETING_PRD).replace("待 IT 确认）", "待 IT 确认，详见第 10.1 节）"))
        self.assertIn("ordexa help references", self.ordexa("next")[1])
        self.add(self.fixture("meeting_scope.jsonl"))
        self.add([{"kind": "reference", "text": "详见第 10.1 节", "target": "第 10.1 节（SSO 方案）",
                   "on": ["R-0004"], "blocking": True}])
        self.confirm()
        scope = self.scope()
        self.assertIn("## 外部引用（不是需求）", scope)
        self.assertIn("RF-0001 [MISSING, 阻塞] 指向 第 10.1 节（SSO 方案）", scope)
        self.assertIn("覆盖：共 21 个块", scope)
        self.add(self.fixture("meeting_tasks.jsonl"))
        self.ordexa("plan", expect=0)
        card = self.card("T-0002")
        self.assertIn("- 阻塞（来自台账）: RF-0001 指向缺失的内容", card)
        self.assertIn("- RF-0001: 详见第 10.1 节", card)
        self.assertIn("- Q-0001: SSO", card)
        self.assertRegex(card, r"- A-0001(（RV-\d+ 已确认）)?: 先用账号密码")  # PF-07
        self.ordexa("help", "references", expect=0)

    def test_A7_cross_cutting_open_on_star_and_module(self):
        self.meeting_planned()
        self.add([{"kind": "open", "as": "q", "on": "*", "text": "整个项目用哪个数据库？"},
                  {"kind": "open", "on": ["project"], "blocking": False, "text": "模块级问题"},
                  {"kind": "assumption", "covers": ["@q", "Q-0001"], "text": "先用 SQLite"}])
        self.assertIn("T-0001 is BLOCKED: Q-0003", self.ordexa("verify")[1])
        self.confirm()
        scope = self.scope()
        self.assertIn("Q-0003 [阻塞, 未关闭] 涉及 全部需求", scope)
        self.assertIn("涉及 模块 project 的全部需求", scope)
        self.assertIn("A-0002 针对 Q-0003, Q-0001", scope)
        self.assertNotIn("is BLOCKED", self.ordexa("verify")[1])

    def test_A8_waiting_on_blocked_dependency(self):
        self.meeting_planned()
        self.add([{"kind": "open", "on": ["R-0001"], "text": "会议室名称规则？"}])
        out = self.ordexa("verify")[1]
        self.assertIn("Tasks: 1 blocked, 4 waiting on blocked.", out)
        self.assertIn("O06 ", out)
        self.assertIn("T-0003 is waiting: depends on T-0002 (WAITING)", out)
        self.confirm()
        self.ordexa("plan", expect=0)
        out = self.ordexa("next")[1]
        self.assertIn("1 blocked, 4 waiting on blocked", out)
        self.assertIn("T-0005 is next", out)
        self.assertIn("- 等待（依赖被阻塞）: 依赖 T-0001（阻塞）", self.card("T-0002"))

    def test_A9_scope_provenance_and_change_section(self):
        self.start()
        self.add(self.fixture("meeting_scope.jsonl"))
        self.ordexa("plan", "--scope", expect=0)
        scope = self.scope()
        self.assertIn("| R-0005 | R5 | MUST | high | prd:19 | 1 |", scope)
        self.assertIn("| R-0003 | R3 | SHOULD | normal（默认） | prd:15 | 暂缓 |", scope)
        self.assertIn("- R-0005: SC-0004 重叠预订被拒绝", scope)
        self.assertIn("还没有评审记录。", scope)
        self.ordexa("review", "scope", "--verdict", "rejected", "--channel", "chat", "--quote", "R9 要改成 MUST",
                    expect=0)
        self.add([{"id": "R-0009", "priority": "MUST", "deferred": None},
                  {"kind": "scenario", "requirement": "R-0009", "title": "自动释放", "layer": "unit"},
                  {"kind": "requirement", "statement": "新增需求", "priority": "COULD", "deferred": "以后再说"},
                  {"id": "Q-0002", "withdrawn": True}])
        self.ordexa("plan", "--scope", expect=0)
        scope = self.scope()
        self.assertIn("上次评审：RV-0001 结论 rejected（chat），原话：“R9 要改成 MUST”", scope)
        self.assertIn("- 新增 R-0016：新增需求", scope)
        self.assertIn("- 移除 Q-0002：自动释放（R9）", scope)
        self.assertIn("- 变化 R-0009：暂缓：签到与自动释放放到第二期 → -；优先级：SHOULD → MUST", scope)
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "可以", expect=0)
        self.assertIn("没有变化。", self.scope())
        self.ordexa("plan", "--check", expect=0)

    def test_A10_list_entries_and_verify_all(self):
        self.start("# T\n\n## A\n" + "".join("- 第 {} 条\n".format(n) for n in range(40)))
        self.add([{"kind": "requirement", "source_ids": ["X1"], "statement": "第一条", "priority": "MUST"}])
        code, out = self.ordexa("add", "--list", "requirement", expect=0)
        self.assertEqual(out.strip(), "R-0001 MUST X1 第一条")
        out = self.ordexa("verify")[1]
        self.assertIn("E05 ... and 10 more (ordexa verify --all)", out)
        out = self.ordexa("verify", "--all")[1]
        self.assertEqual(sum(1 for x in out.splitlines() if x.startswith("E05 docs/")), 40)

    def test_A11_owner_views_follow_config_lang(self):
        self.ordexa("init", "--lang", "en", expect=0)
        self.write("docs/PRD.md", read(MEETING_PRD))
        self.ordexa("intake", "add", "docs/PRD.md", "--kind", "prd", expect=0)
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("Coverage: 21 blocks", self.scope())
        config = json.loads(read(self.root / ".ordexa" / "config.json"))
        self.assertEqual(config["lang"], "en")

    def test_B5_document_channel_for_reviews(self):
        self.start()
        self.add(self.fixture("meeting_scope.jsonl"))
        self.ordexa("plan", "--scope", expect=0)
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "document", "--quote", "签字页", expect=0)
        self.assertEqual(self.ledger("review")[0]["channel"], "document")

    def test_B6_must_scenario_needs_layer(self):
        self.start()
        code, out = self.add([{"kind": "requirement", "as": "r", "statement": "s", "priority": "MUST"},
                              {"kind": "requirement", "as": "c", "statement": "t", "priority": "COULD"},
                              {"kind": "scenario", "requirement": "@r", "title": "x"},
                              {"kind": "scenario", "requirement": "@c", "title": "y"}], expect=1)
        self.assertIn("I02 ordexa.batch.jsonl:3 - a scenario of a MUST requirement needs \"layer\"", out)
        self.assertNotIn("batch.jsonl:4", out)

    def test_B7_withdrawn_entries_leave_views(self):
        self.meeting_planned()
        code, out = self.add([{"kind": "requirement", "statement": "s", "priority": "COULD", "withdrawn": True}],
                             expect=1)
        self.assertIn("only valid in an update", out)
        self.add([{"id": "R-0012", "withdrawn": True},
                  {"kind": "exclusion", "block": "prd#ea9aab98@637e2e44", "reason": "R12 撤回：本期不做"}])
        self.assertTrue(self.state().startswith("State: INTAKE"))
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("（已撤回） |", [x for x in self.scope().split("<!-- ordexa:meta")[0].splitlines()
                                       if x.startswith("| R-0012 ")][0], "HF-20: the row stays, marked")
        self.assertIn("- 移除 R-0012：导出某办公区", self.scope())
        self.assertNotIn("R-0012", self.ordexa("add", "--list", "requirement")[1])


if __name__ == "__main__":
    unittest.main()
