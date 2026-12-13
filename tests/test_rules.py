"""One negative and one positive end-to-end test per P1a block rule (E01-E06, E14, E15)."""
import json
import unittest

from support import ProjectCase


class RuleTests(ProjectCase):

    def test_E01_negative(self):
        self.start()
        code, out = self.add([{"kind": "scenario", "requirement": "R-0099", "title": "x"}], expect=1)
        self.assertIn("E01 ordexa.batch.jsonl:1", out)
        self.assertIn("help: ordexa help E01", out)
        code, out = self.add([{"kind": "scenario", "requirement": "@nope", "title": "x"}], expect=1)
        self.assertIn("E01 ordexa.batch.jsonl:1 - alias @nope", out)
        code, out = self.add([{"kind": "requirement", "statement": "s", "priority": "MUST",
                               "blocks": ["prd#9@deadbeef"]}], expect=1)
        self.assertIn("unknown block prd#9@deadbeef", out)
        self.assertFalse((self.root / ".ordexa" / "ledger" / "project").exists(), "a failed batch writes nothing")

    def test_E01_positive(self):
        self.start()
        block = self.blocks()[3]["id"]
        self.add([{"kind": "requirement", "as": "r", "statement": "s", "priority": "MUST", "blocks": [block]},
                  {"kind": "scenario", "requirement": "@r", "title": "x", "layer": "unit"}])
        self.assertEqual(self.ledger("scenario")[0]["requirement"], "R-0001")
        code, out = self.ordexa("verify", "--quick", expect=0)
        self.assertNotIn("E01", out)

    def test_E02_negative(self):
        self.start()
        self.add([{"kind": "requirement", "as": "r", "statement": "s", "priority": "MUST"},
                  {"kind": "scenario", "requirement": "@r", "title": "x", "layer": "unit"}])
        path = self.root / ".ordexa" / "ledger" / "project" / "scenario.jsonl"
        row = json.loads(path.read_text(encoding="utf-8"))
        row["id"] = "SC-0002"
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")
        code, out = self.ordexa("verify", "--quick", expect=1)
        self.assertIn("E02 .ordexa/ledger/project/scenario.jsonl:2 - duplicate scenario token SC_0001", out)
        code, out = self.add([{"kind": "requirement", "as": "a", "statement": "s", "priority": "MUST"},
                              {"kind": "requirement", "as": "a", "statement": "t", "priority": "MUST"}], expect=1)
        self.assertIn("E02 ordexa.batch.jsonl:2", out)

    def test_E02_positive(self):
        self.start()
        self.add([{"kind": "requirement", "as": "r", "statement": "s", "priority": "MUST"},
                  {"kind": "scenario", "requirement": "@r", "title": "x", "layer": "unit"},
                  {"kind": "scenario", "requirement": "@r", "title": "y", "layer": "unit"}])
        tokens = [row["token"] for row in self.ledger("scenario")]
        self.assertEqual(tokens, ["SC_0001", "SC_0002"])
        self.assertNotIn("E02", self.ordexa("verify", "--quick")[1])

    def test_E03_negative(self):
        self.start()
        self.add([{"kind": "task", "as": "a", "outcome": "a", "write_scope": ["src/a/"]},
                  {"kind": "task", "as": "b", "outcome": "b", "write_scope": ["src/b/"], "depends_on": ["@a"]}])
        code, out = self.add([{"kind": "task", "id": "T-0001", "depends_on": ["T-0002"]}], expect=1)
        self.assertIn("E03", out)
        self.assertIn("T-0001 -> T-0002 -> T-0001", out)

    def test_E03_positive(self):
        self.start()
        self.add([{"kind": "task", "as": "a", "outcome": "a", "write_scope": ["src/a/"]},
                  {"kind": "task", "outcome": "b", "write_scope": ["src/b/"], "depends_on": ["@a"]},
                  {"kind": "task", "outcome": "c", "write_scope": ["src/c/"], "depends_on": ["@a"]}])
        self.assertNotIn("E03", self.ordexa("verify", "--quick")[1])

    def test_E04_negative(self):
        self.meeting_scoped()
        rows = self.fixture("meeting_tasks.jsonl")
        rows[1] = rows[1].replace('"SC-0003",', '"SC-0003","SC-0001",')
        self.add(rows[:-1])
        code, out = self.ordexa("plan", expect=1)
        self.assertIn("E04", out)
        self.assertIn("SC-0001 belongs to several tasks: T-0001, T-0002", out)
        self.assertIn("SC-0011 belongs to no task", out)

    def test_E04_positive(self):
        self.meeting_planned()
        code, out = self.ordexa("verify", expect=0)
        self.assertNotIn("E04", out)

    def test_E05_negative(self):
        self.start()
        code, out = self.ordexa("verify", expect=1)
        self.assertIn("E05 docs/PRD.md:4 - prd#f4b669c5@", out)
        self.assertIn("公司 3 个办公区", out)
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("Cover the source: 21 block(s)", self.ordexa("next")[1], "coverage comes before review")
        code, out = self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "ok",
                                expect=1)
        self.assertIn("E05", out)

    def test_E05_positive(self):
        self.start()
        self.add(self.fixture("meeting_scope.jsonl"))
        code, out = self.ordexa("verify", expect=0)
        self.assertNotIn("E05 ", out)
        self.ordexa("plan", "--scope", expect=0)
        scope = (self.root / "plan" / "SCOPE.md").read_text("utf-8")
        self.assertIn("覆盖：共 21 个块：需求引用 15，外部引用引用 0，待定问题引用 0，排除 6，未覆盖 0。", scope)

    def test_E06_negative(self):
        self.small_covered()
        self.add([{"kind": "requirement", "id": "R-0002", "priority": "MUST", "deferred": None}])
        code, out = self.ordexa("verify", "--quick", expect=1)
        self.assertIn("MUST requirement R-0002 has no scenario", out)

    def test_E06_positive(self):
        self.small_covered()
        code, out = self.ordexa("verify", expect=0)
        self.assertNotIn("E06", out)
        self.ordexa("plan", "--scope", expect=0)
        self.assertIn("R-0002 (SHOULD)：Users can tag notes.；理由：not in the first release",
                      (self.root / "plan" / "SCOPE.md").read_text("utf-8"))

    def test_E14_negative(self):
        self.meeting_planned()
        self.add([{"kind": "requirement", "id": "R-0011", "statement": "Employees see their bookings"}])
        code, out = self.ordexa("plan", "--check", expect=1)
        self.assertIn("E14 plan/SCOPE.md - view is out of date", out)
        self.assertIn("E14 plan/tasks/T-0004.md", out)
        prd = self.root / "docs" / "PRD.md"
        prd.write_text(prd.read_text("utf-8") + "\n- MUST R13: new\n", encoding="utf-8")
        code, out = self.ordexa("plan", "--check", expect=1)
        self.assertIn("E14 docs/PRD.md - source changed since intake", out)

    def test_E14_positive(self):
        self.meeting_planned()
        self.ordexa("plan", "--check", expect=0)
        card = self.root / "plan" / "tasks" / "T-0001.md"
        card.write_text(card.read_text("utf-8") + "edit\n", encoding="utf-8")
        self.ordexa("plan", "--check", expect=1)
        self.ordexa("plan", expect=0)
        self.ordexa("plan", "--check", expect=0)

    def test_E15_negative(self):
        self.small_covered()
        code, out = self.add([{"kind": "open", "id": "Q-0001", "status": "closed"}], expect=1)
        self.assertIn("E15 ordexa.batch.jsonl:1 - Q-0001 is marked closed without a decision", out)

    def test_E15_positive(self):
        self.small_covered()
        self.add([{"kind": "decision", "closes": "Q-0001", "channel": "chat", "text": "no sync in v1",
                   "quote": "No sync for now"},
                  {"kind": "open", "id": "Q-0001", "status": "closed"}])
        self.assertNotIn("E15", self.ordexa("verify")[1])


if __name__ == "__main__":
    unittest.main()
