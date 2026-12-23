"""P3 HTML table importer tests (docs/design/P3-importers.md §15): stdlib HTMLParser, no third-party library."""
import hashlib
import json
import sys
import unittest

from support import REPO, ProjectCase

sys.path.insert(0, str(REPO))
from ordexa import importers, intake, secrets, verify  # noqa: E402
from ordexa.errors import OrdexaError  # noqa: E402

SECRET = "AKIA" + "ABCDEFGHIJKLMNOP"


def error_of(text, rel="t.html"):
    with unittest.TestCase().assertRaises(OrdexaError) as cm:
        importers.parse(rel, text, "t")
    return cm.exception.findings[0]


class HtmlParserTests(unittest.TestCase):

    def test_single_table_entities_ignored_sections_and_source_lines(self):
        text = (
            "<!doctype html>\n"
            "<html><body>\n"
            "<p>Ignore &amp; this</p>\n"
            "<script>var x = '<table><tr><td>bad</td></tr></table>';</script>\n"
            "<style>.x{}</style><template><table><tr><td>hidden</td></tr></table></template>\n"
            "<noscript><td>no</td></noscript>\n"
            "<table>\n"
            "  <caption>Users &amp; Roles</caption>\n"
            "  <THEAD><TR><TH>ID</TH><TH>Name</TH><TH>Note</TH></TR></THEAD>\n"
            "  <tbody>\n"
            "    <tr><td>T-1</td><td>Alice &amp; Bob</td><td>&#65;&lt;B&gt; &#x21;</td></tr>\n"
            "    <tr><td>T-2</td><td>Ca<script>x</script>rl</td><td>a&#160;b</td></tr>\n"
            "  </tbody>\n"
            "</table>\n"
            "</body></html>\n")
        headings, blocks = importers.parse("t.html", text, "t")
        self.assertEqual(headings, [{"heading": intake.hash8("html\nUsers & Roles"),
                                     "trail": ["Users & Roles"], "title": "Users & Roles",
                                     "line": 1, "level": 1}])
        self.assertEqual(len(blocks), 2)
        first, second = blocks
        self.assertEqual(first["fields"], [
            ["ID", "T-1"], ["Name", "Alice & Bob"], ["Note", "A<B> !"]])
        self.assertEqual(first["text"], "ID: T-1 | Name: Alice & Bob | Note: A<B> !")
        self.assertEqual(second["fields"], [
            ["ID", "T-2"], ["Name", "Carl"], ["Note", "a b"]])
        self.assertEqual([(b["line"], b["end"]) for b in blocks], [(11, 11), (12, 12)])
        self.assertEqual([b["kind"] for b in blocks], ["row", "row"])
        self.assertEqual([b["ident"] for b in blocks], ["T-1", "T-2"])
        self.assertTrue(all(b["keycol"] == 0 for b in blocks))
        self.assertTrue(all(b["title"] == "Users & Roles" for b in blocks))
        self.assertEqual([h["title"] for h in headings], ["Users & Roles"])
        self.assertEqual(verify._units(first), ["ID: T-1", "Name: Alice & Bob", "Note: A<B> !"])
        self.assertEqual(intake.texts(first)[0], "ID:T-1|Name:Alice&Bob|Note:A<B>!")

    def test_multi_tables_captions_titles_ids_and_stability(self):
        text = (
            '<table><caption>Orders</caption>\n'
            '<tr><th>id</th><th>amount</th></tr>\n'
            '<tr><td>O-1</td><td>10</td></tr>\n'
            '<tr><td>O-2</td><td>20</td></tr></table>\n'
            '<table><tr><th>name</th><th>qty</th></tr>\n'
            '<tr><td>a</td><td>3</td></tr></table>\n'
            '<table><caption>Orders</caption>\n'
            '<tr><th>id</th><th>value</th></tr>\n'
            '<tr><td>X-1</td><td>z</td></tr></table>\n')
        headings, blocks = importers.parse("t.html", text, "t")
        titles = ["Orders", "table 2", "Orders (2)"]
        self.assertEqual([h["title"] for h in headings], titles)
        self.assertEqual([h["trail"] for h in headings], [[title] for title in titles])
        self.assertEqual([h["heading"] for h in headings],
                         [intake.hash8("html\n" + title) for title in titles])
        self.assertEqual(len(set(h["heading"] for h in headings)), 3)
        self.assertEqual(len(blocks), 4)
        self.assertEqual([b["title"] for b in blocks], ["Orders", "Orders", "table 2", "Orders (2)"])
        self.assertEqual([b.get("ident") for b in blocks], ["O-1", "O-2", None, "X-1"])
        self.assertEqual([b["fields"] for b in blocks], [
            [["id", "O-1"], ["amount", "10"]],
            [["id", "O-2"], ["amount", "20"]],
            [["name", "a"], ["qty", "3"]],
            [["id", "X-1"], ["value", "z"]]])
        self.assertEqual(len({b["id"] for b in blocks}), 4)
        moved_h, moved_b = importers.parse("elsewhere/renamed.html", text, "t")
        self.assertEqual([h["heading"] for h in moved_h], [h["heading"] for h in headings])
        self.assertEqual([b["id"] for b in moved_b], [b["id"] for b in blocks])
        single_h, _ = importers.parse("s.html", "<table><tr><th>id</th></tr>"
                                                "<tr><td>1</td></tr></table>", "t")
        self.assertEqual(single_h[0]["title"], "table")
        self.assertEqual(single_h[0]["heading"], intake.hash8("html\ntable"))

    def test_colspan_rowspan_missing_tolerant_whitespace_and_br(self):
        text = (
            '<table><caption>Grid</caption>\n'
            '<tr><th>id</th><th>a</th><th>b</th><th>c</th></tr>\n'
            '<tr><td>T-1</td><td COLSPAN="2">joined</td></tr>\n'
            '<tr><td>T-2</td><td rowspan="2">span</td><td> x </td><td>y</td></tr>\n'
            '<tr><td>T-3</td><td> z </td><td>w</td></tr>\n'
            '</table>\n'
            '<table><caption>Loose</caption>\n'
            '<tr><td>id</td><td>text</td></tr>\n'
            '<tr><td>T-4</td><td>line one<br>line two\n   tail</td></tr>\n'
            '<tr><td>U-1<td>1\n'
            '</table>')
        headings, blocks = importers.parse("t.html", text, "t")
        self.assertEqual([h["title"] for h in headings], ["Grid", "Loose"])
        self.assertEqual([b["fields"] for b in blocks[:3]], [
            [["id", "T-1"], ["a", "joined"], ["b", ""], ["c", ""]],
            [["id", "T-2"], ["a", "span"], ["b", "x"], ["c", "y"]],
            [["id", "T-3"], ["a", ""], ["b", "z"], ["c", "w"]]])
        self.assertEqual(blocks[0]["fields"][2], ["b", ""])
        self.assertEqual(blocks[3]["fields"], [["id", "T-4"], ["text", "line one\\nline two tail"]])
        self.assertEqual(blocks[4]["fields"], [["id", "U-1"], ["text", "1"]])
        self.assertEqual([b["line"] for b in blocks], [3, 4, 5, 9, 11])
        self.assertEqual([b["ident"] for b in blocks], ["T-1", "T-2", "T-3", "T-4", "U-1"])
        self.assertEqual([b["title"] for b in blocks],
                         ["Grid", "Grid", "Grid", "Loose", "Loose"])

    def test_captionless_multi_tables_sections_and_unclosed_eof(self):
        headings, blocks = importers.parse(
            "t.html", "<table><tr><th>id</th></tr><tr><td>A-1</td></tr></table>"
                      "<table><tr><th>id</th></tr><tr><td>B-1</td></tr></table>", "t")
        self.assertEqual([h["title"] for h in headings], ["table 1", "table 2"])
        self.assertEqual([h["heading"] for h in headings],
                         [intake.hash8("html\ntable 1"), intake.hash8("html\ntable 2")])
        self.assertEqual([b["ident"] for b in blocks], ["A-1", "B-1"])
        _, blocks = importers.parse(
            "t.html", "<table><thead><tr><th>id</th></tr></thead>"
                      "<tbody><tr><td>1</td></tr></tbody>"
                      "<tfoot><tr><td>2</td></tr></tfoot></table>", "t")
        self.assertEqual([b["fields"] for b in blocks], [[["id", "1"]], [["id", "2"]]])
        _, blocks = importers.parse(
            "u.html", "<table><tr><th>id</th><th>v</th></tr><tr><td>1</td><td>x</td>", "t")
        self.assertEqual(blocks[0]["fields"], [["id", "1"], ["v", "x"]])

    def test_header_and_value_errors_nested_and_spans(self):
        cases = [
            ("<p>no table</p>", "no <table> elements"),
            ("<table></table>", "table 'table' is empty"),
            ("<table><tr><td> </td></tr></table>", "table 'table' is empty"),
            ("<table><tr><td>id</td></tr></table>", "has a header row but no data rows"),
            ("<table><tr><td> </td></tr><tr><td>1</td></tr></table>", "has a header row but no data rows"),
            ("<table><tr><td>id</td><td></td><td>name</td></tr>"
             "<tr><td>1</td><td>2</td><td>3</td></tr></table>", "empty header name"),
            ("<table><tr><th>id</th><th>id</th></tr>"
             "<tr><td>1</td><td>2</td></tr></table>", "duplicate column name 'id'"),
            ("<table><tr><th>id</th><th>name</th></tr>"
             "<tr><td>1</td><td>x</td><td>extra</td></tr></table>", "has a value in column C (column 3) beyond"),
            ("<table><tr><td>A</td></tr><tr><td><table><tr><td>inner</td></tr></table></td></tr></table>",
             "nested table at line 1 is not supported"),
            ('<table><tr><td>id</td><td colspan="2">name</td></tr>'
             '<tr><td>1</td><td>2</td><td>3</td></tr></table>', "has a value in column C (column 3) beyond"),
            ('<table><tr><td colspan="abc">a</td></tr></table>', "invalid colspan 'abc'"),
            ('<table><tr><td colspan="0">a</td></tr></table>', "invalid colspan '0'"),
            ('<table><tr><td rowspan="1001">a</td></tr></table>', "invalid rowspan '1001'"),
            ('<table><tr><td colspan="999999">a</td></tr></table>', "invalid colspan '999999'"),
            ('<table><tr><td colspan="1000" rowspan="1000">a</td></tr></table>', "exceeds limits"),
        ]
        for text, fragment in cases:
            finding = error_of(text)
            self.assertEqual(finding.code, "I02", fragment)
            self.assertEqual(finding.location, "t.html")
            self.assertIn(fragment, finding.message, finding.message)
        with self.assertRaises(OrdexaError) as cm:
            importers.parse("t.html", b"<table><tr><td>a</td></tr></table>", "t")
        self.assertIn("must be read as UTF-8 text", cm.exception.findings[0].message)

    def test_size_limit_detect_supported_and_redaction_escaping(self):
        big = "<table><tr><th>id</th></tr><tr><td>" + "x" * (8 * 1024 * 1024) + "</td></tr></table>"
        self.assertIn("HTML file is too large", error_of(big).message)
        self.assertEqual(importers.detect("a.html"), "html")
        self.assertEqual(importers.detect("a.HTM"), "html")
        self.assertEqual(importers.detect("a.ODS"), "ods")
        for ext in (".html", ".htm", ".ods"):
            self.assertIn(ext, importers.SUPPORTED)
        for name in ("a.xls", "a.xlsm", "a.txt", "README"):
            with self.assertRaises(OrdexaError) as cm:
                importers.detect(name)
            self.assertEqual(cm.exception.findings[0].code, "I02")
            self.assertIn("unsupported source format", cm.exception.findings[0].message)
            self.assertIn(".html", cm.exception.findings[0].message)
        text = ('<table><caption>Cap ' + SECRET + '</caption>'
                '<tr><th>id</th><th>note ' + SECRET + '</th></tr>'
                '<tr><td>T-1</td><td>a|b\\c ' + SECRET + '<br>next</td></tr></table>')
        headings, blocks = importers.parse("t.html", text, "t")
        self.assertEqual(headings[0]["title"], "Cap <redacted>")
        self.assertEqual(headings[0]["heading"], intake.hash8("html\nCap " + SECRET))
        self.assertEqual(blocks[0]["fields"], [["id", "T-1"],
                                               ["note <redacted>", "a\\|b\\\\c <redacted>\\nnext"]])
        dumped = json.dumps({"headings": headings, "blocks": blocks}, ensure_ascii=False)
        self.assertNotIn(SECRET, dumped)
        self.assertEqual(secrets.find(dumped), [])


