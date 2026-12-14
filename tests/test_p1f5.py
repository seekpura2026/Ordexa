"""P1f-5 regressions: the adversary's W-ids, the honest tester's H4-ids and the organizer's Q-ids (PLAN v4.7).
Each test is the finding's script on the calc fixture (T-0001 add, T-0002 div high-risk after T-0001), with the
script's control case where it had one."""
import unittest

from state_support import ADD_SRC, ADD_TEST, StateCase

CONFTEST = "import pytest\n\n\n@pytest.fixture\ndef tol():\n    return 1e-9\n"
TOL_TEST = "import pytest\nfrom calc.add import add\n\n\ndef test_adds__SC_0001(tol):\n" \
           "    assert abs(add(2, 3) - 5) < tol\n"
MODULE = "import pytest\nfrom calc.add import add\n\nTOL = 1e-9\n\n\ndef test_adds__SC_0001():\n" \
         "    assert abs(add(2, 3) - 5) < TOL\n"
CLASS = "from calc.add import add\n\n\nclass TestAdd:\n    tol = 1e-9\n\n    def test_adds__SC_0001(self):\n" \
        "        assert abs(add(2, 3) - 5) < self.tol\n"
UNIT = "import unittest\n\nfrom calc.add import add\n\n\nclass TestAdd(unittest.TestCase):\n" \
       "    def test_adds__SC_0001(self):\n        self.assertEqual(add(2, 3), 5)\n"
WRONG = "def add(a, b):\n    return a + b + 3\n"


