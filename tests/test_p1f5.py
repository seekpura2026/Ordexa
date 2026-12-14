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


if __name__ == "__main__":
    unittest.main()
