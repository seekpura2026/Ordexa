"""P1g regressions: the gate repair round (PLAN v4.11): G1, G2, S1, S3, N1, M5 and the help texts."""
import os
import shutil
import unittest

from state_support import ADD_SRC, ADD_TEST, StateCase

PRD = "# 计算器 PRD\n\n## 1. 需求\n- MUST C1：add(a, b) 返回 a 与 b 的和。\n"


class P1gTests(StateCase):

    def rescope(self):
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "scope change")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认", expect=0)
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")

    def test_G1_skill_commands_from_init_to_the_first_scope_page(self):
        self.root = self.root.parent / "g1"
        shutil.rmtree(str(self.root), ignore_errors=True)
        self.root.mkdir()
        self.git("init", "-q", ".")
        self.write("docs/PRD.md", PRD)
        self.ordexa("init", "--python", os.environ.get("ORDEXA_TEST_PYTHON", "python3"), expect=0)
        self.ordexa("intake", "add", "docs/PRD.md", "--kind", "prd", expect=0)
        block = self.blocks()[-1]["id"]
        self.add([{"kind": "requirement", "as": "r", "source_ids": ["C1"], "blocks": [block], "priority": "MUST",
                   "statement": "add(a, b) 返回 a 与 b 的和。"},
                  {"kind": "scenario", "requirement": "@r", "title": "两数相加", "layer": "unit"}])
        self.git("add", "docs/PRD.md", ".ordexa", ".gitignore")  # SKILL.md step 4, literally
        self.git("commit", "-q", "-m", "source and ledger")
        self.ordexa("plan", "--scope", expect=0)
        self.git("add", "plan")
        self.git("commit", "-q", "-m", "scope page")
        self.assertEqual(self.git("status", "--porcelain").strip(), "", "everything is committed")
        self.assertIn("ordexa review scope", self.ordexa("next")[1])

    def test_G2_a_conflict_cites_blocks(self):
        self.use("TODO")
        self.write("PRD.md", (self.root / "PRD.md").read_text("utf-8") + "- 附注：负数相加时返回绝对值之和。\n")
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)
        block = next(b["id"] for b in self.blocks() if "绝对值" in b["text"])
        self.add([{"kind": "conflict", "on": ["R-0001"], "blocks": [block], "text": "附注与 C1 冲突"}])
        out = self.ordexa("verify")[1]
        self.assertNotIn("E05", out, "the conflict's citation covers the block")

    def test_S1_the_card_shows_the_effective_repeat(self):
        self.use("TODO")
        self.ordexa("begin", "T-0001", expect=0)
        self.add([{"kind": "decision", "on": ["R-0001"], "channel": "chat", "text": "加法是高风险", "quote": "高风险"},
                  {"id": "R-0001", "risk": "high"}, {"id": "T-0001", "replan": "高风险：场景跑 3 次"}])
        self.rescope()
        self.assertIn("| unit | fake（默认） | 3（来自风险） |", (self.root / "plan/tasks/T-0001.md").read_text("utf-8"))
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.assertIn("3/3 passed", self.ordexa("run", "green", expect=0)[1], "the runs repeat 3 times as before")
        self.ordexa("submit", "T-0001", expect=0)
        self.assertIn("needs a review", self.ordexa("next")[1])
        package = (self.root / ".ordexa/local/review/T-0001.md").read_text("utf-8")
        self.assertNotIn("repeat:", package.split("## Scenario details changed after begin")[1].split("## ")[0])

    def test_S3_an_answered_rejection_is_no_O09(self):
        self.use("GREEN_OK")
        self.ordexa("submit", "T-0001", expect=0)
        self.approve(verdict="reject")
        self.commit({}, "rejected")
        self.approve(extra=("--answers", "RV-0002"))
        self.commit({}, "approved")
        self.ordexa("close", "T-0001", expect=0)
        self.assertNotIn("is DONE but was rejected", self.ordexa("verify")[1])
        self.ordexa("review", "task", "T-0001", "--verdict", "reject", "--channel", "chat", "--by", "fresh-session",
                    "--commit", "HEAD", "--quote", "又发现问题", expect=0)
        self.assertIn("T-0001 is DONE but was rejected", self.ordexa("verify")[1])

    def test_N1_internal_fixture_names_stay_out_of_the_message(self):
        module = "import pytest\nfrom calc.add import add\n\nTOL = 1e-9\n\n\ndef test_adds__SC_0001():\n" \
                 "    assert abs(add(2, 3) - 5) < TOL\n"
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": module}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.commit({"tests/test_add.py": module + "\n\ndef setup_module(module):\n    module.TOL = 10\n"}, "rework")
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertIn("(now runs setup_module@tests/test_add.py:setup_module)", out)
        self.assertNotIn("_xunit_", out)
        self.assertIn(self.follow(out), ("ok", "wait"))

    def test_M5_S2_M2_M3_page_and_help(self):
        self.use("TODO")
        self.add([{"kind": "external", "text": "短信网关", "for": ["R-0001"], "deferred": "下期接入"}])
        self.ordexa("plan", "--scope", expect=0)
        page = (self.root / "plan/SCOPE.md").read_text("utf-8")
        self.assertIn("[NOT_CONFIGURED, 暂缓]", page)
        self.assertIn("a high-risk requirement's scenarios run at least 3 times", self.ordexa("help", "plan")[1])
        self.assertIn('"R-0003 is high risk"', self.ordexa("help", "open")[1])
        self.assertIn("For a table\nwith no lead-in sentence", self.ordexa("help", "intake")[1])

    # P1g-2

    def test_R1_a_conflicts_changed_citation_is_in_the_change_list(self):
        self.use("TODO")
        self.write("PRD.md", (self.root / "PRD.md").read_text("utf-8") + "- 附注甲：负数另议。\n- 附注乙：小数另议。\n")
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)
        a, b = (next(x["id"] for x in self.blocks() if word in x["text"]) for word in ("附注甲", "附注乙"))
        self.add([{"kind": "conflict", "on": ["R-0001"], "blocks": [a], "text": "附注甲与 C1 冲突", "blocking": False},
                  {"kind": "open", "on": ["R-0001"], "blocks": [b], "text": "小数怎么算？", "blocking": False}])
        self.rescope()
        self.add([{"id": "C-0001", "blocks": [a, b]}, {"id": "Q-0001", "blocks": [a, b]}])
        self.ordexa("plan", "--scope", expect=0)
        page = (self.root / "plan/SCOPE.md").read_text("utf-8")
        self.assertIn("变化 C-0001：引用块", page)
        self.assertIn("变化 Q-0001：引用块", page)
        self.assertIn("State: SCOPE_PENDING", self.ordexa("next")[1])


if __name__ == "__main__":
    unittest.main()
