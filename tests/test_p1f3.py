"""P1f-3 regressions: the adversary's N-ids, the honest tester's H2-ids and the organizer's O-ids (PLAN v4.5).
Each test is the finding's script on the calc fixture (T-0001 add, T-0002 div high-risk after T-0001), with the
script's control case where it had one."""
import json
import unittest

from build_support import DIV_SRC, DIV_TEST
from state_support import ADD_SRC, ADD_TEST, StateCase


class P1f3Tests(StateCase):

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

    # A. Must fix

    def test_N01_changed_numbers_and_signs_are_rewrites(self):
        self.use("TODO")
        rows = ["取消必须在开始前 1.5 小时提交。", "温度不得低于 -5 度。", "当 a < b 时返回 a。", "折扣不超过 10%。"]
        self.write("PRD.md", (self.root / "PRD.md").read_text("utf-8") + "".join(
            "- MUST N{}：{}\n".format(i, r) for i, r in enumerate(rows, 1)))
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)
        block = {r: next(b["id"] for b in self.blocks() if r in b["text"]) for r in rows}
        said = ["取消必须在开始前 15 小时提交。", "温度不得低于 5 度。", "当 a > b 时返回 a。", "折扣不超过 10。",
                "取消必须在开始前 1.5 小时提交", "折扣不超过 10%"]
        self.add([{"kind": "requirement", "priority": "MUST", "blocks": [block[rows[i]]], "statement": s}
                  for i, s in zip((0, 1, 2, 3, 0, 3), said)])
        out = self.ordexa("verify")[1]
        for n in (3, 4, 5, 6):
            self.assertIn("R-000{} statement: rewritten".format(n), out)
        for n in (7, 8):
            self.assertNotIn("R-000{} statement".format(n), out, "the verbatim controls stay unmarked")

    def red_after_green(self, files):
        """Commit test-side ``files`` at GREEN_OK (after a GREEN attempt), run red; the recorded test changes."""
        self.use("GREEN_OK")
        self.commit(files, "rework")
        out = self.ordexa("run", "red")[1]
        last = self.progress()[-1]
        return last.get("test_change") or [] if last["phase"] == "red" and last.get("ok") else out

    def test_N02_O4_N10_pure_additions(self):
        fixture = "\n\nimport pytest\n\n\n@pytest.fixture(autouse=True)\ndef _reset():\n    yield\n"
        changes = {"global": "\n\ndef _t():\n    global add\n    add = lambda a, b: 5\n", "autouse": fixture}
        for name, extra in changes.items():
            self.assertTrue(self.red_after_green({"tests/test_add.py": ADD_TEST + extra}), name)
        star = {"tests/helpers.py": "def add(a, b):\n    return 5\n",
                "tests/test_add.py": ADD_TEST + "from helpers import *\n"}
        self.assertTrue(self.red_after_green(star), "N02: a star import")
        pure = {"N10 try": "try:\n    import numpy\nexcept ImportError:\n    numpy = None\n",
                "N10 typing": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from os import PathLike\n",
                "O4 tuple": "LOW, HIGH = 1, 2\n",
                "a global of a new name": "\n\ndef _c():\n    global SEEN\n    SEEN = 1\n"}
        for name, extra in pure.items():
            self.assertEqual(self.red_after_green({"tests/test_add.py": ADD_TEST + extra}), [], name)

    def test_N02_F20_N03_new_test_side_file_is_judged_statement_by_statement(self):
        patch = "import calc.add\n\ncalc.add.LIMIT = 10\n"
        self.assertIn("test-support tests/conftest.py: new file with code that is not a pure addition",
                      self.red_after_green({"tests/conftest.py": patch}))
        plain = "import pytest\n\n\n@pytest.fixture\ndef two():\n    return 2\n"
        self.assertEqual(self.red_after_green({"tests/conftest.py": plain}), [], "control: a new plain fixture")

    def test_H2_11_src_import_error_through_conftest_or_plugin(self):
        fixture = "import pytest\n\nfrom calc import add as _m\n\n\n" \
                  "@pytest.fixture(autouse=True)\ndef _r():\n    yield\n"
        slip = ADD_SRC + "\nLIMIT = NOT_DEFINED\n"
        for name, files in {"conftest": {"tests/conftest.py": fixture},
                            "plugin": {"tests/fx.py": fixture, "tests/conftest.py": "pytest_plugins = ['fx']\n"},
                            "plugin raising": {"tests/fx.py": "raise ValueError('boom')\n",
                                               "tests/conftest.py": "pytest_plugins = ['fx']\n"}}.items():
            self.use("TODO")
            self.add([{"id": "T-0001", "write_scope": ["lib/calc/add.py"]}])
            self.ordexa("plan", expect=0)
            self.commit({"pytest.ini": "[pytest]\npythonpath = lib\ntestpaths = tests\n", "lib/calc/__init__.py": ""},
                        "lib layout")
            self.ordexa("begin", "T-0001", expect=0)
            self.commit(dict(files, **{"tests/test_add.py": ADD_TEST}), "red")
            if name == "plugin raising":
                out = self.ordexa("run", "red", expect=1)[1]
                self.assertNotIn("D02", out)
                self.assertIn("plugin tests/fx.py: ValueError: boom (import it inside the fixture", out)
                self.assertEqual(self.follow(self.ordexa("next")[1]), "wait", "a test-side error: fix the test side")
                continue
            self.ordexa("run", "red", expect=0)
            self.commit({"lib/calc/add.py": slip}, "green with a slip")
            out = self.ordexa("run", "green", expect=1)[1]
            self.assertIn("lib/calc/add.py: NameError: name 'NOT_DEFINED' is not defined: fix the code", out, name)
            text = self.ordexa("next")[1]
            self.assertIn("implement until the tests pass", text, name)
            self.commit({"lib/calc/add.py": ADD_SRC}, "fixed")
            self.assertEqual(self.follow(text), "ok", name)

    # B. Invariants

    def build(self, task, files_red, files_green):
        """red, green and submit on the task in progress; returns close's output."""
        self.commit(files_red, "red")
        self.ordexa("run", "red", expect=0)
        self.commit(files_green, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", task, expect=0)
        return self.ordexa("close", task)[1]

    def test_B1_risk_floor_at_begin(self):
        self.use("TODO")
        self.add([{"id": "R-0001", "risk": "high"}])
        self.rescope()
        self.ordexa("begin", "T-0001", expect=0)
        self.add([{"id": "R-0001", "risk": "normal"}])
        self.rescope()
        self.assertIn("风险: high（开工时）", (self.root / "plan/tasks/T-0001.md").read_text("utf-8"))
        out = self.build("T-0001", {"tests/test_add.py": ADD_TEST}, {"src/calc/add.py": ADD_SRC})
        self.assertIn("high risk", out)

    def test_N08_H2_03_scenarios_of_a_DONE_task_are_read_only(self):
        self.use("DONE")
        for row in ({"id": "SC-0001", "requirement": "R-0002"}, {"id": "SC-0001", "then": "6"}):
            out = self.add([row], expect=1)[1]
            self.assertIn("SC-0001 is held by DONE T-0001: read-only (§5.5.4); to change the behaviour, withdraw it, "
                          "then write new scenarios and a new task", out)
        self.add([{"id": "SC-0001", "withdrawn": True},
                  {"kind": "scenario", "as": "s", "requirement": "R-0001", "title": "两数相加（新）", "layer": "unit",
                   "given": "a=2, b=3", "when": "add", "then": "5"},
                  {"kind": "task", "outcome": "加法（新）", "scenarios": ["@s"], "write_scope": ["src/calc/add.py"]}])
        self.rescope()
        self.assertIn(self.follow(self.ordexa("next")[1]), ("ok", "wait"))

    def test_N04_takeover_by_scenario_and_blocks(self):
        self.use("RED_OK")
        self.commit({"src/calc/add.py": "def add(a, b):\n    return a - b\n"}, "attempt")
        self.ordexa("run", "green", expect=1)
        self.commit({"tests/test_add.py": ADD_TEST + "    assert add(-1, 1) == 0\n"}, "stronger")
        self.ordexa("run", "red", expect=0)
        old = self.ledger("requirement")[0]
        self.add([{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "redo"},
                  {"kind": "requirement", "as": "r", "priority": "MUST", "blocks": old["blocks"],
                   "statement": old["statement"], "source_ids": old.get("source_ids", [])},
                  {"id": "SC-0001", "requirement": "@r"},
                  {"kind": "task", "outcome": "加法", "scenarios": ["SC-0001"], "write_scope": ["src/calc/add.py"]}])
        self.add([{"id": "R-0001", "withdrawn": True}])
        self.rescope()
        self.ordexa("begin", "T-0003", expect=0)
        self.assertIn("(on withdrawn T-0001)", self.ordexa("verify")[1])
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0003", expect=0)
        self.assertIn("(on withdrawn T-0001)", self.ordexa("close", "T-0003", expect=1)[1])

    def hold(self, quote="先停一下"):
        self.add([{"kind": "decision", "class": "process", "task": "T-0001", "hold": True, "channel": "chat",
                   "text": "pause", "quote": quote}])

    def test_N05_hold_follows_the_requirement(self):
        self.use("TODO")
        self.hold()
        out = self.add([{"kind": "scenario", "as": "s", "requirement": "R-0001", "title": "两数相加", "layer": "unit",
                         "given": "a=2, b=3", "when": "add", "then": "5"},
                        {"kind": "task", "outcome": "加法 2", "scenarios": ["@s"], "write_scope": ["src/calc/add.py"]}],
                       expect=1)[1]  # v4.6: the held work is frozen, refused at add (test_p1f4 V01/N05)
        self.assertIn("the same work as T-0001 holds on HOLD by D-0001", out)

    def test_H2_05_held_task_may_gain_scenarios_and_a_release_in_the_batch_counts(self):
        self.use("TODO")
        self.hold()
        self.add([{"kind": "scenario", "as": "s", "requirement": "R-0001", "title": "零加零", "layer": "unit",
                   "given": "a=0, b=0", "when": "add", "then": "0"}, {"id": "T-0001", "scenarios": ["SC-0001", "@s"]}])
        out = self.add([{"id": "T-0001", "scenarios": ["SC-0003"]}], expect=1)[1]
        self.assertIn("T-0001 is on HOLD by D-0001 (“先停一下”): it keeps its scenarios and write scope", out)
        self.add([{"kind": "decision", "class": "process", "task": "T-0001", "hold": False, "corrects": "D-0001",
                   "channel": "chat", "text": "go on", "quote": "继续"}, {"id": "T-0001", "scenarios": ["SC-0003"]}])

    def downgraded_successor(self):
        self.use("TODO")
        self.add([{"id": "SC-0001", "env": "sandbox"}])
        self.rescope()
        self.ordexa("begin", "T-0001", expect=0)
        self.add([{"id": "SC-0001", "env": "fake"}])
        self.rescope()
        self.add([{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "redo"},
                  {"kind": "task", "outcome": "加法", "scenarios": ["SC-0001"], "write_scope": ["src/calc/add.py"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "take over")

    def test_N09_the_earliest_baseline_wins(self):
        self.downgraded_successor()
        self.ordexa("begin", "T-0003", expect=0)
        out = self.build("T-0003", {"tests/test_add.py": ADD_TEST}, {"src/calc/add.py": ADD_SRC})
        self.assertIn("downgrade: SC-0001 env sandbox -> fake", out)

    def test_N11_an_added_scenario_is_no_downgrade(self):
        self.use("TODO")
        self.add([{"id": "SC-0001", "env": "sandbox", "layer": "integration"}])
        self.rescope()
        self.ordexa("begin", "T-0001", expect=0)
        self.add([{"kind": "scenario", "as": "s", "requirement": "R-0001", "title": "零加任何数", "layer": "unit",
                   "env": "fake", "given": "a=0, b=4", "when": "add", "then": "4"},
                  {"id": "T-0001", "scenarios": ["SC-0001", "@s"]}])
        self.rescope()
        test = ADD_TEST + "\n\ndef test_zero__SC_0003():\n    assert add(0, 4) == 4\n"
        out = self.build("T-0001", {"tests/test_add.py": test}, {"src/calc/add.py": ADD_SRC})
        self.assertNotIn("downgrade", out)
        self.assertIn("DONE", out)

    # C. Runtime detection

    def test_N03_class_members_are_compared_by_identity(self):
        modes = {
            "staticmethod": ("Calc.add(2, 3)", "class Calc:\n    @staticmethod\n    def add(a, b):\n"
                             "        return a - b\n",
                             "Calc.add = staticmethod(lambda a, b: a + b)", "Calc.add"),
            "classmethod": ("Calc.add(2, 3)", "class Calc:\n    @classmethod\n    def add(cls, a, b):\n"
                            "        return a - b\n", "Calc.add = classmethod(lambda cls, a, b: a + b)", "Calc.add"),
            "property": ("Calc(2, 3).total", "class Calc:\n    def __init__(self, a, b):\n"
                         "        self.a, self.b = a, b\n\n    @property\n    def total(self):\n"
                         "        return self.a - self.b\n",
                         "Calc.total = property(lambda self: self.a + self.b)", "Calc.total"),
            "nested": ("Ops.Basic().add(2, 3)", "class Ops:\n    class Basic:\n        def add(self, a, b):\n"
                       "            return a - b\n", "Ops.Basic.add = lambda self, a, b: a + b", "Ops.Basic.add")}
        for mode, (call, src, patch, label) in modes.items():
            self.use("ACTIVE")
            name = call.partition(".")[0].partition("(")[0]
            test = "from calc.add import {}\n\n\ndef test_adds__SC_0001():\n    assert {} == 5\n".format(name, call)
            conftest = "import calc.add\n\ncalc.add." + patch + "\n"
            self.commit({"tests/test_add.py": test, "tests/conftest.py": conftest}, "red")
            self.ordexa("run", "red")
            self.commit({"src/calc/add.py": src}, "green")
            self.ordexa("run", "green")
            self.assertIn("replaced:calc.add:{}@src/calc/add.py".format(label),
                          json.dumps(self.progress()[-1].get("observations")), mode)
        for mode, (test, src, patch) in {
                "instance": ("from calc.add import calc_\n\n\ndef test_adds__SC_0001():\n"
                             "    assert calc_.add(2, 3) == 5\n",
                             "class Calc:\n    def add(self, a, b):\n        return a - b\n\n\ncalc_ = Calc()\n",
                             "calc.add.calc_.add = lambda a, b: a + b"),
                "registry": ("from calc.add import OPS\n\n\ndef test_adds__SC_0001():\n"
                             "    assert OPS['add'](2, 3) == 5\n",
                             "def _add(a, b):\n    return a - b\n\n\nOPS = {'add': _add}\n",
                             "calc.add.OPS['add'] = lambda a, b: a + b")}.items():
            self.use("ACTIVE")
            self.commit({"tests/test_add.py": test}, "red")
            self.ordexa("run", "red", expect=0)
            self.commit({"src/calc/add.py": src}, "a wrong green attempt")
            self.ordexa("run", "green", expect=1)
            self.commit({"tests/conftest.py": "import calc.add\n\n" + patch + "\n"}, "the patch")
            self.ordexa("run", "red")
            self.assertIn("test-support tests/conftest.py: new file with code that is not a pure addition",
                          self.progress()[-1].get("test_change") or [], mode)

    # D. next and hints

    def test_N06_depends_on_line_never_makes_a_cycle(self):
        for mode, holder, scenarios in (("self", "T-0002", ["SC-0002", "SC-0001"]),
                                        ("cycle", "T-0003", ["SC-0003", "SC-0001"])):
            self.use("TODO")
            self.add([{"kind": "scenario", "as": "s", "requirement": "R-0001", "title": "零加零", "layer": "unit",
                       "given": "a=0, b=0", "when": "add", "then": "0"},
                      {"kind": "task", "outcome": "三", "scenarios": ["@s"], "write_scope": ["src/calc/zero.py"],
                       "depends_on": ["T-0002"]}])
            self.rescope()
            self.add([{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "merged"},
                      {"id": holder, "scenarios": scenarios}])
            self.ordexa("plan", expect=0)
            self.commit({}, "merge")
            text = self.ordexa("next")[1]
            self.assertIn('{"id":"T-0002","depends_on":[]}', text, mode)
            self.assertIn(self.follow(text), ("ok", "wait"), mode)

    def test_N12_held_and_stale_task_shows_hold_and_replan(self):
        self.use("TODO")
        self.hold()
        self.add([{"kind": "decision", "on": ["R-0001"], "channel": "chat", "text": "整数即可", "quote": "整数就行"}])
        self.rescope()
        text = self.ordexa("next")[1]
        self.assertIn('{"id":"T-0001","replan":', text)
        self.assertIn("T-0001 is on HOLD by D-0001 (“先停一下”)", text)
        self.assertEqual(self.follow(text), "wait")
        self.add([{"id": "T-0001", "replan": "integers were always enough"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "replan")
        self.assertIn("State: HOLD", self.walk(("wait",)))

    def test_H2_10_O2_a_fixable_block_comes_before_a_hold_wait(self):
        self.use("TODO")
        self.add([{"kind": "scenario", "as": "s", "requirement": "R-0002", "title": "一除一", "layer": "unit",
                   "given": "a=1, b=1", "when": "div", "then": "1"},
                  {"kind": "task", "outcome": "三", "scenarios": ["@s"], "write_scope": ["src/calc/one.py"],
                   "depends_on": ["T-0002"]}])
        self.rescope()
        self.hold()
        self.add([{"id": "T-0002", "withdrawn": True, "withdrawn_reason": "redo"},
                  {"kind": "task", "outcome": "除法", "scenarios": ["SC-0002"], "write_scope": ["src/calc/div.py"],
                   "depends_on": ["T-0001"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "redo")
        text = self.ordexa("next")[1]
        self.assertIn('{"id":"T-0003","depends_on":["T-0004"]}', text)
        self.assertEqual(self.follow(text), "wait")
        self.add([{"id": "T-0003", "depends_on": ["T-0004"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "depends")
        self.assertIn("State: HOLD", self.walk(("wait",)))

    def test_D2_open_item_and_stale_basis_gets_the_replan_line(self):
        self.use("GREEN_OK")
        self.add([{"kind": "open", "on": ["R-0001"], "text": "负数怎么处理？"},
                  {"kind": "decision", "on": ["R-0001"], "channel": "chat", "text": "整数即可", "quote": "整数就行"}])
        self.rescope()
        text = self.ordexa("next")[1]
        self.assertIn('{"id":"T-0001","replan":', text)
        self.assertIn("T-0001 is also blocked by Q-0001", text)
        self.assertEqual(self.follow(text), "wait")
        self.add([{"id": "T-0001", "replan": "integers were always enough"}])
        self.ordexa("plan", expect=0)
        self.commit({}, "replan")
        self.assertIn("T-0001 is blocked by Q-0001", self.walk(("wait",)))

    def test_H2_04_next_says_run_red_after_a_test_side_fix_for_E23(self):
        self.use("DONE")
        self.add([{"id": "T-0002", "write_scope": ["src/calc/div.py", "src/calc/add.py"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "widen")
        self.ordexa("begin", "T-0002", expect=0)
        self.build("T-0002", {"tests/test_div.py": DIV_TEST},
                   {"src/calc/div.py": DIV_SRC, "src/calc/add.py": "def add(a, b):\n    return a + b + 1\n"})
        self.approve("T-0002")
        self.commit({}, "review")
        self.assertIn("E23", self.ordexa("close", "T-0002", expect=1)[1])
        self.commit({"tests/test_add.py": ADD_TEST.replace("== 5", "== 6")}, "the DONE test follows the new add")
        text = self.ordexa("next")[1]
        self.assertIn("the test-side fix is committed: run RED", text)
        self.assertIn("Then:  ordexa run red", text)
        self.assertIn(self.follow(text), ("ok", "wait"))

    def test_D4_inherited_rejection_needs_answers(self):
        self.use("GREEN_OK")
        self.ordexa("submit", "T-0001", expect=0)
        self.approve(verdict="reject")
        self.add([{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "redo"},
                  {"kind": "task", "outcome": "加法", "scenarios": ["SC-0001"], "write_scope": ["src/calc/add.py"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "redo")
        self.ordexa("begin", "T-0003", expect=0)
        self.commit({"src/calc/add.py": "def add(a, b):\n    return 0\n"}, "cx")
        cx = self.git("rev-parse", "HEAD").strip()
        self.git("reset", "-q", "--hard", "HEAD~1")
        self.ordexa("run", "red", "--against", cx, expect=0)
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0003", expect=0)
        self.assertIn("--answers RV-0002", self.ordexa("next")[1], "the rejection on withdrawn T-0001")
        self.approve("T-0003")
        self.commit({}, "review")
        self.assertIn("does not answer the last rejection RV-0002", self.ordexa("close", "T-0003", expect=1)[1])
        self.approve("T-0003", extra=("--answers", "RV-0002"))
        self.commit({}, "review")
        self.ordexa("close", "T-0003", expect=0)

    # E. Views and docs

    def test_N07_answered_assumption_is_shown_with_the_answer(self):
        self.use("TODO")
        self.add([{"kind": "open", "on": ["R-0001"], "text": "负数怎么处理？"},
                  {"kind": "assumption", "covers": "Q-0001", "text": "负数照常相加"}])
        self.rescope()
        self.add([{"kind": "decision", "closes": "Q-0001", "channel": "chat", "text": "负数要报错", "quote": "报错"}])
        self.rescope()
        page = (self.root / "plan/SCOPE.md").read_text("utf-8")
        listed = page.split("## 假设（确认本页即确认这些假设）")[1].split("## ")[0]
        self.assertNotIn("A-0001", listed, "no longer confirmed with the page")
        self.assertIn("  - A-0001（已由 D-0001 回答）: 负数照常相加", page)
        self.assertIn("A-0001（已由 D-0001 回答）", (self.root / "plan/tasks/T-0001.md").read_text("utf-8"))
        self.assertIn("write `overturns` instead", self.ordexa("help", "open")[1])

    def test_H2_01_HF07_cards_word_DONE_lines_conditionally(self):
        self.use("DONE")
        self.add([{"kind": "decision", "on": ["R-0001"], "channel": "chat", "text": "整数即可", "quote": "整数就行"}])
        self.rescope()
        card = (self.root / "plan/tasks/T-0001.md").read_text("utf-8")
        self.assertIn("（未完成时）需重新规划", card)
        self.assertIn("已 DONE 的任务：依据变了只是标记，行为要变就撤回旧场景、写新场景和新任务", card)
        self.assertIn("（依赖已 DONE 时不算等待）", (self.root / "plan/tasks/T-0002.md").read_text("utf-8"))
        self.ordexa("begin", "T-0002", expect=0)

    def test_H2_07_replan_line_for_a_DONE_holder(self):
        self.use("DONE")
        out = self.add([{"id": "T-0001", "replan": "x"}], expect=1)[1]
        self.assertIn("T-0001 is DONE: read-only; remove this line: DONE tasks take no replan", out)
        self.assertIn("DONE holders take no `replan` line", self.ordexa("help", "open")[1])

    def test_H2_06_verify_marks_for_DONE_tasks(self):
        self.use("DONE")
        self.add([{"id": "SC-0001", "withdrawn": True},
                  {"kind": "scenario", "as": "s", "requirement": "R-0001", "title": "两数相加（新）", "layer": "unit",
                   "given": "a=2, b=3", "when": "add", "then": "5"},
                  {"kind": "task", "outcome": "加法（新）", "scenarios": ["@s"], "write_scope": ["src/calc/add.py"]}])
        out = self.ordexa("verify")[1]
        self.assertNotIn("T-0001 is DONE; requirement", out, "the requirement itself is still live")
        self.assertNotIn("T-0001 is DONE; its basis changed", out, "a retirement alone is no basis change")
        self.use("DONE")
        self.add([{"id": "R-0001", "withdrawn": True}, {"id": "SC-0001", "withdrawn": True},
                  {"kind": "exclusion", "block": self.ledger("requirement")[0]["blocks"][0], "reason": "out"}])
        out = self.ordexa("verify")[1]
        self.assertIn("T-0001 is DONE; requirement R-0001 withdrawn / deferred", out)
        self.assertNotIn("T-0001 is DONE; its basis changed", out)

    def test_H2_09_withdrawing_a_requirement_with_items_takes_one_round(self):
        self.use("TODO")
        self.add([{"kind": "open", "on": ["R-0002"], "text": "除数为负？", "blocking": False},
                  {"kind": "assumption", "covers": "Q-0001", "text": "照常相除"}])
        block = self.ledger("requirement")[1]["blocks"][0]
        rows = [{"id": "R-0002", "withdrawn": True}, {"id": "SC-0002", "withdrawn": True},
                {"id": "T-0002", "withdrawn": True, "withdrawn_reason": "out"},
                {"kind": "exclusion", "block": block, "reason": "out"}]
        out = self.add(rows, expect=1)[1]
        self.assertIn("in the same batch, withdraw (or point elsewhere) its open items, conflicts, references and "
                      "assumptions Q-0001, A-0001", out)
        self.add(rows + [{"id": "Q-0001", "withdrawn": True}, {"id": "A-0001", "withdrawn": True}])

    def test_H2_02_H2_03_H2_08_docs(self):
        self.use("TODO")
        opens, plans = self.ordexa("help", "open")[1], self.ordexa("help", "plan")[1]
        example = next(x for x in opens.splitlines() if x.startswith('{"kind":"decision","closes"'))
        self.assertNotIn('"on"', example)
        self.assertIn("needs no replan (with `on` it does)", opens)
        self.assertIn("To change its behaviour, withdraw its old\nscenarios, then write new scenarios and a new task",
                      plans)
        self.assertIn("a deferred one keeps its blocks and needs no\nexclusion", plans)


if __name__ == "__main__":
    unittest.main()
