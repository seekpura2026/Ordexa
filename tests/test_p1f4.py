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
        self.assertIn("fixture override: tol in tests/calc/conftest.py", self.progress()[-1]["test_change"])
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


if __name__ == "__main__":
    unittest.main()
