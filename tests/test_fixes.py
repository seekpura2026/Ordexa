"""P1d repair round: one end-to-end test (or more) per fix F01-F24 that needs no pytest interpreter."""
import json
import re
import shutil
import subprocess
import sys
import unittest

from support import REPO, ProjectCase

CONFIRM = "## 假设（确认本页即确认这些假设）"


def section(text, heading):
    """Lines of one ``## heading`` section."""
    part = text.split(heading, 1)[1].split("\n## ", 1)[0]
    return [line for line in part.splitlines() if line.startswith("- ")]


def body(text):
    return text.split("<!-- ordexa:meta", 1)[0]


class FixTests(ProjectCase):

    def scope(self):
        return (self.root / "plan" / "SCOPE.md").read_text("utf-8")

    def card(self, ident):
        return (self.root / "plan" / "tasks" / (ident + ".md")).read_text("utf-8")

    def meeting(self, extra=(), updates=()):
        self.start()
        self.add(self.fixture("meeting_scope.jsonl") + list(extra))
        if updates:
            self.add(list(updates))

    def confirm(self, quote="OK"):
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "ledger")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", quote, expect=0)

    def test_F01_confirm_heading_lists_assumptions_in_effect(self):
        self.meeting([{"kind": "assumption", "covers": "Q-0002", "text": "宽限时间固定为 15 分钟"},
                      {"kind": "decision", "overturns": ["A-0001"], "channel": "chat", "quote": "直接用 OIDC",
                       "text": "SSO 用公司 OIDC", "closes": "Q-0001"}])
        self.ordexa("plan", "--scope", expect=0)
        page = self.scope()
        listed = [line.split()[1] for line in section(page, CONFIRM)]
        self.assertEqual(listed, ["A-0002"])
        self.assertIn("- A-0001: 先用账号密码登录，放在认证接口后面；OIDC 作为后续需求；已被 D-0001 推翻：SSO 用公司 OIDC",
                      section(page, "## 已被推翻的假设（不再生效）"))
        self.commit({}, "ledger")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "OK", expect=0)
        self.assertEqual(self.ledger("review")[-1]["covers"], listed)

    def test_F02_decisions_on_page_and_cards(self):
        self.meeting([{"kind": "decision", "closes": "Q-0002", "channel": "document", "quote": "不需要可配置",
                       "text": "宽限时间不可配置", "on": ["R-0004"]}])
        self.confirm()
        page = self.scope()
        decisions = section(body(page), "## 负责人的决定（已记录、未验证）")
        self.assertEqual(decisions, ["- D-0001 [document]：宽限时间不可配置；原话“不需要可配置”；关闭 Q-0002；适用于 R-0004"])
        self.assertIn("Q-0002 [已由 D-0001 关闭：宽限时间不可配置]", page)
        self.add(self.fixture("meeting_tasks.jsonl"))
        self.ordexa("plan", expect=0)
        self.assertIn("- D-0001 [document]：宽限时间不可配置", self.card("T-0002"))
        self.assertNotIn("D-0001", self.card("T-0001"))

    def test_F03_withdrawn_overturned_assumption_keeps_history(self):
        self.meeting([{"kind": "decision", "overturns": ["A-0001"], "closes": "Q-0001", "channel": "chat",
                       "quote": "用 OIDC", "text": "SSO 用 OIDC"}])
        code, out = self.add([{"id": "A-0001", "withdrawn": True}])
        self.assertEqual(code, 0, out)
        self.ordexa("verify", expect=0)
        self.ordexa("plan", "--scope", expect=0)
        lines = [line for line in body(self.scope()).splitlines() if "A-0001" in line]
        self.assertEqual(lines, ["- D-0001 [chat]：SSO 用 OIDC；原话“用 OIDC”；关闭 Q-0001；推翻 A-0001（已撤回）"])
        code, out = self.add([{"id": "D-0001", "withdrawn": True}], expect=1)
        self.assertIn("decisions are records and cannot be withdrawn", out)
        code, out = self.add([{"id": "SC-0001", "withdrawn": True}], expect=0)
        code, out = self.add([{"id": "R-0001", "withdrawn": True}], expect=0)
        out = self.ordexa("help", "E01")[1]
        self.assertIn("history", out)
        self.assertIn("never withdraw or re-point a decision", out)

    def test_F04_should_could_in_scope_or_deferred(self):
        self.meeting()
        self.add([{"id": "R-0003", "deferred": None}])
        out = self.ordexa("verify", expect=1)[1]
        self.assertIn("E06 .ordexa/ledger/project/requirement.jsonl:3 - SHOULD requirement R-0003 has no scenario "
                      "and is not deferred", out)
        self.add([{"id": "R-0003", "deferred": "第一期不做"},
                  {"kind": "scenario", "requirement": "R-0003", "title": "按容量筛选", "layer": "unit"}])
        self.assertIn("R-0003 is deferred but has 1 scenario(s)", self.ordexa("verify", expect=1)[1])
        self.add([{"id": "SC-0012", "withdrawn": True}, {"id": "X-0001", "deferred": "邮件第二期再接"}])
        code, out = self.add([{"id": "R-0004", "deferred": "x"}], expect=1)
        self.assertIn("R-0004 is MUST and cannot be deferred", out)
        self.ordexa("verify", expect=0)
        self.ordexa("plan", "--scope", expect=0)
        page = self.scope()
        self.assertIn("以及“暂缓”一节列出的暂缓项", page)
        self.assertIn("| R-0003 | R3 | SHOULD | normal | prd:15 | 暂缓 |", page)
        deferred = section(page, "## 暂缓（本次不做；确认本页即同意暂缓）")
        self.assertEqual([line.split()[1] for line in deferred], ["R-0003", "R-0009", "R-0012", "R-0015", "X-0001"])
        self.assertIn("- X-0001 (外部依赖)：公司 SMTP 服务；理由：邮件第二期再接", deferred)
        self.assertNotIn("没有场景的 SHOULD", page)
        self.assertNotIn("O02", (REPO / "rules.json").read_text("utf-8"))

    def test_F05_owner_answer_model(self):
        self.meeting()
        code, out = self.add([{"kind": "decision", "closes": "Q-0002", "channel": "chat", "text": "x"}], expect=1)
        self.assertIn("decision needs the field \"quote\"", out)
        self.add([{"id": "A-0001", "text": "先用账号密码登录；OIDC 第二期接入"},
                  {"kind": "decision", "amends": ["A-0001"], "channel": "chat", "quote": "第二期再接 OIDC",
                   "text": "OIDC 放到第二期", "on": ["R-0013"]},
                  {"kind": "decision", "closes": "Q-0002", "channel": "chat", "quote": "只回答一半：不可配置",
                   "text": "宽限时间不可配置"},
                  {"kind": "open", "on": ["R-0009"], "blocking": False, "text": "宽限时间是多少分钟？"}])
        self.ordexa("plan", "--scope", expect=0)
        page = self.scope()
        self.assertIn("- A-0001 针对 Q-0001（按 D-0001 修改）: 先用账号密码登录；OIDC 第二期接入", page)
        self.assertIn("修改 A-0001；适用于 R-0013", page)
        self.assertIn("Q-0003 [不阻塞, 未关闭]", page)
        help_open = self.ordexa("help", "open")[1]
        for phrase in ("a full answer", "a partial answer", "amends", "overturns", "an extra detail",
                       "priority_source", "deferred", "an interim answer"):
            self.assertIn(phrase, help_open)

    def test_F06_change_list_shows_what_changed(self):
        self.meeting()
        self.confirm()
        self.add([{"id": "SC-0004", "title": "重叠预订被拒绝（含并发）"},
                  {"id": "R-0006", "statement": "同一员工同一时刻最多持有 2 个预订。"},
                  {"kind": "decision", "on": ["R-0005"], "channel": "chat", "quote": "并发也要测", "text": "并发场景"}])
        self.ordexa("plan", "--scope", expect=0)
        changes = self.scope().split("自上次评审以来的变化")[1]
        self.assertIn("- 变化 SC-0004：title：重叠预订被拒绝，边界相接可以预订 → 重叠预订被拒绝（含并发）", changes)
        self.assertIn("- 变化 R-0006：statement：同一员工同一时刻最多持有 1 个预订（不能同时占两个会议室）。 → "
                      "同一员工同一时刻最多持有 2 个预订。", changes)
        self.assertIn("- 新增 D-0001：并发场景", changes)
        snapshot = self.ledger("review")[-1]["snapshot"]
        self.assertEqual(snapshot["SC-0004"], {"requirement": "R-0005", "title": "重叠预订被拒绝，边界相接可以预订"})

    def test_F07_conflicts_close_by_decision_and_block(self):
        self.meeting([{"kind": "conflict", "on": ["R-0010"], "text": "R10 与 N1 对管理员可见性的说法不一致"}])
        self.confirm()
        self.add(self.fixture("meeting_tasks.jsonl"))
        self.ordexa("plan", expect=0)
        self.assertIn("C-0001 [冲突, 阻塞, 未关闭]", self.scope())
        self.assertIn("T-0004 is BLOCKED: C-0001 is open", self.ordexa("verify")[1])
        code, out = self.add([{"id": "C-0001", "status": "closed"}], expect=1)
        self.assertIn("E15 ordexa.batch.jsonl:1 - C-0001 is marked closed without a decision", out)
        self.add([{"kind": "decision", "closes": "C-0001", "channel": "chat", "quote": "以 R10 为准",
                   "text": "以 R10 为准"}])
        out = self.ordexa("verify")[1]
        self.assertNotIn("T-0004 is BLOCKED: C-0001", out)
        self.assertIn("T-0004 is BLOCKED: needs replan: its basis changed (D-0001)", out, "S2-U2 then S2-U3")
        self.add([{"id": "T-0004", "replan": "R10 holds: admins see names; nothing to change"}])
        self.assertNotIn("T-0004 is BLOCKED", self.ordexa("verify")[1])
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("C-0001 [冲突, 已由 D-0001 关闭：以 R10 为准]", self.scope())

    def test_F08_open_cites_blocks(self):
        self.start()
        rows = [r for r in self.fixture("meeting_scope.jsonl") if "1a92765b" not in r]
        rows = [r.replace('"text": "SSO', '"blocks": ["prd#1a92765b@47ea5930"], "text": "SSO') for r in rows]
        rows = [r.replace('"text": "自动释放', '"blocks": ["prd#1a92765b@e9a5f2b5"], "text": "自动释放') for r in rows]
        self.add(rows)
        self.assertNotIn("E05", self.ordexa("verify")[1])
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("待定问题引用 2，排除 4，未覆盖 0", self.scope())
        self.assertIn("(引用块 prd:39)", self.scope())
        self.assertIn("one OPEN per question", self.ordexa("help", "open")[1])

    def test_F09_assumption_covers_reference_and_conflict(self):
        self.meeting([{"kind": "reference", "text": "规则见附件", "target": "附件 A", "on": ["R-0004"],
                       "blocking": True},
                      {"kind": "conflict", "on": ["R-0010"], "text": "两处说法不一致"},
                      {"kind": "assumption", "covers": ["RF-0001", "C-0001"], "text": "先按正文实现"}])
        self.confirm()
        self.add(self.fixture("meeting_tasks.jsonl"))
        out = self.ordexa("verify")[1]
        self.assertNotIn("is BLOCKED", out)
        self.assertIn("Never flip", self.ordexa("help", "references")[1])

    def test_F10_coverage_split_and_texts(self):
        self.start()
        self.assertIn("not cited (requirement, reference, OPEN) or excluded", self.ordexa("verify")[1])
        self.add(self.fixture("meeting_scope.jsonl"))
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("覆盖：共 21 个块：需求引用 15，外部引用 0，待定问题引用 0，排除 6，未覆盖 0。", self.scope())
        for name in ("E05", "references", "verify"):
            out = self.ordexa("help", name)[1]
            self.assertIn("reference", out, name)
            self.assertIn("OPEN", out, name)
        self.assertIn('`blocks`', self.ordexa("help", "references")[1])
        self.assertNotIn("not counted in coverage", self.ordexa("help", "references")[1])

    def test_F11_rewritten_statement_marked(self):
        self.meeting(updates=[{"id": "R-0001", "statement": "Admins manage rooms."},
                      {"id": "R-0002", "statement": "停用的会议室不能被新预订; 已有的未来预订保留,并在列表上标\"会议室已停用\"."}])
        self.ordexa("plan", "--scope", expect=0)
        page = self.scope()
        self.assertIn("| Admins manage rooms.（改写） |", page)
        self.assertNotIn("会议室已停用\".（改写）", page)
        rewrites = [x for x in section(page, "## 附录：陈述与原文对照（节选、另引、改写）") if "（改写）" in x]
        self.assertEqual(len(rewrites), 1)
        self.assertIn("原文“MUST R1：管理员可以新建、编辑、停用会议室", rewrites[0])
        self.assertIn("O08 .ordexa/ledger/project/requirement.jsonl:1 - R-0001 statement: rewritten",
                      self.ordexa("verify")[1])

    def test_F12_review_scope_needs_committed_source(self):
        self.ordexa("init", expect=0)
        self.write("docs/PRD.md", (REPO / "examples" / "meeting-room" / "PRD.md").read_text("utf-8"))
        out = self.ordexa("intake", "add", "docs/PRD.md", "--kind", "prd", expect=0)[1]
        self.assertIn("Commit docs/PRD.md with the next ledger commit", out)
        self.add(self.fixture("meeting_scope.jsonl"))
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("Commit the registered sources first (E12)", self.ordexa("next")[1])
        args = ("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "OK")
        self.assertIn("E12 docs/PRD.md - registered source is not committed", self.ordexa(*args, expect=1)[1])
        self.commit({"notes.txt": "x"}, "everything")
        self.ordexa(*args, expect=0)
        self.assertIn("commit", self.ordexa("help", "intake")[1])

    def test_F14_cards_show_no_progress(self):
        self.meeting_planned()
        card = self.card("T-0001")
        self.assertIn("进度与状态见 `ordexa next`（卡片不显示进度）", card)
        self.assertNotIn("状态", card.replace("进度与状态见", ""))
        self.assertNotIn("待办", card)

    def test_F16_doctor_options_and_next_warning(self):
        python = shutil.which("python3") or sys.executable
        if subprocess.run([python, "-c", "import pytest"], capture_output=True).returncode == 0:
            self.skipTest("python3 on PATH has pytest; this test needs an interpreter without it")
        self.meeting_planned()
        out = self.ordexa("next")[1]
        self.assertTrue(out.startswith("WARNING D01: no passing runner canary"), out)
        details = [{"id": "SC-0001", "given": "g", "when": "w", "then": "t"},
                   {"id": "SC-0002", "given": "g", "when": "w", "then": "t"}]
        self.add(details)
        self.ordexa("plan", expect=0)
        self.commit({}, "details")
        self.assertIn("D01", self.ordexa("begin", "T-0001", expect=1)[1])
        out = self.ordexa("doctor", expect=1)[1]
        self.assertNotIn("exactly", out)
        self.assertIn("If installing packages is allowed", out)
        self.assertIn("Otherwise ask the owner", out)
        for text in (self.ordexa("help", "D01")[1], (REPO / "SKILL.md").read_text("utf-8")):
            text = " ".join(text.split())
            self.assertNotIn("exactly those", text)
            self.assertIn("ask the owner", text)

    def test_F16_doctor_prefers_an_existing_interpreter(self):
        import os
        python = os.environ.get("ORDEXA_TEST_PYTHON")
        if not python:
            self.skipTest("set ORDEXA_TEST_PYTHON to a Python with pytest")
        self.ordexa("init", "--python", str(self.root / "nopy"), expect=0)
        path = os.pathsep.join([os.path.dirname(python), os.environ.get("PATH", "")])
        out = self.ordexa("doctor", expect=1, env={"PATH": path})[1]
        self.assertIn("1. An interpreter with pytest already exists: ordexa init --python", out)
        self.assertNotIn("pip install", out)

    def test_F17_defaults_shown_on_cards(self):
        self.meeting(updates=[{"id": "SC-0001", "env": "sandbox"}])
        self.confirm()
        self.add(self.fixture("meeting_tasks.jsonl"))
        self.ordexa("plan", expect=0)
        self.assertIn("| SC-0004 | SC_0004 | R-0005 | 重叠预订被拒绝，边界相接可以预订 | 是 | integration | fake（默认） | "
                      "3（默认） |", self.card("T-0002"))
        self.assertIn("| unit | sandbox | 1（默认） |", self.card("T-0001"))
        for topic in ("build", "ledger"):
            out = self.ordexa("help", topic)[1]
            self.assertIn("default", out.lower())
            self.assertIn("3", out)

    def test_F18_to_F21_docs(self):
        ledger = self.ordexa("help", "ledger")[1]
        self.assertIn("Never invent labels", ledger)
        self.assertIn("section number", ledger)
        self.assertIn("same batch file", ledger)
        build = self.ordexa("help", "build")[1]
        self.assertIn("`self` or `fresh-session`", build)
        self.assertIn("self-reported", build)
        self.assertIn("judge whether the test is strong", " ".join(self.ordexa("help", "tokens")[1].split()))

    def test_F22_examples_use_a_neutral_domain(self):
        shipped = list((REPO / "help").glob("*.md")) + [REPO / "SKILL.md", REPO / "README.md"]
        banned = re.compile(r"会议室|预订|订单|交易|booking|meeting|\brooms?\b|ORD-|trading", re.I)
        for path in shipped:
            found = banned.findall(path.read_text("utf-8"))
            self.assertEqual(found, [], path.name)
        self.assertIn("借阅", (REPO / "help" / "ledger.md").read_text("utf-8"))

    def test_F23_skill_covers_the_new_rules(self):
        skill = " ".join((REPO / "SKILL.md").read_text("utf-8").split())
        for phrase in ("deferred", "decision", "quote", "commit the source", "ask the owner", "--tmp",
                       "Three iron rules"):
            self.assertIn(phrase, skill)

    def test_F24_rules_catalogue(self):
        rules = {r["id"]: r for r in json.loads((REPO / "rules.json").read_text("utf-8"))["rules"]}
        self.assertEqual(sum(1 for r in rules.values() if r["level"] == "block"), 17)
        self.assertNotIn("O02", rules)
        self.assertIn("O08", rules)
        self.assertIn("deferred", rules["E06"]["check"])
        self.assertIn("OPEN", rules["E05"]["check"])
        self.assertIn("conflict", rules["E15"]["check"])
        self.assertIn("assert", rules["E09"]["check"])
        self.assertIn("review scope", rules["E12"]["check"])
        self.assertIn("history", rules["E01"]["check"])
        source = json.loads((REPO / "docs" / "rules.p1.json").read_text("utf-8"))
        zh = {r["id"]: r for r in source["rules"]}
        self.assertIn("暂缓", zh["E06"]["check"])
        self.assertIn("冲突", zh["E15"]["check"])


if __name__ == "__main__":
    unittest.main()
