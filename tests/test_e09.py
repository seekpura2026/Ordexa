"""E09 and the ASSERTION class (D-05, A7): what counts as a test's own failing assertion."""
import unittest

from state_support import StateCase

STUB = "def add(a, b):\n    return 0\n"


class E09Tests(StateCase):

    def red_with(self, test, src=STUB, extra=None):
        """Commit a stub before begin (allowed), then the test, and run red."""
        self.use("TODO")
        self.commit({"src/calc/add.py": src}, "stub")
        self.ordexa("begin", "T-0001", expect=0)
        files = {"tests/test_add.py": test}
        files.update(extra or {})
        self.commit(files, "red")
        return self.ordexa("run", "red")

    def test_E09_unittest_assert_is_assertion(self):
        code, out = self.red_with("import unittest\nfrom calc.add import add\n\n\nclass TestAdd(unittest.TestCase):\n"
                                  "    def test_adds__SC_0001(self):\n        self.assertEqual(add(2, 3), 5)\n")
        self.assertEqual(code, 0, out)
        self.assertIn("SC_0001 failed 0/1 passed ASSERTION", out)

    def test_E09_helper_assert_is_assertion(self):
        code, out = self.red_with("from calc.add import add\nfrom tests.helpers import assert_sum\n\n\n"
                                  "def test_adds__SC_0001():\n    assert_sum(add(2, 3), 5)\n",
                                  extra={"tests/__init__.py": "",
                                         "tests/helpers.py": "def assert_sum(got, want):\n    assert got == want\n"})
        self.assertEqual(code, 0, out)
        self.assertIn("ASSERTION", out)

    def test_E09_assertion_library_frames_are_skipped(self):
        code, out = self.red_with("from unittest import TestCase\nfrom calc.add import add\n\nCHECK = TestCase()\n\n\n"
                                  "def test_adds__SC_0001():\n    CHECK.assertEqual(add(2, 3), 5)\n")
        self.assertEqual(code, 0, out)
        self.assertIn("ASSERTION", out)

    def test_E09_assertion_error_raised_in_src_is_error(self):
        code, out = self.red_with("from calc.add import add\n\n\ndef test_adds__SC_0001():\n"
                                  "    assert add(2, 3) == 5\n",
                                  src="def add(a, b):\n    assert False, 'not yet'\n")
        self.assertEqual(code, 1, out)
        self.assertIn("E09 tests/test_add.py::test_adds__SC_0001 - failed with ERROR", out)

    def test_E09_pytest_raises_not_raised_in_an_existing_module(self):
        code, out = self.red_with("import pytest\nfrom calc.add import add\n\n\ndef test_adds__SC_0001():\n"
                                  "    with pytest.raises(TypeError):\n        add('a', 1)\n")
        self.assertEqual(code, 0, out)
        self.assertIn("SC_0001 failed 0/1 passed ASSERTION", out)

    def test_E09_no_own_assertion_is_refused(self):
        code, out = self.red_with("from calc.add import add\n\n\ndef test_adds__SC_0001():\n    add(2, 3)\n")
        self.assertEqual(code, 1, out)
        self.assertIn("test body has no assert", out)


if __name__ == "__main__":
    unittest.main()
