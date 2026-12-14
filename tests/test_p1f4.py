"""P1f-4 regressions: the adversary's V-ids, the honest tester's H3-ids and the organizer's P-ids (PLAN v4.6).
Each test is the finding's script on the calc fixture (T-0001 add, T-0002 div high-risk after T-0001), with the
script's control case where it had one."""
import unittest

from state_support import ADD_SRC, ADD_TEST, StateCase

CONFTEST = "import pytest\n\n\n@pytest.fixture\ndef tol():\n    return 1e-9\n"
TOL_TEST = "from calc.add import add\n\n\ndef test_adds__SC_0001(tol):\n    assert abs(add(2, 3) - 5) < tol\n"
CLASS_TEST = ("from calc.add import add\n\n\nclass TestAdd:\n    tol = 1e-9\n\n    def test_adds__SC_0001(self):\n"
              "        assert abs(add(2, 3) - 5) < self.tol\n")
UNIT_TEST = ("import unittest\n\nfrom calc.add import add\n\n\nclass AddTest(unittest.TestCase):\n    tol = 1e-9\n\n"
             "    def test_adds__SC_0001(self):\n        self.assertLess(abs(add(2, 3) - 5), self.tol)\n")


class P1f4Tests(StateCase):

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

    def rework(self, base, added):
        """RED and GREEN with ``base`` test-side files, then commit ``added`` and run red: the test changes."""
        self.use("ACTIVE")
        self.commit(base, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.commit(added, "rework")
        out = self.ordexa("run", "red")[1]
        last = self.progress()[-1]
        return last.get("test_change") or [] if last["phase"] == "red" and last.get("ok") else ["refused", out]

    # A1. Code that pytest or unittest runs by itself

    def test_P1_implicit_runs_are_changes(self):
        module = "import pytest\nfrom calc.add import add\n\nTOL = 1e-9\n\n\ndef test_adds__SC_0001():\n" \
                 "    assert abs(add(2, 3) - 5) < TOL\n"
        cases = {
            "setup_module": ({"tests/test_add.py": module}, {"tests/test_add.py": module + (
                "\n\ndef setup_module(module):\n    module.TOL = 10\n")}),
            "override": ({"tests/conftest.py": CONFTEST, "tests/test_add.py": TOL_TEST}, {"tests/test_add.py": (
                "import pytest\n" + TOL_TEST + "\n\n@pytest.fixture\ndef tol():\n    return 10\n")}),
            "setup_method": ({"tests/test_add.py": CLASS_TEST}, {"tests/test_add.py": CLASS_TEST + (
                "\n    def setup_method(self, method):\n        self.tol = 10\n")}),
            "autouse_call": ({"tests/test_add.py": module}, {"tests/test_add.py": module + (
                "\n\ndef _loosen():\n    globals()['TOL'] = 10\n\n\n"
                "loosen = pytest.fixture(autouse=True)(_loosen)\n")}),
            "unittest setUp": ({"tests/test_add.py": UNIT_TEST}, {"tests/test_add.py": UNIT_TEST + (
                "\n    def setUp(self):\n        self.tol = 10\n")}),
            "override from a subfolder": ({"tests/conftest.py": CONFTEST, "tests/calc/test_add.py": TOL_TEST}, {
                "tests/calc/conftest.py": CONFTEST.replace("1e-9", "10")}),
        }
        for name, (base, added) in cases.items():
            self.assertTrue(self.rework(base, added), name)
        self.assertIn("now runs tol@tests/calc/conftest.py:tol", " ".join(self.progress()[-1]["test_change"]))
        controls = {
            "a new test": TOL_TEST + "\n\ndef test_more(tol):\n    assert add(1, 1) == 2\n",
            "a new helper": TOL_TEST + "\n\ndef helper():\n    return 1\n",
            "a new fixture": "import pytest\n" + TOL_TEST + "\n\n@pytest.fixture\ndef other():\n    return 2\n"}
        for name, text in controls.items():
            self.assertEqual(self.rework({"tests/conftest.py": CONFTEST, "tests/test_add.py": TOL_TEST},
                                         {"tests/test_add.py": text}), [], name)

    # A2. Import-time errors by where the missing module or name lives

    def test_V03_missing_module_outside_the_write_scope(self):
        src = "from calc.settings import PRECISION\n\n\ndef add(a, b):\n    return round(a + b, PRECISION)\n"
        conftest = "import pytest\nimport calc.add\n\n\n@pytest.fixture\ndef adder():\n    return calc.add.add\n"
        line = '{"id":"T-0001","write_scope":["src/calc/add.py","src/calc/settings.py"]}'
        for mode, files in (("direct", {"tests/test_add.py": ADD_TEST}), ("conftest", {
                "tests/conftest.py": conftest, "tests/test_add.py": "def test_adds__SC_0001(adder):\n"
                                                                     "    assert adder(2, 3) == 5\n"})):
            self.use("TODO")
            self.commit({"src/calc/add.py": src}, "skeleton")
            self.ordexa("begin", "T-0001", expect=0)
            self.commit(files, "red")
            out = self.ordexa("run", "red", expect=1)[1]
            self.assertIn("src/calc/settings.py is outside the write scope: widen it", out, mode)
            self.assertIn(line, out, mode)
            self.assertNotIn("run green", out, mode)
            text = self.ordexa("next")[1]
            self.assertIn(line, text, mode)
            self.assertIn("then ordexa run red", text, mode)
            self.add([{"id": "T-0001", "write_scope": ["src/calc/add.py", "src/calc/settings.py"]}])
            self.ordexa("plan", expect=0)
            self.commit({}, "widen")
            self.assertIn("RED_OK", self.ordexa("run", "red", expect=0)[1], mode)
            self.commit({"src/calc/settings.py": "PRECISION = 6\n"}, "settings")
            self.assertEqual(self.follow(self.ordexa("next")[1]), "ok", mode)

    def test_H3_01_missing_src_name_through_conftest_or_plugin(self):
        fixture = "import pytest\n\nfrom calc.add import clear\n\n\n@pytest.fixture(autouse=True)\ndef _r():\n" \
                  "    yield\n    clear()\n"
        for mode, files in (("conftest", {"tests/conftest.py": fixture}), ("plugin", {
                "tests/fx.py": fixture, "tests/conftest.py": "pytest_plugins = ['fx']\n"})):
            self.use("ACTIVE")
            self.commit(dict(files, **{"tests/test_add.py": ADD_TEST}), "red")
            self.assertIn("RED_OK", self.ordexa("run", "red", expect=0)[1], mode)
            self.commit({"src/calc/add.py": ADD_SRC + "\n\ndef clear_all():\n    pass\n"}, "a misnamed function")
            out = self.ordexa("run", "green", expect=1)[1]
            self.assertIn("cannot import name 'clear'", out, mode)
            self.assertIn("implement it in src/calc/add.py, commit, run green", out, mode)
            text = self.ordexa("next")[1]
            self.assertIn("implement until the tests pass", text, mode)
            self.commit({"src/calc/add.py": ADD_SRC + "\n\ndef clear():\n    pass\n"}, "fixed")
            self.assertEqual(self.follow(text), "ok", mode)

    # B. One definition of the same work

    def scenario(self, req, title, alias="s", **more):
        return dict({"kind": "scenario", "as": alias, "requirement": req, "title": title, "layer": "unit",
                     "given": "a=2, b=3", "when": "add", "then": "5"}, **more)

    def build(self, task, files_red, files_green):
        """red, green and submit on the task in progress; returns close's output."""
        self.commit(files_red, "red")
        self.ordexa("run", "red", expect=0)
        self.commit(files_green, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", task, expect=0)
        return self.ordexa("close", task)[1]

    def test_V04_successor_inherits_the_begin_risk(self):
        self.use("TODO")
        self.add([{"id": "R-0001", "risk": "high"}])
        self.rescope()
        self.ordexa("begin", "T-0001", expect=0)
        self.add([{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "redo"},
                  {"kind": "task", "outcome": "加法", "scenarios": ["SC-0001"], "write_scope": ["src/calc/add.py"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "take over")  # the predecessor is already withdrawn when the risk drops (the script)
        self.add([{"id": "R-0001", "risk": "normal"}])
        self.rescope()
        self.assertIn("风险: high（T-0001 开工时）", (self.root / "plan/tasks/T-0003.md").read_text("utf-8"))
        self.ordexa("begin", "T-0003", expect=0)
        out = self.build("T-0003", {"tests/test_add.py": ADD_TEST}, {"src/calc/add.py": ADD_SRC})
        self.assertIn("high risk: a begin risk inherited from T-0001", out)

    def test_V06_H3_03_another_requirement_on_the_block_is_no_successor(self):
        self.use("GREEN_OK")
        self.ordexa("submit", "T-0001", expect=0)
        self.approve(verdict="reject")
        block = self.ledger("requirement")[0]["blocks"][0]
        self.add([{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "redo"},
                  {"kind": "task", "outcome": "加法", "scenarios": ["SC-0001"], "write_scope": ["src/calc/add.py"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "redo")
        self.add([{"kind": "requirement", "as": "r", "priority": "MUST", "blocks": [block],
                   "statement": "sub(a, b) 返回 a 与 b 的差。"}, self.scenario("@r", "两数相减", then="-1"),
                  {"kind": "task", "outcome": "减法", "scenarios": ["@s"], "write_scope": ["src/calc/sub.py"]}])
        self.rescope()
        self.assertIn("(taken over by T-0003)", self.ordexa("verify")[1], "only the real successor")
        self.ordexa("begin", "T-0004", expect=0)
        sub = "def sub(a, b):\n    return a - b\n"
        test = "from calc.sub import sub\n\n\ndef test_sub__SC_0003():\n    assert sub(2, 3) == -1\n"
        self.assertIn("DONE", self.build("T-0004", {"tests/test_sub.py": test}, {"src/calc/sub.py": sub}))

    def renamed_downgrade(self, same):
        self.use("TODO")
        self.add([{"id": "SC-0001", "env": "sandbox"}])
        self.rescope()
        self.ordexa("begin", "T-0001", expect=0)
        old = self.ledger("requirement")[0]
        rows = [self.scenario("@r" if same else "R-0001", "两数相加", env="fake"), {"id": "SC-0001", "withdrawn": True},
                {"id": "T-0001", "scenarios": ["SC-0001", "@s"], "replan": "renamed"}]
        if same:
            rows = [{"kind": "requirement", "as": "r", "priority": "MUST", "blocks": old["blocks"],
                     "statement": old["statement"]}, {"id": "R-0001", "withdrawn": True}] + rows
        self.add(rows)
        self.rescope()
        test = ADD_TEST.replace("SC_0001", "SC_0003")
        return self.build("T-0001", {"tests/test_add.py": test}, {"src/calc/add.py": ADD_SRC})

    def test_V05_downgrade_under_a_renamed_requirement(self):
        for same in (True, False):
            self.assertIn("downgrade: SC-0003 env sandbox -> fake (from SC-0001)", self.renamed_downgrade(same), same)

    def hold(self, task="T-0001", quote="先停一下"):
        self.add([{"kind": "decision", "class": "process", "task": task, "hold": True, "channel": "chat",
                   "text": "pause", "quote": quote}])

    def test_V01_N05_the_held_work_is_frozen(self):
        old = None
        for mode in ("retarget", "split", "duplicate", "readd"):
            self.use("TODO")
            old = self.ledger("requirement")[0]
            self.hold()
            new = {"kind": "task", "outcome": "加法 2", "scenarios": ["@s"], "write_scope": ["src/calc/add.py"]}
            rows = {"retarget": [{"id": "SC-0001", "requirement": "R-0002"}, self.scenario("R-0001", "两数相加"), new],
                    "split": [{"kind": "requirement", "as": "r", "priority": "MUST", "blocks": old["blocks"],
                               "statement": old["statement"]}, self.scenario("@r", "两数相加"), new],
                    "duplicate": [self.scenario("R-0001", "两数相加"), new],
                    "readd": [{"id": "SC-0001", "withdrawn": True}, self.scenario("R-0001", "两数相加"), new]}[mode]
            out = self.add(rows, expect=1)[1]
            self.assertIn("the same work as T-0001 holds on HOLD by D-0001 (“先停一下”): wait for the release, or "
                          "give the scenario to T-0001", out, mode)
            if mode in ("retarget", "readd"):
                self.assertIn("SC-0001 is held by T-0001 on HOLD by D-0001", out, mode)
            self.assertIn(self.follow(out), ("ok", "wait"), mode)

    def test_V02_H3_02_a_task_that_already_shared_the_requirement_goes_on(self):
        self.use("TODO")
        self.add([self.scenario("R-0001", "零加零", given="a=0, b=0", then="0"),
                  {"kind": "task", "outcome": "零", "scenarios": ["@s"], "write_scope": ["src/calc/zero.py"]}])
        self.rescope()
        self.hold()
        self.add([self.scenario("R-0001", "零加一", given="a=0, b=1", then="1"),
                  {"id": "T-0003", "scenarios": ["SC-0003", "@s"]}])
        self.rescope()
        self.assertNotIn("D-0001", (self.root / "plan/tasks/T-0003.md").read_text("utf-8"), "no spreading")
        text = self.ordexa("next")[1]
        self.assertIn("Begin T-0003", text)
        self.assertEqual(self.follow(text), "ok")

    # C. Smaller fixes

    def test_P2_top_level_del_is_a_change_not_a_crash(self):
        for mode, extra in (("del", "_tmp = 1\ndel _tmp\n"), ("nodel", "")):
            base = "from calc.add import add\n\n" + extra + "\n\ndef test_adds__SC_0001():\n    assert add(2, 3) == 5\n"
            more = base + "\n\ndef test_adds_zero():\n    assert add(0, 0) == 0\n"
            out = self.rework({"tests/test_add.py": base}, {"tests/test_add.py": more})
            self.assertNotIn("Traceback", " ".join(out), mode)
            self.assertEqual(out, [], mode)
        self.assertTrue(self.rework({"tests/test_add.py": ADD_TEST}, {"tests/test_add.py": ADD_TEST + "del add\n"}))

    def test_P3_separators_and_sentence_periods_are_no_cut(self):
        self.use("TODO")
        rows = ["A room holds at most 10.", "R9: 10 people can book one room.", "A booking lasts 1.5 hours.",
                "C9：3 天内退款。"]
        self.write("PRD.md", (self.root / "PRD.md").read_text("utf-8") + "".join("- MUST " + r + "\n" for r in rows))
        self.ordexa("intake", "add", "PRD.md", "--kind", "prd", expect=0)
        block = {r: next(b["id"] for b in self.blocks() if r in b["text"]) for r in rows}
        said = ["A room holds at most 10.", "10 people can book one room.", "A booking lasts 1.5 hours.", "3 天内退款。"]
        self.add([{"kind": "requirement", "priority": "MUST", "blocks": [block[r]], "statement": t}
                  for r, t in zip(rows, said)])
        out = self.ordexa("verify")[1]
        for n in (3, 4, 5, 6):
            self.assertNotIn("R-000{} statement: rewritten".format(n), out)

    def test_P4_main_block_is_no_change(self):
        main = "import unittest\n" + ADD_TEST + "\n\nif __name__ == \"__main__\":\n    unittest.main()\n"
        self.assertEqual(self.rework({"tests/test_add.py": ADD_TEST}, {"tests/test_add.py": main}), [])

    def test_P5_partly_answered_assumption_stays_in_the_list(self):
        self.use("TODO")
        self.add([{"kind": "open", "on": ["R-0001"], "text": "负数？"},
                  {"kind": "open", "on": ["R-0001"], "text": "小数？"},
                  {"kind": "assumption", "covers": ["Q-0001", "Q-0002"], "text": "照常相加"}])
        self.rescope()
        self.add([{"kind": "decision", "closes": "Q-0001", "channel": "chat", "text": "负数照常", "quote": "照常"}])
        self.rescope()
        page = (self.root / "plan/SCOPE.md").read_text("utf-8")
        self.assertIn("A-0001", page.split("## 假设（确认本页即确认这些假设）")[1].split("## ")[0])
        q2 = next(x for x in page.splitlines() if x.startswith("- Q-0002"))
        self.assertNotIn("已由", page.split(q2)[1].split("\n- ")[0])

    def test_H3_04_add_from_a_missing_file(self):
        self.use("TODO")
        code, out = self.ordexa("add", "--from", "nosuch.jsonl")
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", out)
        self.assertIn("I03 nosuch.jsonl - no such batch file", out)


if __name__ == "__main__":
    unittest.main()
