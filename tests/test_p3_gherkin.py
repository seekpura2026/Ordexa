"""P3-final1 Gherkin .feature test-spec importer (docs/design/P3-importers.md §13); offline only."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

from support import REPO, ProjectCase

sys.path.insert(0, str(REPO))
from ordexa import importers, intake, secrets, verify  # noqa: E402
from ordexa.errors import OrdexaError  # noqa: E402

SECRET = "AKIA" + "ABCDEFGHIJKLMNOP"

SAMPLE = """﻿# login feature
Feature: Login
  Feature description line
  Rule: access
  Background:
    Given a background step exists
  @smoke @R1
  Scenario: R1 User logs in
    Given a user
    When the user logs in
    Then a session exists
    \"\"\"
    doc line one
    doc line two
    \"\"\"
    | field | value |
    | user  | alice |
  @R2
  Scenario Outline: Template with <x>
    Given <x>
    When <x> is used
    Then <x> works
    Examples:
      | x |
      | 1 |
      | 2 |
"""


def error_of(rel, text):
    try:
        importers.parse(rel, text, "t")
    except OrdexaError as exc:
        return exc.findings[0]
    raise AssertionError("expected I02 for " + repr(text))


class GherkinParser(unittest.TestCase):

    def test_scenarios_tags_background_rule_outline_examples_docstring_tables(self):
        headings, blocks = importers.parse("login.feature", SAMPLE, "login")
        self.assertEqual(len(headings), 1)
        head = headings[0]
        self.assertEqual((head["title"], head["trail"], head["line"], head["level"]),
                         ("Login", ["Login"], 2, 1))
        self.assertEqual(head["heading"], intake.hash8("testspec\nLogin"))
        self.assertEqual(len(blocks), 2)
        first, second = blocks
        self.assertEqual(first["heading"], head["heading"])
        self.assertEqual((first["kind"], first["line"], first["end"]), ("paragraph", 7, 17))
        self.assertEqual(first["ident"], "R1")
        self.assertEqual(first["ident_kind"], "scenario")
        self.assertEqual(first["fields"][0], ["title", "R1 User logs in"])
        self.assertIn(["tags", "@smoke @R1"], first["fields"])
        self.assertIn(["rule", "access"], first["fields"])
        steps = dict(first["fields"])["steps"]
        self.assertIn("Given a user", steps)
        self.assertIn("Then a session exists", steps)
        self.assertIn("@smoke @R1", first["text"])
        self.assertIn("Scenario: R1 User logs in", first["text"])
        self.assertIn("doc line two", first["text"])
        self.assertIn("| user  | alice |", first["text"])
        self.assertNotIn("background step", first["text"])
        self.assertNotIn("Scenario Outline", first["text"])
        self.assertEqual(second["ident"], "R2")
        self.assertIn("Scenario Outline: Template with <x>", second["text"])
        self.assertIn("Examples:", second["text"])
        self.assertIn("| 1 |", second["text"])
        self.assertIn("| 2 |", second["text"])
        self.assertIn("@R2", second["text"])
        self.assertEqual(second["end"], 26)
        for block in blocks:
            self.assertRegex(block["id"], r"^login#[0-9a-f]{8}@[0-9a-f]{8}$")
            self.assertEqual(intake.texts(block)[4], block["ident"])
            self.assertEqual(verify._units(block)[0], "title: " + dict(block["fields"])["title"])

    def test_ident_from_title_tag_and_leading_token(self):
        text = """Feature: IDs
  Scenario: R4：员工可以预订
    Given x
  Scenario: Plain title
    Given x
  @T-9 @other
  Scenario: Second title
    Given x
  Scenario: R5 Plain leading token
    Given x
  Example: SC-0001
    Given x
"""
        _, blocks = importers.parse("ids.feature", text, "t")
        self.assertEqual([b.get("ident") for b in blocks], ["R4", None, "T-9", "R5", "SC-0001"])

    def test_example_alias_scenario_template_and_scenarios_keyword(self):
        text = """Feature: Aliases
  Example: R1 Short scenario
    Given x
  Scenario Template: R2 Outline <v>
    Given <v>
    Scenarios:
      | v |
      | a |
"""
        _, blocks = importers.parse("a.feature", text, "t")
        self.assertEqual([b["ident"] for b in blocks], ["R1", "R2"])
        self.assertIn("Scenarios:", blocks[1]["text"])

    def test_multiple_features_and_empty_feature_ignored(self):
        text = """Feature: First
  Scenario: R1 One
    Given x