class HtmlFlow(ProjectCase):

    def setUp(self):
        super().setUp()
        self.ordexa("init", expect=0)

    def source(self, alias):
        return json.loads((self.root / ".ordexa" / "sources" / (alias + ".json")).read_text("utf-8"))

    def page(self, note="Alice"):
        return (
            "<table>\n"
            "<caption>Main</caption>\n"
            "<tr><th>id</th><th>name</th></tr>\n"
            "<tr><td>T-1</td><td>{}</td></tr>\n"
            "<tr><td>T-2</td><td>Bob</td></tr>\n"
            "</table>\n"
            "<table>\n"
            "<tr><th>id</th><th>note</th></tr>\n"
            "<tr><td>N-1</td><td>a|b\\c</td></tr>\n"
            "</table>\n").format(note)

    def test_register_blocks_e05_anchor_move_drift_and_bad_files(self):
        text = self.page()
        self.write("docs/page.html", text)
        out = self.ordexa("intake", "add", "docs/page.html", "--kind", "prd", expect=0)[1]
        self.assertIn("Registered docs/page.html as 'page': 3 blocks (3 new, 0 changed)", out)
        record = self.source("page")
        self.assertEqual(record["sha256"], hashlib.sha256(text.encode("utf-8")).hexdigest())
        self.assertEqual([h["title"] for h in record["headings"]], ["Main", "table 2"])
        self.assertTrue(all(b["kind"] == "row" and b["fields"] for b in record["blocks"]))
        listing = self.ordexa("intake", "blocks", "--source", "page", expect=0)[1]
        self.assertIn("] Main (line 1)", listing)
        self.assertIn("] table 2 (line 1)", listing)
        self.assertIn("docs/page.html:4  id: T-1 | name: Alice", listing)
        self.assertIn("docs/page.html:9  id: N-1 | note: a\\|b\\\\c", listing)
        out = self.ordexa("verify", expect=1)[1]
        self.assertIn("E05 docs/page.html:4", out)
        self.assertNotIn("E14", out)
        self.assertEqual(intake.source_drift(self.root, intake.load_sources(self.root)), [])
        ids = {b["ident"]: b["id"] for b in record["blocks"]}
        changed = self.page("Alicia")
        self.write("docs/page.html", changed)
        self.assertEqual(intake.source_drift(self.root, intake.load_sources(self.root)),
                         [("docs/page.html", "changed since intake")])
        out = self.ordexa("intake", "add", "docs/page.html", "--kind", "prd", expect=0)[1]
        self.assertIn("1 changed: 1 anchored", out)
        updated = self.source("page")
        new_ids = {b["ident"]: b["id"] for b in updated["blocks"]}
        self.assertEqual(new_ids["T-2"], ids["T-2"])
        self.assertNotEqual(new_ids["T-1"], ids["T-1"])
        change = next(c for c in updated["changed"] if c.get("ident") == "T-1")
        self.assertEqual((change["how"], change["successor"]), ("id T-1", new_ids["T-1"]))
        (self.root / "docs" / "page.html").unlink()
        self.write("docs/moved.htm", changed)
        out = self.ordexa("intake", "add", "docs/moved.htm", "--kind", "prd", "--as", "page", expect=0)[1]
        self.assertIn("3 blocks (0 new, 0 changed)", out)
        self.assertEqual({b["id"] for b in self.source("page")["blocks"]},
                         {b["id"] for b in updated["blocks"]})
        registry = self.root / ".ordexa" / "sources" / "page.json"
        before = registry.read_bytes()
        self.write("docs/moved.htm", "<table><tr><th>id</th></tr></table>")
        code, out = self.ordexa("intake", "add", "docs/moved.htm", "--kind", "prd", "--as", "page")
        self.assertEqual(code, 1, out)
        self.assertIn("I02", out)
        self.assertIn("header row but no data rows", out)
        self.assertEqual(registry.read_bytes(), before)
        (self.root / "docs" / "bad_utf8.html").write_bytes(b"<table><tr><td>\xff</td></tr></table>")
        code, out = self.ordexa("intake", "add", "docs/bad_utf8.html", "--kind", "prd")
        self.assertEqual(code, 1, out)
        self.assertIn("not UTF-8", out)
        self.write("docs/bad.html", "<p>no table</p>")
        code, out = self.ordexa("intake", "add", "docs/bad.html", "--kind", "prd")
        self.assertEqual(code, 1, out)
        self.assertIn("no <table> elements", out)
        self.assertEqual(sorted(p.name for p in (self.root / ".ordexa" / "sources").glob("*.json")),
                         ["page.json"])

    def test_secret_redaction_in_registry_and_display(self):
        text = ('<table><caption>Cap ' + SECRET + '</caption>'
                '<tr><th>id</th><th>token</th></tr>'
                '<tr><td>T-1</td><td>' + SECRET + '</td></tr></table>')
        self.write("docs/secret.html", text)
        self.ordexa("intake", "add", "docs/secret.html", "--kind", "prd", expect=0)
        raw = (self.root / ".ordexa" / "sources" / "secret.json").read_text("utf-8")
        self.assertNotIn(SECRET, raw)
        self.assertIn("<redacted>", raw)
        listing = self.ordexa("intake", "blocks", "--source", "secret", expect=0)[1]
        self.assertNotIn(SECRET, listing)
        self.assertIn("<redacted>", listing)


if __name__ == "__main__":
    unittest.main()
