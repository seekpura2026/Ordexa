"""P1f-3 regressions: the adversary's N-ids, the honest tester's H2-ids and the organizer's O-ids (PLAN v4.5).
Each test is the finding's script on the calc fixture (T-0001 add, T-0002 div high-risk after T-0001), with the
script's control case where it had one."""
import unittest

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
        star = {"tests/helpers.py": "def add(a, b):\n    return 5\n", "tests/test_add.py": ADD_TEST + "from helpers import *\n"}
        self.assertTrue(self.red_after_green(star), "N02: a star import")
        pure = {"N10 try": "try:\n    import numpy\nexcept ImportError:\n    numpy = None\n",
                "N10 typing": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from os import PathLike\n",
                "O4 tuple": "LOW, HIGH = 1, 2\n", "a global of a new name": "\n\ndef _c():\n    global SEEN\n    SEEN = 1\n"}
        for name, extra in pure.items():
            self.assertEqual(self.red_after_green({"tests/test_add.py": ADD_TEST + extra}), [], name)

    def test_N02_F20_N03_new_test_side_file_is_judged_statement_by_statement(self):
        patch = "import calc.add\n\ncalc.add.LIMIT = 10\n"
        self.assertIn("test-support added: tests/conftest.py", self.red_after_green({"tests/conftest.py": patch}))
        plain = "import pytest\n\n\n@pytest.fixture\ndef two():\n    return 2\n"
        self.assertEqual(self.red_after_green({"tests/conftest.py": plain}), [], "control: a new plain fixture")


if __name__ == "__main__":
    unittest.main()
