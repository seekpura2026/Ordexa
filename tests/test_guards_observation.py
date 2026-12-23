"""P3-final1 guard-negative observation O12 (non-blocking) and its rule/help entries."""
import json
import sys
import unittest
from pathlib import Path

from support import REPO, ProjectCase

sys.path.insert(0, str(REPO))


class GuardObservation(ProjectCase):

    def setUp(self):
        super().setUp()
        self.ordexa("init", expect=0)
        self.write("docs/PRD.md", "# Rules\n\n## 1. Access rules\n\n- MUST R1: access rule source.\n")
        self.ordexa("intake", "add", "docs/PRD.md", "--kind", "prd", expect=0)
        source = json.loads((self.root / ".ordexa" / "sources" / "prd.json").read_text("utf-8"))
        self.block = source["blocks"][0]["id"]
        self.add([{"kind": "exclusion", "block": self.block, "reason": "fixture source block"}])

    def add_req(self, statement, negatives=(False,), priority="MUST", deferred=None, extra=()):
        row = {"kind": "requirement", "as": "r", "priority": priority, "statement": statement}
        if deferred is not None:
            row["deferred"] = deferred
        rows = [row]
        for index, negative in enumerate(negatives):
            sc = {"kind": "scenario", "requirement": "@r", "title": "scenario " + str(index), "layer": "unit"}
            if negative:
                sc["negative"] = True
            rows.append(sc)
        return self.add(rows + list(extra))

    def o12_lines(self, out):
        return [line for line in out.splitlines() if line.startswith("O12 ")]

    def test_O12_guard_negative_observation(self):
        self.add_req("仅管理员可删除记录", negatives=(False, False))
        code, out = self.ordexa("verify", expect=0)
        lines = self.o12_lines(out)
        self.assertEqual(len(lines), 1, out)
        self.assertIn("R-0001", lines[0])
        self.assertIn("guard negative", lines[0])
        self.assertIn("建议为权限/拒绝路径补负例场景", lines[0])
        self.assertIn("Observations (not blocking):", out)
        self.assertIn("0 blocking finding(s).", out)
        rules = json.loads((REPO / "rules.json").read_text("utf-8"))["rules"]
        by_id = {r["id"]: r for r in rules}
        self.assertEqual(by_id["O12"]["level"], "observe")
        self.assertEqual(sum(1 for r in rules if r["level"] == "block"), 23)
        self.assertIn("O12", {r["id"] for r in json.loads(
            (REPO / "docs" / "rules.p1.json").read_text("utf-8"))["rules"]})
        helped = self.ordexa("help", "O12", expect=0)[1]
        self.assertIn("O12 (observe", helped)
        self.assertIn("Permission wording without a guard negative scenario", helped)
        self.assertIn("negative: true", helped)

    def test_no_warning_with_negative_scenario(self):
        self.add_req("Only administrators may delete records", negatives=(False, True))
        code, out = self.ordexa("verify", expect=0)
        self.assertNotIn("O12", out)

    def test_no_warning_for_ordinary_requirement(self):
        self.add_req("用户可以创建自己的笔记", negatives=(False,))
        code, out = self.ordexa("verify", expect=0)
        self.assertNotIn("O12", out)

    def test_no_warning_without_scenarios(self):
        self.add_req("仅管理员可删除记录", negatives=())
        code, out = self.ordexa("verify", expect=1)
        self.assertIn("E06", out)
        self.assertNotIn("O12", out)

    def test_no_warning_when_deferred(self):
        self.add_req("仅管理员可删除记录", negatives=(), priority="SHOULD", deferred="not in this release")
        code, out = self.ordexa("verify", expect=0)
        self.assertNotIn("O12", out)

    def test_no_warning_when_withdrawn(self):
        self.add_req("仅管理员可删除记录", negatives=(False,))
        self.add([{"id": "R-0001", "withdrawn": True}, {"id": "SC-0001", "withdrawn": True}])
        code, out = self.ordexa("verify", expect=0)
        self.assertNotIn("O12", out)

    def test_english_keywords_trigger_once_per_requirement(self):
        statements = [
            "Only authorized users may delete records",
            "Permission is required to edit records",
            "Access is forbidden for guests",
            "Requests are denied for guests",
            "Unauthorized users cannot view records",
            "The access control list applies to records",
            "The admin role may delete records",
        ]
        rows = []
        for index, statement in enumerate(statements, 1):
            alias = "r{}".format(index)
            rows.append({"kind": "requirement", "as": alias, "priority": "MUST", "statement": statement})
            rows.append({"kind": "scenario", "requirement": "@" + alias, "title": "s" + str(index),
                         "layer": "unit"})
        self.add(rows)
        code, out = self.ordexa("verify", expect=0)
        lines = self.o12_lines(out)
        self.assertEqual(len(lines), 7, out)
        found = sorted(line.split()[1].rsplit(":", 1)[0] for line in lines)
        self.assertEqual(len(set(found)), 1)
        for number in range(1, 8):
            self.assertEqual(sum(1 for line in lines if " - R-{:04d}:".format(number) in line), 1, out)


if __name__ == "__main__":
    unittest.main()
