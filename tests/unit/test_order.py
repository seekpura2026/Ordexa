"""整条顺序：用小项目从第一条 red 走到完成。"""
import unittest

import context  # noqa: F401
from support import Case, git


class Order(Case):
    def test_whole_way(self):
        self.build(exam=False)
        self.assertIn("ordexa.py exam", self.ordexa("next"))
        self.ordexa("exam")
        self.assertIn("ordexa.py red T-01", self.ordexa("next"))
        self.first_start()
        self.assertEqual(git(self.root, "tag").split(), ["S-0"])
        self.card_two()
        self.assertIn("ordexa.py close U-02", self.passed("U-02"))
        self.ordexa("close", "U-02")
        self.assertIn("ordexa.py verify", self.ordexa("close", "S-1"))
        self.assertIn("ordexa.py rehearse", self.ordexa("verify"))
        self.assertIn("ordexa.py audit", self.ordexa("rehearse"))
        self.ordexa("audit")
        request = (self.root / "construction/audit/1/REQUEST.md").read_text(encoding="utf-8")
        self.assertIn("依次对照 `package/sources/`（负责人的原话）、`package/spec.md`、`package/acceptance.json`", request)
        self.answer()
        self.assertIn("全部完成", self.ordexa("audit"))
        self.assertEqual(git(self.root, "status", "--porcelain"), "")
        subjects = git(self.root, "log", "--format=%s", "--reverse")
        self.assertLess(subjects.index("T-02 red"), subjects.index("T-02 green"))


if __name__ == "__main__":
    unittest.main()
