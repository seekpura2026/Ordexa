"""P1f-2 regressions: the adversary's F-ids, the honest tester's HF-ids and the organizer's M-ids (PLAN v4.4).
Each test is the finding's script on the calc fixture (T-0001 add, T-0002 div high-risk after T-0001), with the
script's control case where it had one."""
import json
import sys
import unittest
from pathlib import Path

from build_support import DIV_SRC, DIV_TEST
from state_support import ADD_SRC, ADD_TEST, StateCase

MUL_TEST = "from calc.mul import mul\n\n\ndef test_mul__SC_0003():\n    assert mul(2, 3) == 6\n"
MUL_SRC = "def mul(a, b):\n    return a * b\n"


class FindingTests(StateCase):

    def rescope(self):
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "scope change")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认", expect=0)
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")

    def third(self, state="TODO"):
        """Add C3 (mul, SHOULD) with SC-0003 and an independent task T-0003."""
        self.use(state)
        self.write("PRD.md", (self.root / "PRD.md").read_text("utf-8") + "- SHOULD C3：mul(a, b) 返回 a 与 b 的积。\n")
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)
        block = next(b["id"] for b in self.blocks() if "mul" in b["text"])
        self.add([{"kind": "requirement", "as": "c3", "source_ids": ["C3"], "blocks": [block], "priority": "SHOULD",
                   "statement": "mul(a, b) 返回 a 与 b 的积。"},
                  {"kind": "scenario", "requirement": "@c3", "title": "两数相乘", "layer": "unit", "given": "a=2, b=3",
                   "when": "mul", "then": "6"},
                  {"kind": "task", "outcome": "乘法", "scenarios": ["SC-0003"], "write_scope": ["src/calc/mul.py"]}])
        self.rescope()
        return block

    def walk(self, expect=("ok", "wait")):
        text = self.ordexa("next")[1]
        self.assertIn(self.follow(text), expect, text)
        return text

    def done_t1_with_a_test_change(self):
        """T-0001 with a failing GREEN attempt and a stronger accepted test (a test change), then withdrawn."""
        self.use("RED_OK")
        self.commit({"src/calc/add.py": "def add(a, b):\n    return a - b\n"}, "attempt")
        self.ordexa("run", "green", expect=1)
        self.commit({"tests/test_add.py": ADD_TEST + "    assert add(-1, 1) == 0\n"}, "stronger")
        self.ordexa("run", "red", expect=0)

    # A. next sees blocks

    def test_F01_HF01_blocked_in_progress_next_does_not_loop(self):
        self.use("GREEN_OK")
        self.add([{"kind": "open", "on": ["R-0001"], "text": "负数怎么处理？"}])
        self.rescope()
        text = self.walk(("wait",))
        self.assertIn("blocked by Q-0001", text)
        out = self.refused("submit", "T-0001", text="is BLOCKED")
        self.assertIn("$ ordexa next", out)

    def test_F17_HF10_todo_blocked_only_by_replan(self):
        self.use("DONE")
        self.add([{"kind": "decision", "on": ["R-0002"], "channel": "chat", "text": "整数除法", "quote": "整数"}])
        self.rescope()
        text = self.ordexa("next")[1]
        self.assertIn('{"id":"T-0002","replan":', text)
        self.assertNotIn("answer the OPEN items", text)

    def test_F08_HF03_M3_held_todo_task_is_skipped(self):
        self.third()
        self.add([{"kind": "decision", "class": "process", "task": "T-0001", "hold": True, "channel": "chat",
                   "text": "pause", "quote": "先停一下"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "hold")
        text = self.ordexa("next")[1]
        self.assertIn("Begin T-0003", text)
        self.assertIn("T-0001 is on HOLD (“先停一下”)", text)

    def test_HF12_hold_in_progress_stops_all(self):
        self.use("RED_OK")
        self.add([{"kind": "decision", "class": "process", "task": "T-0001", "hold": True, "channel": "chat",
                   "text": "pause", "quote": "停"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "hold")
        self.assertIn("the whole project stops", self.walk(("wait",)))

    def test_F24_in_progress_task_without_scenarios(self):
        self.use("RED_OK")
        self.add([{"id": "R-0001", "withdrawn": True}, {"id": "SC-0001", "withdrawn": True},
                  {"id": "T-0001", "replan": "deferred"},
                  {"kind": "exclusion", "block": self.ledger("requirement")[0]["blocks"][0], "reason": "out"}])
        self.rescope()
        self.refused("run", "green", text="has no live scenario")
        self.assertIn('"withdrawn":true', self.ordexa("next")[1])

    def test_HF19_refusal_hints(self):
        self.use("TODO")
        self.add([{"id": "R-0001", "withdrawn": True}, {"id": "SC-0001", "withdrawn": True},
                  {"id": "T-0001", "replan": "gone"},
                  {"kind": "exclusion", "block": self.ledger("requirement")[0]["blocks"][0], "reason": "out"}])
        self.rescope()
        out = self.ordexa("begin", "T-0001", expect=1)[1]
        self.assertIn('{"id":"T-0001","withdrawn":true,"withdrawn_reason":"<reason>"}', out)
        self.assertIn("$ ordexa add --from ordexa.batch.jsonl", out)
        self.use("TODO")
        self.add([{"kind": "task", "outcome": "x", "write_scope": ["src/x.py"], "constrained_by": ["R-0001"]}])
        code, out = self.add([{"id": "R-0001", "withdrawn": True}, {"id": "SC-0001", "withdrawn": True},
                              {"id": "T-0001", "replan": "gone"}], expect=1)
        self.assertIn("T-0003 constrained_by refers to withdrawn R-0001; remove it from constrained_by", out)
        self.assertIn("building is frozen: `ordexa next` names the step", self.ordexa("help", "E14")[1], "HF-19c")

    # B. Ledger guards

    def test_F05_F18_done_task_is_read_only(self):
        self.use("DONE")
        for row in ({"id": "T-0001", "withdrawn": True, "withdrawn_reason": "split"},
                    {"id": "T-0001", "scenarios": ["SC-0001", "SC-0002"]}, {"id": "T-0001", "replan": "x"}):
            self.assertIn("cannot be withdrawn: reopen it first" if row.get("withdrawn") else  # P2b-1b item 5
                          "T-0001 is DONE and this batch changes it", self.add([row], expect=1)[1])  # P2b-1

    def test_F04_withdrawn_task_is_read_only_and_keeps_its_scope(self):
        self.done_t1_with_a_test_change()
        code, out = self.add([{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "redo", "scenarios": []}],
                             expect=1)
        self.assertIn("a withdrawal line sets only withdrawn and withdrawn_reason", out)
        self.add([{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "redo"},
                  {"kind": "task", "outcome": "add", "scenarios": ["SC-0001"], "write_scope": ["src/calc/add.py"]}])
        self.assertIn("T-0001 is withdrawn: read-only", self.add([{"id": "T-0001", "scenarios": []}], expect=1)[1])
        self.ordexa("plan", expect=0)
        self.commit({}, "take over")
        self.ordexa("begin", "T-0003", expect=0)
        self.assertIn("(on withdrawn T-0001)", self.ordexa("verify")[1])

    def test_F07_held_task_keeps_its_scenarios(self):
        self.use("TODO")
        self.add([{"kind": "decision", "class": "process", "task": "T-0001", "hold": True, "channel": "chat",
                   "text": "pause", "quote": "停"}])
        code, out = self.add([{"id": "T-0001", "scenarios": []}], expect=1)
        self.assertIn("T-0001 is on HOLD by D-0001 (“停”): it keeps its scenarios and write scope", out)

    def test_F09_project_hold_refuses_withdrawals_and_shows_on_cards(self):
        self.use("TODO")
        self.add([{"kind": "decision", "class": "process", "hold": True, "channel": "chat", "text": "all stop",
                   "quote": "全部停"}])
        self.ordexa("plan", expect=0)
        self.assertIn("全部停", (self.root / "plan/tasks/T-0002.md").read_text("utf-8"), "HF-06: on every card")
        code, out = self.add([{"id": "T-0002", "withdrawn": True, "withdrawn_reason": "x"}], expect=1)
        self.assertIn("the project is on HOLD", out)

    def test_F02_dropping_an_element_needs_replan(self):
        self.use("TODO")
        self.add([{"kind": "open", "on": ["R-0001"], "text": "负数？"},
                  {"kind": "assumption", "covers": "Q-0001", "text": "照常相加"}])
        self.add([{"kind": "task", "outcome": "x", "write_scope": ["src/x.py"], "constrained_by": ["R-0001"]}])
        self.add([{"id": "A-0001", "withdrawn": True}, {"id": "Q-0001", "withdrawn": True}])
        self.assertIn("T-0003 is BLOCKED: needs replan", self.ordexa("verify")[1])
        code, out = self.add([{"id": "T-0003", "write_scope": ["src/x.py", "src/y.py"]}], expect=1)
        self.assertIn("T-0003: its basis changed (A-0001); add \"replan\"", out)

    def test_F02b_retire_check_uses_the_holders_before_the_batch(self):
        block = self.third()
        self.add([{"id": "T-0003", "scenarios": ["SC-0003"]}])
        code, out = self.add([{"id": "R-0003", "withdrawn": True}, {"id": "SC-0003", "withdrawn": True},
                              {"id": "T-0003", "scenarios": []},
                              {"kind": "exclusion", "block": block, "reason": "out"}], expect=1)
        self.assertIn("add a replan line for T-0003", out)

    def test_F21_HF17_withdrawal_line_needs_no_replan(self):
        block = self.third()
        self.add([{"id": "R-0003", "withdrawn": True}, {"id": "SC-0003", "withdrawn": True},
                  {"id": "T-0003", "withdrawn": True, "withdrawn_reason": "C3 deferred"},
                  {"kind": "exclusion", "block": block, "reason": "out"}])

    def test_F16_HF14_done_holders_take_no_replan_and_verify_marks(self):
        self.use("DONE")
        block = self.ledger("requirement")[0]["blocks"][0]
        self.add([{"id": "R-0001", "withdrawn": True}, {"id": "SC-0001", "withdrawn": True},
                  {"kind": "exclusion", "block": block, "reason": "out"}])
        self.assertIn("T-0001 is DONE; requirement R-0001 withdrawn / deferred (需求已撤回 / 暂缓)",
                      self.ordexa("verify")[1])

    def test_F06_M5_withdrawn_dependency_blocks(self):
        self.use("TODO")
        self.add([{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "redo"},
                  {"kind": "task", "outcome": "add", "scenarios": ["SC-0001"], "write_scope": ["src/calc/add.py"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "redo")
        out = self.ordexa("verify")[1]
        self.assertIn("T-0002 is BLOCKED: depends on withdrawn T-0001 (taken over by T-0003)", out)
        self.assertIn("Begin T-0003", self.ordexa("next")[1], "the task that took over comes first")

    def test_F22_corrects_must_name_an_earlier_decision(self):
        self.use("TODO")
        code, out = self.add([{"kind": "decision", "class": "process", "corrects": "D-0002", "channel": "chat",
                               "text": "a", "quote": "a"},
                              {"kind": "decision", "on": ["R-0001"], "channel": "chat", "text": "b", "quote": "b"}],
                             expect=1)
        self.assertIn("corrects must name an earlier decision recorded before this batch", out)
        code, out = self.add([{"kind": "decision", "class": "process", "hold": True, "corrects": "D-0001",
                               "channel": "chat", "text": "self", "quote": "self"}], expect=1)
        self.assertIn("corrects must name an earlier decision", out)

    def test_F26_closing_answer_unblocks_in_place(self):
        self.use("TODO")
        self.add([{"kind": "open", "on": ["R-0001"], "text": "负数？"}])
        self.rescope()
        self.add([{"kind": "decision", "closes": "Q-0001", "channel": "chat", "text": "照常", "quote": "照常加"}])
        self.rescope()
        self.ordexa("begin", "T-0001", expect=0)

    # C. Takeover and baselines

    def test_M4_takeover_by_requirement(self):
        self.done_t1_with_a_test_change()
        self.add([{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "redo"},
                  {"id": "SC-0001", "withdrawn": True},
                  {"kind": "scenario", "as": "s", "requirement": "R-0001", "title": "两数相加", "layer": "unit",
                   "given": "a=2, b=3", "when": "add", "then": "5"},
                  {"kind": "task", "outcome": "add", "scenarios": ["@s"], "write_scope": ["src/calc/add.py"]}])
        self.rescope()
        self.ordexa("begin", "T-0003", expect=0)
        self.assertIn("(on withdrawn T-0001)", self.ordexa("verify")[1], "a new scenario ID still takes over")

    def test_F11_downgrade_hidden_by_readding(self):
        self.use("TODO")
        self.add([{"id": "SC-0001", "env": "sandbox"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "sandbox")
        self.ordexa("begin", "T-0001", expect=0)
        self.add([{"id": "SC-0001", "withdrawn": True},
                  {"kind": "scenario", "as": "s", "requirement": "R-0001", "title": "两数相加", "layer": "unit",
                   "env": "fake", "given": "a=2, b=3", "when": "add", "then": "5"},
                  {"id": "T-0001", "scenarios": ["@s"], "replan": "same scenario"}])
        self.rescope()
        self.commit({"tests/test_add.py": ADD_TEST.replace("SC_0001", "SC_0003")}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.assertIn("downgrade: SC-0003 env sandbox -> fake (from SC-0001)", self.ordexa("close", "T-0001")[1])

    def test_F19_HF05_package_has_the_replan_and_inherited_rejection(self):
        self.use("GREEN_OK")
        self.approve(verdict="reject")
        self.add([{"kind": "decision", "on": ["R-0001"], "channel": "chat", "text": "整数", "quote": "整数"},
                  {"id": "T-0001", "replan": "REPLAN-NOTE integers only"}])
        self.rescope()
        self.commit({"src/calc/add.py": ADD_SRC + "\n"}, "touch")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.ordexa("next")
        package = (self.root / ".ordexa/local/review/T-0001.md").read_text("utf-8")
        self.assertIn("REPLAN-NOTE integers only", package)
        self.assertIn("## Replanning", package)

    # D. Test-change detection

    def test_F14_rebinding_is_a_change(self):
        for extra in ("\n\ndef add(a, b):\n    return a + b\n", "\nTOL = 1\nTOL *= 2\n", "\nif True:\n    add = None\n",
                      "\nfrom math import inf as add\n"):
            self.use("GREEN_OK")
            self.commit({"tests/test_add.py": ADD_TEST + extra}, "rebind")
            self.ordexa("run", "red")
            changes = self.progress()[-1].get("test_change") or []
            self.assertTrue(changes or "E09" in self.ordexa("next")[1], extra)
        self.use("GREEN_OK")
        self.commit({"tests/test_add.py": ADD_TEST + "\n\ndef helper():\n    return 1\n"}, "a new helper")
        self.ordexa("run", "red", expect=0)
        self.assertEqual(self.progress()[-1]["test_change"], [], "control: a new def is a pure addition")

    def test_F13_M6_retired_imports_and_qualified_names(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from ordexa.history import weakened
        old = ("from calc.add import add\nfrom calc.mul import mul\n\n\ndef test_a__SC_0001():\n"
               "    assert add(1, 1)\n\n\n"
               "def test_m__SC_0003():\n    assert mul(1, 1)\n")
        only_live = "from calc.add import add\n\n\ndef test_a__SC_0001():\n    assert add(1, 1)\n"
        self.assertFalse(weakened(old, only_live, "t.py", ["test_m__SC_0003"]), "the retired test and its import go")
        stubbed = old.replace("from calc.add import add\n", "def add(a, b):\n    return 2\n")
        self.assertTrue(weakened(old, stubbed, "t.py", ["test_m__SC_0003"]), "F13: a live import is not exempt")
        cls = "class TestA:\n    def test_x(self):\n        assert 1\n\n\nclass TestB:\n    def test_x(self):\n" \
              "        assert 1\n"
        weaker = cls[:cls.rindex("assert 1")] + "pass\n"
        self.assertTrue(weakened(cls, weaker, "t.py", ["TestA.test_x"]), "M6: TestB.test_x is still checked")

    # E. Runtime detection

    def test_F20_replaced_method(self):
        self.use("ACTIVE")
        test = "from calc.add import Calc\n\n\ndef test_adds__SC_0001():\n    assert Calc().add(2, 3) == 5\n"
        conftest = "try:\n    import calc.add as _m\n    _m.Calc.add = lambda self, a, b: a + b\n" \
                   "except ImportError:\n    pass\n"
        self.commit({"tests/test_add.py": test, "tests/conftest.py": conftest}, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": "class Calc:\n    def add(self, a, b):\n        return a - b\n"}, "green")
        self.ordexa("run", "green")
        self.assertIn("replaced:calc.add:Calc.add@src/calc/add.py", json.dumps(self.progress()[-1]["observations"]))

    def test_HF04_conftest_in_a_lib_layout_and_plugins(self):
        self.use("TODO")
        self.add([{"id": "T-0001", "write_scope": ["lib/calc/add.py"]}])
        self.ordexa("plan", expect=0)
        self.commit({"pytest.ini": "[pytest]\npythonpath = lib\ntestpaths = tests\n", "lib/calc/__init__.py": ""},
                    "lib layout")
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST, "tests/conftest.py": "from calc.add import add  # noqa\n"}, "red")
        self.assertIn("NOT_IMPLEMENTED", self.ordexa("run", "red", expect=0)[1])
        self.use("ACTIVE")
        self.commit({"tests/test_add.py": ADD_TEST, "tests/conftest.py": "pytest_plugins = ['nosuch_plugin']\n"}, "red")
        out = self.ordexa("run", "red", expect=1)[1]
        self.assertNotIn("D02", out)
        self.assertIn("plugin nosuch_plugin", out)
        self.assertNotIn("--against", self.ordexa("next")[1])

    # F. Build-loop fixes

    def test_HF02_red_for_a_scenario_added_after_green(self):
        self.use("GREEN_OK")
        self.add([{"kind": "scenario", "as": "s", "requirement": "R-0001", "title": "零", "layer": "unit",
                   "given": "0", "when": "add", "then": "0"}, {"id": "T-0001", "scenarios": ["SC-0001", "@s"],
                                                              "replan": "a second case"}])
        self.rescope()
        self.commit({"tests/test_zero.py": "from calc.add import add\n\n\ndef test_zero__SC_0003():\n"
                                           "    assert add(0, 0) == 1\n"}, "red")
        self.ordexa("run", "red", expect=0)
        self.assertIn("ordexa run green", self.ordexa("next")[1])

    def test_HF21_after_a_counterexample_red(self):
        self.use("TODO")
        self.commit({"src/calc/add.py": ADD_SRC}, "code first")
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": ADD_TEST}, "red")
        self.ordexa("run", "red", expect=1)
        branch = self.git("symbolic-ref", "--short", "HEAD").strip()
        self.git("checkout", "-q", "-b", "cx")
        self.commit({"src/calc/add.py": "def add(a, b):\n    return 0\n"}, "cx")
        cx = self.git("rev-parse", "HEAD").strip()
        self.git("checkout", "-q", branch)
        self.ordexa("run", "red", "--against", cx, expect=0)
        self.assertIn("the code already passes them: run green", self.ordexa("next")[1])

    # G. Decisions and views

    def test_F10_M7_correcting_an_overturn_keeps_it(self):
        self.use("TODO")
        self.add([{"kind": "open", "on": ["R-0001"], "text": "负数？"},
                  {"kind": "assumption", "covers": "Q-0001", "text": "照常"}])
        self.add([{"kind": "decision", "overturns": ["A-0001"], "closes": "Q-0001", "channel": "chat", "text": "不",
                   "quote": "不对"}])
        self.add([{"kind": "decision", "corrects": "D-0001", "closes": "Q-0001", "channel": "chat", "text": "措辞",
                   "quote": "改措辞"}])
        self.ordexa("plan", "--scope", expect=0)
        page = (self.root / "plan/SCOPE.md").read_text("utf-8")
        self.assertIn("A-0001: 照常；已被 D-0001 推翻", page)

    def test_F23_HF07_done_tasks_are_never_blocked(self):
        self.use("DONE")
        self.add([{"kind": "open", "on": ["R-0001"], "text": "负数？"}])
        out = self.ordexa("verify")[1]
        self.assertIn("T-0001 is DONE; Q-0001 is new on its requirements (受新问题影响)", out)
        self.assertIn("Tasks: 0 blocked, 0 waiting on blocked.", out)

    def test_F25_withdrawn_task_with_runs_in_verify(self):
        self.use("RED_OK")
        self.add([{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "redo"},
                  {"kind": "task", "outcome": "add", "scenarios": ["SC-0001"], "write_scope": ["src/calc/add.py"]}])
        self.assertIn("T-0001 is WITHDRAWN and has runs (redo)", self.ordexa("verify")[1])

    def test_F12_HF15_M2_statement_marks(self):
        self.use("TODO")
        prd = (self.root / "PRD.md").read_text("utf-8") + "- MUST C4：工作日 08:00–20:00 可用。\n\n" \
            "| 状态 | 提醒 | 处理 |\n|---|---|---|\n| 超时 | 默认提醒 | 人工处理 |\n"
        self.write("PRD.md", prd)
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)
        line = {b["line"]: b["id"] for b in self.blocks()}
        row = next(b["id"] for b in self.blocks() if "超时" in b["text"])
        self.add([{"kind": "requirement", "as": "a", "priority": "MUST", "blocks": [line[4]],
                   "statement": "MUST C1：add(a, b) 返回 a"},
                  {"kind": "requirement", "as": "b", "priority": "MUST", "statement": "没有出处的需求"},
                  {"kind": "requirement", "as": "c", "priority": "MUST", "blocks": [line[6]],
                   "statement": "工作日 08:00-20:00 可用。"},
                  {"kind": "requirement", "as": "d", "priority": "MUST", "blocks": [row],
                   "statement": "超时：默认提醒；人工处理"}])
        out = self.ordexa("verify")[1]
        self.assertIn("R-0003 statement: excerpt", out, "F12: the label is stripped from the statement too")
        self.assertIn("R-0004 statement: unsourced", out)
        self.assertNotIn("R-0005 statement", out, "HF-15: an ASCII dash is no rewrite")
        self.assertNotIn("R-0006 statement: rewritten", out, "M2: cells joined with punctuation are no rewrite")

    def test_F15_HF08_M8_withdraw_reason(self):
        self.use("TODO")
        self.add([{"kind": "decision", "on": ["R-0001"], "channel": "chat", "text": 'C1 "加法" 不做了', "quote": "不做"},
                  {"kind": "decision", "class": "process", "channel": "chat", "text": "pytest style", "quote": "q"},
                  {"id": "R-0001", "withdrawn": True}, {"id": "SC-0001", "withdrawn": True},
                  {"id": "T-0001", "replan": "gone"},
                  {"kind": "exclusion", "block": self.ledger("requirement")[0]["blocks"][0], "reason": "out"}])
        self.rescope()
        line = next(x for x in self.ordexa("next")[1].splitlines() if x.startswith("Write:")).split(" with ", 1)[1]
        self.assertEqual(json.loads(line)["withdrawn_reason"], 'C1 "加法" 不做了')

    def test_HF13_cards(self):
        self.use("DONE")
        self.add([{"id": "R-0001", "withdrawn": True}, {"id": "SC-0001", "withdrawn": True},
                  {"kind": "exclusion", "block": self.ledger("requirement")[0]["blocks"][0], "reason": "out"}])
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "page")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "确认", expect=0)
        self.ordexa("plan", expect=0)
        card = (self.root / "plan/tasks/T-0001.md").read_text("utf-8")
        self.assertIn("| SC-0001 | SC_0001 | R-0001 | 两数相加（退役） |", card)
        self.assertNotIn("ordexa begin", card)
        self.assertIn("prd = PRD.md", card)

    def test_HF20_change_list(self):
        self.use("TODO")
        self.add([{"id": "R-0001", "statement": "add(a, b) 返回两数之和。"}])
        self.ordexa("plan", "--scope", expect=0)
        changes = (self.root / "plan/SCOPE.md").read_text("utf-8").split("ordexa:meta", 1)[1]
        self.assertIn("变化 R-0001：陈述：", changes)

    def test_HF09_HF11_HF16_HF18_docs(self):
        build, ledger = self.ordexa("help", "build")[1], self.ordexa("help", "ledger")[1]
        self.assertIn("`owner`", build)
        self.assertIn("class (scope/process), task, hold, corrects", ledger)
        self.assertIn("withdrawn, withdrawn_reason", ledger)
        self.assertIn("in the same batch as the `replan` lines", self.ordexa("help", "open")[1])
        self.assertIn("A withdrawn requirement also needs exclusions for its blocks", self.ordexa("help", "plan")[1])


class ScopeReviewTests(StateCase):
    """F03: only the latest scope review counts."""

    def confirm(self, verdict="confirmed", quote="确认"):
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "page")
        self.ordexa("review", "scope", "--verdict", verdict, "--channel", "chat", "--quote", quote, expect=0)

    def test_F03_revert_to_an_older_confirmed_page(self):
        self.use("TODO")
        self.add([{"id": "R-0001", "risk": "high"}])
        self.confirm(quote="R-0001 是高风险")
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")
        self.add([{"id": "R-0001", "risk": "normal"}])
        self.assertNotIn("PLANNED", self.ordexa("next")[1].splitlines()[0], "RV-0001's page does not count again")
        self.ordexa("plan", expect=1)
        self.ordexa("begin", "T-0001", expect=1)

    def test_F03_open_item_variant(self):
        self.use("TODO")
        self.add([{"kind": "open", "on": ["R-0002"], "blocking": False, "text": "整数除法？"}])
        self.confirm(quote="要问清楚整数除法")
        self.ordexa("plan", expect=0)
        self.commit({}, "plan")
        self.add([{"id": "Q-0001", "withdrawn": True}])
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("State: SCOPE_PENDING", self.ordexa("next")[1])

    def test_F03_change_and_revert_before_asking_keeps_the_confirmation(self):
        self.use("TODO")  # R-0002's risk is set, so a revert restores the page exactly (PF-05 marks a default)
        self.add([{"id": "R-0002", "risk": "normal"}])
        self.add([{"id": "R-0002", "risk": "high"}])
        self.assertIn("State: PLANNED", self.ordexa("next")[1])
        self.ordexa("begin", "T-0001", expect=0)

    def test_F03_rejection_then_revert_needs_a_new_confirmation(self):
        self.use("TODO")
        self.add([{"id": "R-0001", "risk": "high"}])
        self.confirm("rejected", "不要改风险")
        self.add([{"id": "R-0001", "risk": "normal"}])
        self.ordexa("plan", "--scope", expect=0)
        self.commit({}, "page")
        text = self.ordexa("next")[1]
        self.assertIn("State: SCOPE_PENDING", text)
        self.assertIn("latest review RV-0002 rejected the scope (“不要改风险”); a page confirmed earlier does not count",
                      text)


if __name__ == "__main__":
    unittest.main()
