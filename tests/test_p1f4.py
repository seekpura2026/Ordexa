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


if __name__ == "__main__":
    unittest.main()
