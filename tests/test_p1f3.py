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


if __name__ == "__main__":
    unittest.main()