Feature: Empty
Feature: Second
  Scenario: R2 Two
    Given y
"""
        headings, blocks = importers.parse("m.feature", text, "t")
        self.assertEqual([h["title"] for h in headings], ["First", "Second"])
        self.assertEqual([b["ident"] for b in blocks], ["R1", "R2"])
        self.assertNotEqual(headings[0]["heading"], headings[1]["heading"])

    def test_stable_ids_move_rename_and_edit_anchor(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old = root / "docs" / "a.feature"
            old.parent.mkdir(parents=True)
            old.write_text(SAMPLE, encoding="utf-8")
            first = intake.register(root, old, "spec", "login")
            self.assertEqual((first["blocks"], first["new"], first["changed"]), (2, 2, 0))
            record = json.loads((root / ".ordexa" / "sources" / "login.json").read_text("utf-8"))
            ids = {b["ident"]: b["id"] for b in record["blocks"]}
            # moving/renaming the file under the same alias keeps every block ID (feature title uses no path)
            moved = old.rename(root / "docs" / "renamed.feature")
            done = intake.register(root, moved, "spec", "login")
            self.assertEqual((done["new"], done["changed"]), (0, 0))
            moved_record = json.loads((root / ".ordexa" / "sources" / "login.json").read_text("utf-8"))
            self.assertEqual({b["ident"]: b["id"] for b in moved_record["blocks"]}, ids)
            self.assertEqual(moved_record["path"], "docs/renamed.feature")
            # editing the first scenario keeps its ident and anchors the changed block by ID
            edited = SAMPLE.replace("Then a session exists", "Then a fresh session exists")
            moved.write_text(edited, encoding="utf-8")
            done = intake.register(root, moved, "spec", "login")
            self.assertEqual((done["new"], done["changed"], done["anchored"], done["lost"]), (1, 1, 1, 0))
            new_record = json.loads((root / ".ordexa" / "sources" / "login.json").read_text("utf-8"))
            new_ids = {b["ident"]: b["id"] for b in new_record["blocks"]}
            self.assertEqual(new_ids["R2"], ids["R2"])
            self.assertNotEqual(new_ids["R1"], ids["R1"])
            changed = next(c for c in new_record["changed"] if c.get("ident") == "R1")
            self.assertEqual((changed["how"], changed["successor"]), ("id R1", new_ids["R1"]))

    def test_secret_redaction_in_text_fields_and_ident(self):
        text = ("Feature: %s feature\n"
                "  Scenario: R1 %s title\n"
                "    Given step with %s and a|b\n"
                "    \"\"\"\n"
                "    doc with %s\n"
                "    \"\"\"\n"
                "  @%s\n"
                "  Scenario: second\n"
                "    Given %s\n" % ((SECRET,) * 6))
        headings, blocks = importers.parse("secret.feature", text, "t")
        dumped = json.dumps({"headings": headings, "blocks": blocks}, ensure_ascii=False)
        self.assertNotIn(SECRET, dumped)
        self.assertEqual(secrets.find(dumped), [])
        self.assertIn("<redacted>", dumped)
        self.assertEqual(blocks[0]["ident"], "R1")
        self.assertIn("a\\|b", dict(blocks[0]["fields"])["steps"])

    def test_bad_inputs_are_i02_with_line(self):
        cases = [
            ("", "source is empty", None),
            ("  \n", "source is empty", None),
            ("# only comments\n", "no Feature found", "line 1"),
            ("Feature: X\n", "no Scenario found", "line 1"),
            ("Feature:\n  Scenario: S\n    Given x\n", "Feature needs a name", "line 1"),
            ("Feature: X\n  Scenario:\n    Given x\n", "Scenario needs a name", "line 2"),
            ("Feature: X\n  Scenario: S\n    Given x\n    Examples:\n      | x |\n", None, None),
            ("Given x\n", "step before Feature", "line 1"),
            ("Feature: X\n  Given x\n  Scenario: S\n    Given y\n", "step before Scenario", "line 2"),
            ("Scenario: S\n  Given x\n", "Scenario before Feature", "line 1"),
            ("Rule: R\n", "Rule before Feature", "line 1"),
            ("Background:\n", "Background before Feature", "line 1"),
            ('Feature: X\n  Scenario: S\n    Given x\n    """\n    text\n', "unclosed docstring", "line 4"),
            ('Feature: X\n  Scenario: S\n    """\n    x\n    """\n', "docstring must follow a step", "line 3"),
            ("Feature: X\n  Scenario S\n    Given x\n", None, None),
            ("Feature: X\n  Scenario: S\n    Given x\n    oops\n", "unexpected line in Scenario", "line 4"),
            ("Feature: X\n  Scenario Outline: S\n    Given <x>\n", "no Examples block", "line 2"),
            ("Feature: X\n  Scenario: S\n    Given x\n    Examples:\n      | x |\n",
             "Examples is only valid inside a Scenario Outline", "line 4"),
            ("Feature: X\n  Scenario Outline: S\n    Given <x>\n    Examples:\n      | x |\n"
             "      | 1 |\n    Examples:\n      | x |\n      | 2 |\n", "duplicate Examples block", "line 7"),
            ("Feature: X\n  Scenario Outline: S\n    Given <x>\n    Examples:\n",
             "Examples block needs a header row", "line 4"),
            ("Feature: X\n  Scenario Outline: S\n    Given <x>\n    Examples:\n      | x |\n      | 1 | 2 |\n",
             "Examples table row has 2 cells; expected 1", "line 6"),
            ("Feature: X\n  Scenario: S\n    | a | b |\n", "table must follow a step", "line 3"),
            ("Feature: X\n  | a |\n  Scenario: S\n    Given x\n", "table before Scenario", "line 2"),
            ("Feature: X\n  Scenario: S\n    Given x\n    | a | b\n", "malformed table row", "line 4"),
            ("Feature: X\n  @tag\n", "tag line is not followed", "line 2"),
            ("Feature: X\n  Scenario: S\n    @tag\n    Given x\n", "tag line must precede", "line 3"),
        ]
        for text, fragment, line in cases:
            if fragment is None:
                if text.startswith("Feature: X\n  Scenario: S\n    Given x\n    Examples:"):
                    # single docs without Scenario Outline still fail somewhere: handled below as Examples error
                    continue
                # Scenario without colon is a free-form Feature description until no Scenario is found
                with self.assertRaises(OrdexaError) as cm:
                    importers.parse("t.feature", text, "t")
                self.assertEqual(cm.exception.findings[0].code, "I02")
                continue
            finding = error_of("t.feature", text)
            self.assertEqual(finding.code, "I02", text)
            self.assertEqual(finding.location, "t.feature")
            self.assertIn(fragment, finding.message, text)
            if line:
                self.assertIn(line, finding.message, text)
        # Examples in a plain Scenario is an error (line 4), not the Examples-in-outline case above
        finding = error_of("t.feature", "Feature: X\n  Scenario: S\n    Given x\n    Examples:\n      | x |\n")
        self.assertIn("Examples is only valid inside a Scenario Outline", finding.message)

    def test_detect_and_supported(self):
        self.assertEqual(importers.detect("a.feature"), "testspec")
        self.assertEqual(importers.detect("a.FEATURE"), "testspec")
        self.assertIn(".feature", importers.SUPPORTED)
        headings, blocks = importers.parse("a.feature", SAMPLE, "alias")
        self.assertEqual((len(headings), len(blocks)), (1, 2))
        with self.assertRaises(OrdexaError) as cm:
            importers.detect("a.gql")
        self.assertEqual(cm.exception.findings[0].code, "I02")
        self.assertIn(".feature", cm.exception.findings[0].message)