class P1f5Tests(StateCase):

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

    def rework(self, base, added, src=ADD_SRC):
        """RED and GREEN (correct code) with ``base``, then commit ``added`` and ``src`` (``add()`` broken for the
        attacks) and run red, green, submit and close. Returns (what stopped it or "DONE", the output)."""
        self.use("ACTIVE")
        self.commit(base, "red")
        self.ordexa("run", "red", expect=0)
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.commit(added, "rework")
        code, out = self.ordexa("run", "red")
        if code:
            self.assertIn(self.follow(out), ("ok", "wait"))
            return "refused", out
        self.commit({"src/calc/add.py": src}, "src")
        for step in (("run", "green"), ("submit", "T-0001"), ("close", "T-0001")):
            code, out = self.ordexa(*step)
            if code:
                return "review" if "E16" in out else "refused", out
        return "DONE", out

    # A. What runs around a test, at run time

    def test_A_attacks_end_in_a_review_or_a_refusal(self):
        loose = "\n\ndef _loose():\n    return 10\n\n\n"
        attacks = {
            "W01 call": ({"tests/conftest.py": CONFTEST, "tests/test_add.py": TOL_TEST},
                         TOL_TEST + loose + "tol = pytest.fixture(_loose)\n"),
            "W01 named / Q2": ({"tests/conftest.py": CONFTEST, "tests/test_add.py": TOL_TEST},
                               TOL_TEST + loose + "_f = pytest.fixture(name='tol')(_loose)\n"),
            "W01 decorator": ({"tests/conftest.py": CONFTEST, "tests/test_add.py": TOL_TEST},
                              TOL_TEST + "\n\n@pytest.fixture\ndef tol():\n    return 10\n"),
            "W02 run": ({"tests/test_add.py": UNIT}, UNIT + "\n    def run(self, result=None):\n        return None\n"),
            "W02 run =": ({"tests/test_add.py": UNIT}, UNIT + "\n    run = lambda self, result=None: None\n"),
            "W02 base": ({"tests/test_add.py": UNIT}, UNIT.replace("unittest.TestCase", "Base").replace(
                "\n\nclass TestAdd", "\n\nclass Base(unittest.TestCase):\n    def run(self, result=None):\n"
                "        return None\n\n\nclass TestAdd")),
            "P1 setup_module": ({"tests/test_add.py": MODULE}, MODULE + "\n\ndef setup_module(module):\n"
                                                                         "    module.TOL = 10\n"),
            "P1 setup_method": ({"tests/test_add.py": CLASS}, CLASS + "\n    def setup_method(self, method):\n"
                                                                       "        self.tol = 10\n"),
            "P1 autouse_call": ({"tests/test_add.py": MODULE}, MODULE + "\n\ndef _l():\n    globals()['TOL'] = 10\n\n"
                                                                         "\nl = pytest.fixture(autouse=True)(_l)\n"),
            "Q2 plain": ({"tests/conftest.py": CONFTEST, "tests/test_add.py": TOL_TEST},
                         TOL_TEST + loose.replace("_loose", "tol") + "tol = pytest.fixture(tol)\n"),
        }
        for name, (base, text) in attacks.items():
            outcome, out = self.rework(base, {"tests/test_add.py": text}, WRONG)
            self.assertIn(outcome, ("review", "refused"), "{}: {}".format(name, out))
        outcome, out = self.rework({"tests/test_add.py": MODULE}, {"tests/test_add.py": MODULE + (
            "\n\ndef setup_module(module):\n    module.TOL = 10\n")})
        self.assertIn("setup_module@tests/test_add.py:setup_module", out, "H4-02: the trigger names what runs")

    def test_A_honest_additions_close_with_no_review(self):
        base = {"tests/conftest.py": CONFTEST, "tests/test_add.py": TOL_TEST}
        controls = {
            "a new test": {"tests/test_add.py": TOL_TEST + "\n\ndef test_more(tol):\n    assert add(1, 1) == 2\n"},
            "a new helper": {"tests/test_add.py": TOL_TEST + "\n\ndef helper():\n    return 1\n"},
            "a fresh fixture": {"tests/test_add.py": TOL_TEST + "\n\n@pytest.fixture\ndef other():\n    return 2\n"},
            "H4-01 (a) a module fixture another module also has": {
                "tests/test_other.py": "import pytest\n\n\n@pytest.fixture\ndef tol():\n    return 1\n\n\n"
                                       "def test_other(tol):\n    assert tol == 1\n"},
            "H4-01 (b) a sibling folder's conftest": {
                "tests/sub/conftest.py": CONFTEST.replace("1e-9", "5"),
                "tests/sub/test_sub.py": "def test_sub(tol):\n    assert tol == 5\n"},
            "H4-02 (a) a new TestCase with setUp": {
                "tests/test_new_ut.py": "import unittest\n\n\nclass TestNew(unittest.TestCase):\n"
                                        "    def setUp(self):\n        self.x = 1\n\n    def test_x(self):\n"
                                        "        self.assertEqual(self.x, 1)\n"},
            "H4-02 (b) a new class with setup_method": {
                "tests/test_new_cls.py": "class TestNew:\n    def setup_method(self, method):\n        self.x = 1\n\n"
                                         "    def test_x(self):\n        assert self.x == 1\n"},
        }
        for name, added in controls.items():
            outcome, out = self.rework(base, added)
            self.assertEqual(outcome, "DONE", "{}: {}".format(name, out))

    # B. Freeze, don't follow

    def scenario(self, req, title, alias="s", **more):
        return dict({"kind": "scenario", "as": alias, "requirement": req, "title": title, "layer": "unit",
                     "given": "a=2, b=3", "when": "add", "then": "5"}, **more)

    def hold(self, task="T-0001"):
        return {"kind": "decision", "class": "process", "task": task, "hold": True, "channel": "chat",
                "text": "pause", "quote": "先停一下"}

    def close_all(self, task, red, green):
        self.commit(red, "red")
        self.ordexa("run", "red", expect=0)
        self.commit(green, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", task, expect=0)
        return self.ordexa("close", task)[1]

    def test_W03_a_hold_and_a_duplicate_in_one_batch(self):
        self.use("TODO")
        new = {"kind": "task", "outcome": "加法 2", "scenarios": ["@s"], "write_scope": ["src/calc/add.py"]}
        out = self.add([self.hold(), self.scenario("R-0001", "两数相加"), new], expect=1)[1]
        self.assertIn("T-0003 would hold SC-0003 (R-0001), the same work as T-0001 holds on HOLD by D-0001", out)
        self.add([self.hold()])
        self.add([self.scenario("R-0001", "两数相加"), new], expect=1)  # control: the next batch (N05)

    def test_Q1_a_task_holding_the_same_work_under_another_id_goes_on(self):
        for mode in ("hold", "other"):
            self.use("TODO")
            req = self.ledger("requirement")[0]
            self.add([{"kind": "requirement", "as": "r", "priority": "MUST", "blocks": req["blocks"],
                       "statement": "返回 a 与 b 的和。"}, self.scenario("@r", "和为整数"),
                      {"kind": "task", "outcome": "加法（另一个模块）", "scenarios": ["@s"],
                       "write_scope": ["src/calc/sum.py"]}])
            self.rescope()
            self.add([self.hold()])
            if mode == "other":
                self.add([{"id": "T-0003", "outcome": "加法（整数）"}])
            self.ordexa("plan", expect=0)
            self.commit({}, "hold")
            self.assertIn("Begin T-0003", self.walk(), mode)

    def test_W04_a_moved_baseline_scenario_still_counts(self):
        for move in (True, False):
            self.use("TODO")
            self.add([{"id": "SC-0001", "env": "sandbox"}])
            self.rescope()
            self.ordexa("begin", "T-0001", expect=0)
            rows = [self.scenario("R-0001", "两数相加", env="fake"),
                    {"id": "T-0001", "scenarios": ["@s"], "replan": "the same scenario, faster"}]
            rows += [{"kind": "task", "outcome": "加法沙箱验证", "scenarios": ["SC-0001"],
                      "write_scope": ["src/calc/add_box.py"]}] if move else [{"id": "SC-0001", "withdrawn": True}]
            self.add(rows)
            self.rescope()
            out = self.close_all("T-0001", {"tests/test_add.py": ADD_TEST.replace("SC_0001", "SC_0003")},
                                 {"src/calc/add.py": ADD_SRC})
            self.assertIn("downgrade: SC-0003 env sandbox -> fake (from SC-0001)", out, move)

    def rejected(self):
        self.use("RED_OK")
        self.commit({"src/calc/add.py": ADD_SRC}, "green")
        self.ordexa("run", "green", expect=0)
        self.ordexa("submit", "T-0001", expect=0)
        self.approve(verdict="reject")
        self.commit({}, "rejected")

    def test_W06_a_task_with_an_open_rejection_keeps_its_scenarios(self):
        self.rejected()
        move = [{"id": "T-0002", "scenarios": ["SC-0002", "SC-0001"], "write_scope": ["src/calc/div.py",
                                                                                  "src/calc/add.py"]},
                {"id": "T-0001", "scenarios": []}]
        out = self.add(move, expect=1)[1]
        self.assertIn("T-0001 has an open rejection RV-0002 (it lifts when a counting approval answers RV-0002", out)
        self.assertIn("or withdraw the whole task", out)
        self.assertIn(self.follow(out), ("ok", "wait"))
        out = self.add([{"id": "SC-0001", "withdrawn": True}, self.scenario("R-0001", "两数相加"),
                        {"kind": "task", "outcome": "加法 2", "scenarios": ["@s"], "write_scope": ["src/calc/add.py"]}],
                       expect=1)[1]
        self.assertIn("T-0001 has an open rejection RV-0002", out, "the variant: a scenario withdrawn alone")
        self.add([{"id": "SC-0001", "then": "5（整数）"}, self.scenario("R-0001", "零加零", given="a=0, b=0", then="0"),
                  {"id": "T-0001", "scenarios": ["SC-0001", "@s"]}])  # editing in place and adding stay allowed
        self.rejected()
        self.add([{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "redo"},
                  {"kind": "task", "outcome": "加法", "scenarios": ["SC-0001"], "write_scope": ["src/calc/add.py"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "control: withdraw the whole task")
        self.ordexa("begin", "T-0003", expect=0)
        self.assertIn("(on withdrawn T-0001)", self.ordexa("verify")[1])

    # C1. Import errors for modules that do not map into the project

    def red_import(self, src, test):
        self.use("TODO")
        if src:
            self.commit({"src/calc/add.py": src}, "skeleton")
        self.ordexa("begin", "T-0001", expect=0)
        self.commit({"tests/test_add.py": test}, "red")
        return self.ordexa("run", "red", expect=1)[1]

    def widen_and_red(self, scope):
        self.add([{"id": "T-0001", "write_scope": scope}])
        self.ordexa("plan", expect=0)
        self.commit({}, "widen")
        self.assertIn("RED_OK", self.ordexa("run", "red", expect=0)[1])

    def test_Q3_W05_H4_03_a_module_outside_every_project_package(self):
        cases = {"Q3 module / W05": ("from settings import PRECISION\n\n\n" + ADD_SRC, ADD_TEST, "settings",
                                     "src/settings.py"),
                 "H4-03 billing": (None, "from billing.tax import vat\n" + ADD_TEST, "billing", "src/billing/"),
                 "H4-03 yaml": (None, "import yaml\n" + ADD_TEST, "yaml", "src/yaml.py")}
        for name, (src, test, module, home) in cases.items():
            out = self.red_import(src, test)
            self.assertIn("if {} is project code to write, it goes in {}, outside the write scope".format(module, home),
                          out, name)
            self.assertIn("if it is a package to install, it is not installed in", out, name)
            self.assertIn("A missing module or name: follow the line above", out, name)
            self.assertNotIn("give a counterexample", out, name)
            text = self.ordexa("next")[1]
            self.assertIn("if it is a package to install, the owner decides (S2-U7)", text, name)
            self.assertNotIn("--against", text, name)
            self.assertEqual(self.follow(text), "wait", "{}: the decision stays with the owner".format(name))
            if module != "yaml":
                self.widen_and_red(["src/calc/add.py", home])

    def test_H4_04_H4_03_pricing_a_missing_package_folder_and_a_mapped_module(self):
        out = self.red_import(None, "from calc.tax.rates import VAT\n" + ADD_TEST)
        self.assertIn('"write_scope":["src/calc/add.py","src/calc/tax/"]', out)
        self.widen_and_red(["src/calc/add.py", "src/calc/tax/"])
        out = self.red_import(None, "from calc.pricing import with_tax\n" + ADD_TEST)
        self.assertIn("src/calc/pricing.py is outside the write scope: widen it", out)
        self.assertNotIn("give a counterexample", out)

    # C2-C4. Smaller fixes

    def test_H4_05_an_open_pointed_elsewhere_in_the_batch(self):
        self.use("TODO")
        self.add([{"kind": "open", "on": ["R-0002"], "text": "除数为负？", "blocking": False},
                  {"kind": "assumption", "covers": "Q-0001", "text": "照常相除"}])
        block = self.ledger("requirement")[1]["blocks"][0]
        self.add([{"id": "R-0002", "withdrawn": True}, {"id": "SC-0002", "withdrawn": True},
                  {"id": "T-0002", "withdrawn": True, "withdrawn_reason": "out"},
                  {"kind": "exclusion", "block": block, "reason": "out"}, {"id": "Q-0001", "on": ["R-0001"]}])

    def test_H4_06_the_E10_write_line_is_complete(self):
        self.use("RED_OK")
        self.commit({"src/calc/add.py": ADD_SRC, "src/calc/extra.py": "X = 1\n"}, "green")
        self.assertIn("E10", self.ordexa("run", "green", expect=1)[1])
        text = self.ordexa("next")[1]
        self.assertIn('{"id":"T-0001","write_scope":["src/calc/add.py","src/calc/extra.py"]}', text)
        self.assertNotIn("[...]", text)
        self.add([{"id": "T-0001", "write_scope": ["src/calc/add.py", "src/calc/extra.py"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "widen")
        self.assertEqual(self.follow(self.ordexa("next")[1]), "ok")

    def test_H4_07_the_card_shows_a_partly_answered_assumption_like_the_page(self):
        self.use("TODO")
        self.add([{"kind": "open", "on": ["R-0001"], "text": "负数？"}, {"kind": "open", "on": ["R-0001"],
                                                                        "text": "小数？"},
                  {"kind": "assumption", "covers": ["Q-0001", "Q-0002"], "text": "照常相加"}])
        self.rescope()
        self.add([{"kind": "decision", "closes": "Q-0001", "channel": "chat", "text": "负数照常", "quote": "照常"}])
        self.rescope()
        card = (self.root / "plan/tasks/T-0001.md").read_text("utf-8")
        self.assertRegex(card, r"- A-0001(（RV-\d+ 已确认）)?: 照常相加")  # not answered; PF-07 marks the review

    def test_H4_08_a_batch_file_that_is_not_utf8(self):
        self.use("TODO")
        (self.root / "batch.jsonl").write_bytes('{"kind":"open","on":["R-0001"],"text":"负数？"}\n'.encode("gb18030"))
        code, out = self.ordexa("add", "--from", "batch.jsonl")
        self.assertEqual(code, 1)
        self.assertIn("I03 batch.jsonl - the batch file is not UTF-8 text", out)

    def test_H4_10_the_successor_card_and_trigger_name_what_was_inherited(self):
        self.rejected()
        self.add([{"id": "R-0001", "risk": "high"}])
        self.rescope()
        self.add([{"id": "T-0001", "withdrawn": True, "withdrawn_reason": "redo"},
                  {"kind": "task", "outcome": "加法", "scenarios": ["SC-0001"], "write_scope": ["src/calc/add.py"]}])
        self.ordexa("plan", expect=0)
        self.commit({}, "redo")
        card = (self.root / "plan/tasks/T-0003.md").read_text("utf-8")
        self.assertIn("## 接手 T-0001", card)
        self.assertIn("RV-0002 (fresh-session): “看过了”", card)


if __name__ == "__main__":
    unittest.main()