class GherkinFlow(ProjectCase):
    """Real CLI smoke: init -> intake add .feature -> blocks -> verify/E05 -> re-register -> bad files."""

    def setUp(self):
        super().setUp()
        self.ordexa("init", expect=0)

    def source(self, alias):
        return json.loads((self.root / ".ordexa" / "sources" / (alias + ".json")).read_text("utf-8"))

    def test_intake_blocks_coverage_e05_exclusion_and_reregistration(self):
        self.write("docs/login.feature", SAMPLE)
        out = self.ordexa("intake", "add", "docs/login.feature", "--kind", "spec", expect=0)[1]
        self.assertIn("Registered docs/login.feature as 'login': 2 blocks (2 new, 0 changed)", out)
        source = self.source("login")
        heading = "login#" + source["headings"][0]["heading"]
        listing = self.ordexa("intake", "blocks", expect=0)[1]
        self.assertIn("[{}] Login (line 2)".format(heading), listing)
        self.assertIn("docs/login.feature:7", listing)
        self.assertIn("R1 User logs in", listing)
        self.assertIn("docs/login.feature:18", listing)
        self.assertIn("Template with <x>", listing)
        verify_out = self.ordexa("verify", expect=1)[1]
        self.assertIn("E05 docs/login.feature:7", verify_out)
        self.assertIn("E05 docs/login.feature:18", verify_out)
        ids = {b["ident"]: b["id"] for b in source["blocks"]}
        self.add([
            {"kind": "requirement", "as": "r1", "priority": "MUST", "statement": "title: R1 User logs in",
             "blocks": [ids["R1"]]},
            {"kind": "scenario", "requirement": "@r1", "title": "login", "layer": "unit"},
            {"kind": "exclusion", "block": ids["R2"], "reason": "outline examples checked separately"},
        ])
        out = self.ordexa("verify", expect=0)[1]
        self.assertNotIn("E05", out)
        self.assertEqual(self.ordexa("intake", "blocks", "--uncovered", expect=0)[1].strip(), "")
        self.ordexa("plan", "--scope", expect=0)
        scope = (self.root / "plan" / "SCOPE.md").read_text("utf-8")
        self.assertIn("覆盖：共 2 个块：需求引用 1，外部引用 0，待定问题引用 0，排除 1，未覆盖 0。", scope)
        self.assertIn("outline examples checked separately", scope)

        changed = SAMPLE.replace("Then a session exists", "Then a fresh session exists")
        self.write("docs/login.feature", changed)
        out = self.ordexa("intake", "add", "docs/login.feature", "--kind", "spec", expect=0)[1]
        self.assertIn("2 blocks (1 new, 1 changed: 1 anchored, 0 moved, 0 without anchor)", out)
        new_source = self.source("login")
        new_ids = {b["ident"]: b["id"] for b in new_source["blocks"]}
        self.assertEqual(new_ids["R2"], ids["R2"])
        self.assertNotEqual(new_ids["R1"], ids["R1"])
        changed_record = next(c for c in new_source["changed"] if c.get("ident") == "R1")
        self.assertEqual((changed_record["how"], changed_record["successor"]), ("id R1", new_ids["R1"]))

    def test_bad_feature_is_i02_and_never_writes_or_changes_registry(self):
        self.write("docs/good.feature", SAMPLE)
        self.ordexa("intake", "add", "docs/good.feature", "--kind", "spec", expect=0)
        registry = self.root / ".ordexa" / "sources" / "good.json"
        before = registry.read_bytes()
        bad_cases = [
            ("docs/bad.feature", "Feature: Empty\n", "no Scenario found"),
            ("docs/bad.feature", "Scenario: Nope\n  Given x\n", "Scenario before Feature"),
            ("docs/bad.feature", 'Feature: X\n  Scenario: S\n    Given x\n    """\n', "unclosed docstring"),
        ]
        for rel, text, fragment in bad_cases:
            self.write(rel, text)
            code, out = self.ordexa("intake", "add", rel, "--kind", "spec")
            self.assertEqual(code, 1, out)
            self.assertIn("I02", out)
            self.assertIn(fragment, out)
            self.assertFalse((self.root / ".ordexa" / "sources" / "bad.json").exists())
            self.assertEqual((self.root / rel).read_text("utf-8"), text)
        self.write("docs/good.feature", "Feature: Broken\n")
        code, out = self.ordexa("intake", "add", "docs/good.feature", "--kind", "spec")
        self.assertEqual(code, 1, out)
        self.assertIn("I02", out)
        self.assertEqual(registry.read_bytes(), before)

    def test_registry_redacts_secrets(self):
        self.write("docs/secret.feature",
                   "Feature: Secret\n  Scenario: R1 token %s\n    Given %s\n" % (SECRET, SECRET))
        self.ordexa("intake", "add", "docs/secret.feature", "--kind", "spec", expect=0)
        raw = (self.root / ".ordexa" / "sources" / "secret.json").read_text("utf-8")
        self.assertNotIn(SECRET, raw)
        self.assertEqual(secrets.find(raw), [])
        self.assertIn("<redacted>", raw)


if __name__ == "__main__":
    unittest.main()
