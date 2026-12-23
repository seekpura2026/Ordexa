"""P3 ODS importer tests (docs/design/P3-importers.md §14): stdlib-built spreadsheets, no third-party library."""
import hashlib
import io
import json
import sys
import unittest
import zipfile
from xml.sax.saxutils import escape as xesc

from support import REPO, ProjectCase

sys.path.insert(0, str(REPO))
from ordexa import importers, intake, secrets, verify  # noqa: E402
from ordexa.errors import OrdexaError  # noqa: E402

SECRET = "AKIA" + "ABCDEFGHIJKLMNOP"
NS = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
      'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
      'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"')


def cell(content=None, attr="", raw=None):
    """One table-cell: str/list content becomes text:p paragraph(s); raw is inner XML."""
    if raw is not None:
        inner = raw
    elif isinstance(content, (list, tuple)):
        inner = "".join("<text:p>{}</text:p>".format(xesc(part)) for part in content)
    elif content is not None:
        inner = "<text:p>{}</text:p>".format(xesc(content))
    else:
        inner = ""
    return "<table:table-cell{}>{}</table:table-cell>".format((" " + attr) if attr else "", inner)


def covered(rep=None):
    attr = ' table:number-columns-repeated="{}"'.format(rep) if rep is not None else ""
    return "<table:covered-table-cell{}/>".format(attr)


def row(cells, rep=None, attr=""):
    parts = [attr]
    if rep is not None:
        parts.append('table:number-rows-repeated="{}"'.format(rep))
    attrs = " ".join(part for part in parts if part)
    inner = cells if isinstance(cells, str) else "".join(cells)
    return "<table:table-row{}>{}</table:table-row>".format((" " + attrs) if attrs else "", inner)


def table(name, rows, attr=""):
    parts = ['table:name="{}"'.format(xesc(name)) if name is not None else "", attr]
    attrs = " ".join(part for part in parts if part)
    inner = rows if isinstance(rows, str) else "".join(rows)
    return "<table:table{}>{}</table:table>".format((" " + attrs) if attrs else "", inner)


def content_xml(inner):
    return ('<?xml version="1.0" encoding="UTF-8"?><office:document-content {}><office:body>'
            '<office:spreadsheet>{}</office:spreadsheet></office:body></office:document-content>').format(NS, inner)


def raw_zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, value in entries.items():
            archive.writestr(name, value if isinstance(value, bytes) else value.encode("utf-8"))
    return buf.getvalue()


def make_ods(inner="", extra=None, content=None):
    entries = {"content.xml": content if content is not None else content_xml(inner)}
    entries.update(extra or {})
    return raw_zip(entries)


def encrypt_marker(data):
    raw = bytearray(data)
    for marker, offsets in ((b"PK\x03\x04", (6, 7)), (b"PK\x01\x02", (8, 9))):
        pos = 0
        while True:
            pos = raw.find(marker, pos)
            if pos < 0:
                break
            raw[pos + offsets[0]] |= 1
            raw[pos + offsets[1]] = 0
            pos += 4
    return bytes(raw)


def error_of(data, rel="t.ods"):
    with unittest.TestCase().assertRaises(OrdexaError) as cm:
        importers.parse(rel, data, "t")
    return cm.exception.findings[0]


class OdsParser(unittest.TestCase):

    def test_multi_sheet_values_types_rich_text_paragraphs_and_blocks(self):
        rich = '<text:p>Al<text:span>ice</text:span></text:p>'
        users = table("Users", [
            row([cell("id"), cell("name"), cell("score"), cell("active"), cell("date"), cell("note"),
                 cell("formula"), cell("percent"), cell("price")]),
            row([cell("T-1"),
                 cell(None, 'office:value-type="string"', raw=rich),
                 cell(None, 'office:value-type="float" office:value="3.50"', raw="<text:p>3.51</text:p>"),
                 cell("TRUE", 'office:value-type="boolean" office:boolean-value="true"'),
                 cell("02/01/2026", 'office:value-type="date" office:date-value="2026-01-02"'),
                 cell(["first", "second"]),
                 cell(None, 'table:formula="of:=1+1" office:value-type="string" '
                            'office:string-value="computed"'),
                 cell("50%", 'office:value-type="percentage" office:value="0.5"'),
                 cell("$12.30", 'office:value-type="currency" office:value="12.30"')]),
            row([cell("")]),
            row([cell("T-2"), cell("Bob"), cell(""), cell(None, 'office:value-type="boolean" '
                                                                'office:boolean-value="false"'),
                 cell(None, 'office:value-type="time" office:time-value="PT12H30M00S"'),
                 covered(), cell(""), cell(""), cell("")]),
        ])
        hidden = table("Hidden", [
            row([cell("id"), cell("value")]),
            row([cell("H-1"), cell("hidden ok")]),
        ], 'table:display="false"')
        headings, blocks = importers.parse("t.ods", make_ods(users + hidden), "t")
        self.assertEqual([h["title"] for h in headings], ["Users", "Hidden"])
        self.assertEqual([h["trail"] for h in headings], [["Users"], ["Hidden"]])
        self.assertEqual([h["heading"] for h in headings],
                         [intake.hash8("ods\nUsers"), intake.hash8("ods\nHidden")])
        self.assertEqual(len(blocks), 3)
        first, second, third = blocks
        self.assertEqual(first["fields"], [
            ["id", "T-1"], ["name", "Alice"], ["score", "3.50"], ["active", "true"],
            ["date", "2026-01-02"], ["note", "first\\nsecond"], ["formula", "computed"],
            ["percent", "0.5"], ["price", "12.30"]])
        self.assertEqual(first["text"], "id: T-1 | name: Alice | score: 3.50 | active: true | "
                                        "date: 2026-01-02 | note: first\\nsecond | formula: computed | "
                                        "percent: 0.5 | price: 12.30")
        self.assertEqual(second["fields"], [
            ["id", "T-2"], ["name", "Bob"], ["score", ""], ["active", "false"],
            ["date", "PT12H30M00S"], ["note", ""], ["formula", ""], ["percent", ""], ["price", ""]])
        self.assertEqual(third["fields"], [["id", "H-1"], ["value", "hidden ok"]])
        self.assertEqual([(b["line"], b["end"]) for b in blocks], [(2, 2), (4, 4), (2, 2)])
        self.assertEqual([b["kind"] for b in blocks], ["row", "row", "row"])
        self.assertEqual([b["ident"] for b in blocks], ["T-1", "T-2", "H-1"])
        self.assertTrue(all(b["keycol"] == 0 for b in blocks))
        self.assertEqual([b["title"] for b in blocks], ["Users", "Users", "Hidden"])
        self.assertTrue(all(b["id"].startswith("t#") and "@" in b["id"] for b in blocks))
        self.assertEqual(verify._units(first)[:5], ["id: T-1", "name: Alice", "score: 3.50", "active: true",
                                                    "date: 2026-01-02"])
        self.assertIn("note:first\\nsecond", intake.texts(first)[0])
        self.assertEqual(intake.texts(first)[0],
                         "id:T-1|name:Alice|score:3.50|active:true|date:2026-01-02|"
                         "note:first\\nsecond|formula:computed|percent:0.5|price:12.30")

    def test_legacy_float_value_and_numeric_formula_cache(self):
        data = make_ods(table("Legacy", [
            row([cell("id"), cell("value"), cell("formula")]),
            row([cell("L-1"), cell(None, 'office:value-type="float" office:float-value="1.25"'),
                 cell(None, 'table:formula="of:=2+2" office:value-type="float" office:value="4"')]),
        ]))
        _, blocks = importers.parse("t.ods", data, "t")
        self.assertEqual(blocks[0]["fields"],
                         [["id", "L-1"], ["value", "1.25"], ["formula", "4"]])

    def test_repeated_rows_columns_covered_sparse_and_whitespace(self):
        grid = table("Grid", [
            row([cell("id"), cell("a"), cell("b")]),
            row([cell("T-1")] + [covered(2)]),
            row([cell("T-2"), cell("same", 'table:number-columns-repeated="2"')]),
            row([cell("T-3"), cell("x"), cell(" ")]),
            row([cell("T-4"), cell("wide", 'table:number-columns-repeated="2"')], "2"),
            row([], "1048576"),
        ])
        _, blocks = importers.parse("t.ods", make_ods(grid), "t")
        self.assertEqual(len(blocks), 5)
        self.assertEqual([b["fields"] for b in blocks], [
            [["id", "T-1"], ["a", ""], ["b", ""]],
            [["id", "T-2"], ["a", "same"], ["b", "same"]],
            [["id", "T-3"], ["a", "x"], ["b", " "]],
            [["id", "T-4"], ["a", "wide"], ["b", "wide"]],
            [["id", "T-4"], ["a", "wide"], ["b", "wide"]],
        ])
        self.assertEqual([(b["line"], b["end"]) for b in blocks], [(2, 2), (3, 3), (4, 4), (5, 5), (6, 6)])
        self.assertEqual([b["ident"] for b in blocks], ["T-1", "T-2", "T-3", "T-4", "T-4"])
        self.assertEqual(len({b["id"] for b in blocks}), 5)

    def test_identity_rownum_leading_redaction_and_escaping(self):
        special = cell(["a|b\\c", "\t" + SECRET])
        listing = table("List " + SECRET, [
            row([cell("No."), cell("标题"), cell("备注")]),
            row([cell("1"), cell("R4：员工可以预订"), cell(SECRET)]),
            row([cell("2"), cell("MUST R5：员工可以取消"), special]),
        ])
        rules = table("Rules", [
            row([cell("规则"), cell("说明")]),
            row([cell("R4：员工可以预订"), cell("first")]),
            row([cell("MUST R5：员工可以取消"), cell("second")]),
        ])
        headings, blocks = importers.parse("t.ods", make_ods(listing + rules), "t")
        self.assertEqual(headings[0]["title"], "List <redacted>")
        self.assertEqual(headings[0]["trail"], ["List <redacted>"])
        self.assertEqual(headings[0]["heading"], intake.hash8("ods\nList " + SECRET))
        self.assertEqual(blocks[0]["ident"], "1")
        self.assertEqual(blocks[0]["keycol"], 0)
        self.assertTrue(blocks[0]["rownum"])
        self.assertEqual(blocks[0]["fields"][2], ["备注", "<redacted>"])
        self.assertEqual(blocks[1]["fields"][2][1], "a\\|b\\\\c\\n\\t<redacted>")
        rule_blocks = blocks[2:]
        self.assertEqual([b["ident"] for b in rule_blocks], ["R4", "R5"])
        self.assertNotIn("keycol", rule_blocks[0])
        self.assertNotIn("rownum", rule_blocks[0])
        dumped = json.dumps({"headings": headings, "blocks": blocks}, ensure_ascii=False)
        self.assertNotIn(SECRET, dumped)
        self.assertEqual(secrets.find(dumped), [])

    def test_header_and_value_errors(self):
        valid_tail = row([cell("1"), cell("x")])
        cases = [
            (make_ods(table("S", [])), "sheet 'S' is empty"),
            (make_ods(table("S", [row([cell("  "), cell("")])])), "sheet 'S' is empty"),
            (make_ods(table("S", [row([cell("id"), cell("name")])])), "has a header row but no data rows"),
            (make_ods(table("S", [row([cell("id"), cell(""), cell("name")]), valid_tail])),
             "header row 1 column B has an empty header name (column 2)"),
            (make_ods(table("S", [row([cell("id"), cell("id")]), valid_tail])),
             "header has duplicate column name 'id' (columns A and B; columns 1 and 2)"),
            (make_ods(table("S", [row([cell("id"), cell("name")]),
                                  row([cell("T-1"), cell("x"), cell("extra")])])),
             "row 2 has a value in column C (column 3) beyond the header (columns A..B)"),
            (make_ods(table("", [row([cell("id")]), valid_tail])), "sheet with an empty name"),
            (make_ods(table("S", [row([cell("id")]), row([cell("1")])]) +
                      table("S", [row([cell("id")]), row([cell("1")])])),
             "duplicate sheet name 'S'"),
            (make_ods(""), "workbook has no sheets"),
            (make_ods(content='<office:document-content {}><office:body/></office:document-content>'.format(NS)),
             "has no office:spreadsheet"),
            (make_ods(content="<not-xml"), "not valid XML"),
        ]
        for data, fragment in cases:
            finding = error_of(data)
            self.assertEqual(finding.code, "I02")
            self.assertEqual(finding.location, "t.ods")
            self.assertIn(fragment, finding.message, fragment)
        with self.assertRaises(OrdexaError) as cm:
            importers.parse("t.ods", "text not bytes", "t")
        self.assertIn("must be read as binary", cm.exception.findings[0].message)

    def test_bad_zip_content_doctype_paths_encryption_and_limits(self):
        self.assertIn("not a valid ODS spreadsheet", error_of(b"not a zip").message)
        self.assertIn("missing content.xml", error_of(raw_zip({"dummy.txt": "x"})).message)
        self.assertIn("DOCTYPE/ENTITY", error_of(make_ods(content='<!DOCTYPE x [<!ENTITY y "z">]>'
                                                           '<office:document-content/>')).message)
        good = make_ods(table("S", [row([cell("id")]), row([cell("1")])]))
        for bad in ("../evil.txt", "/evil.txt"):
            self.assertIn("path traversal or absolute path", error_of(make_ods("", extra={bad: "x"})).message)
        self.assertIn("encrypted ZIP entries are not supported", error_of(encrypt_marker(good)).message)
        self.assertIn("ODS file too large", error_of(b"\0" * (32 * 1024 * 1024 + 1)).message)
        big = make_ods("", extra={"big.bin": b"0" * (16 * 1024 * 1024 + 1)})
        self.assertIn("is too large", error_of(big).message)
        many = make_ods("", extra={"x/{}.bin".format(i): "x" for i in range(512)})
        self.assertIn("entries; the limit is 512", error_of(many).message)
        for raw, fragment in (("0", "invalid row repetition"), ("1048577", "invalid row repetition"),
                              ("x", "invalid row repetition")):
            data = make_ods(table("S", [row([cell("id")]), row([cell("1")], raw)]))
            self.assertIn(fragment, error_of(data).message)
        bad_col = make_ods(table("S", [row([cell("id"), cell("v")]),
                                       row([cell("1"), cell("x", 'table:number-columns-repeated="1048577"')])]))
        self.assertIn("invalid column repetition", error_of(bad_col).message)
        out_col = make_ods(table("S", [row([cell("id"), cell("x")]),
                                        row([cell("1"), cell("w", 'table:number-columns-repeated="17000"')])]))
        self.assertIn("out of range", error_of(out_col).message)
        many_rows = make_ods(table("S", [row([cell("id")]), row([cell("1")], "100001")]))
        self.assertIn("exceeds limits", error_of(many_rows).message)
        names = [cell("id")] + [cell("c{}".format(i)) for i in range(1, 1025)]
        wide = table("S", [row(names), row([cell("id"),
                                            cell("x", 'table:number-columns-repeated="1024"')], "500")])
        self.assertIn("exceeds limits", error_of(make_ods(wide)).message)

    def test_detect_supported_and_unsupported(self):
        self.assertEqual(importers.detect("a.ods"), "ods")
        self.assertEqual(importers.detect("a.ODS"), "ods")
        self.assertEqual(importers.detect("a.html"), "html")
        self.assertEqual(importers.detect("a.HTM"), "html")
        self.assertEqual(importers.detect("a.xls"), "xls")
        for ext in (".ods", ".html", ".htm", ".xls"):
            self.assertIn(ext, importers.SUPPORTED)
        for name in ("a.xlsm", "a.txt", "README"):
            with self.assertRaises(OrdexaError) as cm:
                importers.detect(name)
            finding = cm.exception.findings[0]
            self.assertEqual(finding.code, "I02")
            self.assertIn("unsupported source format", finding.message)
            self.assertIn(".ods", finding.message)
        with self.assertRaises(OrdexaError):
            importers.parse("t.ods", "text not bytes", "t")


class OdsFlow(ProjectCase):

    def setUp(self):
        super().setUp()
        self.ordexa("init", expect=0)

    def write_bytes(self, rel, data):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def source(self, alias):
        return json.loads((self.root / ".ordexa" / "sources" / (alias + ".json")).read_text("utf-8"))

    def workbook(self, note="ok"):
        users = table("Users", [
            row([cell("id"), cell("name")]),
            row([cell("T-1"), cell("Alice")]),
            row([cell("T-2"), cell(note)]),
        ])
        notes = table("Notes", [
            row([cell("id"), cell("name")]),
            row([cell("N-1"), cell(["a|b\\c"])]),
        ])
        return make_ods(users + notes)

    def test_register_blocks_anchor_move_drift_and_bad_files(self):
        data = self.workbook()
        self.write_bytes("docs/sla.ods", data)
        out = self.ordexa("intake", "add", "docs/sla.ods", "--kind", "prd", expect=0)[1]
        self.assertIn("Registered docs/sla.ods as 'sla': 3 blocks (3 new, 0 changed)", out)
        record = self.source("sla")
        self.assertEqual(record["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual([h["title"] for h in record["headings"]], ["Users", "Notes"])
        self.assertTrue(all(b["kind"] == "row" and b["fields"] for b in record["blocks"]))
        listing = self.ordexa("intake", "blocks", "--source", "sla", expect=0)[1]
        self.assertIn("] Users (line 1)", listing)
        self.assertIn("] Notes (line 1)", listing)
        self.assertIn("docs/sla.ods:2  id: T-1 | name: Alice", listing)
        self.assertIn("docs/sla.ods:2  id: N-1 | name: a\\|b\\\\c", listing)
        self.assertNotIn("E14", self.ordexa("verify", expect=1)[1])
        self.assertEqual(intake.source_drift(self.root, intake.load_sources(self.root)), [])
        ids = {b["ident"]: b["id"] for b in record["blocks"] if b.get("ident")}
        changed_data = self.workbook("edited")
        self.write_bytes("docs/sla.ods", changed_data)
        drifts = intake.source_drift(self.root, intake.load_sources(self.root))
        self.assertEqual(drifts, [("docs/sla.ods", "changed since intake")])
        out = self.ordexa("intake", "add", "docs/sla.ods", "--kind", "prd", expect=0)[1]
        self.assertIn("1 changed: 1 anchored", out)
        updated = self.source("sla")
        new_ids = {b["ident"]: b["id"] for b in updated["blocks"] if b.get("ident")}
        self.assertEqual(new_ids["T-1"], ids["T-1"])
        self.assertNotEqual(new_ids["T-2"], ids["T-2"])
        change = next(c for c in updated["changed"] if c.get("ident") == "T-2")
        self.assertEqual((change["how"], change["successor"]), ("id T-2", new_ids["T-2"]))
        self.assertEqual(intake.source_drift(self.root, intake.load_sources(self.root)), [])
        (self.root / "docs" / "sla.ods").unlink()
        self.write_bytes("docs/moved.ods", changed_data)
        out = self.ordexa("intake", "add", "docs/moved.ods", "--kind", "prd", "--as", "sla", expect=0)[1]
        self.assertIn("3 blocks (0 new, 0 changed)", out)
        self.assertEqual({b["id"] for b in self.source("sla")["blocks"]},
                         {b["id"] for b in updated["blocks"]})
        registry = self.root / ".ordexa" / "sources" / "sla.json"
        before = registry.read_bytes()
        self.write_bytes("docs/moved.ods", b"definitely not a zip")
        code, out = self.ordexa("intake", "add", "docs/moved.ods", "--kind", "prd", "--as", "sla")
        self.assertEqual(code, 1, out)
        self.assertIn("I02", out)
        self.assertIn("not a valid ODS spreadsheet", out)
        self.assertEqual(registry.read_bytes(), before)
        self.write_bytes("docs/bad.ods", make_ods(table("Bad", [row([cell("id")])])))
        code, out = self.ordexa("intake", "add", "docs/bad.ods", "--kind", "prd")
        self.assertEqual(code, 1, out)
        self.assertIn("header row but no data rows", out)
        self.assertEqual(sorted(p.name for p in (self.root / ".ordexa" / "sources").glob("*.json")),
                         ["sla.json"])

    def test_secret_redaction_in_registry_and_display(self):
        data = make_ods(table("S " + SECRET, [
            row([cell("id"), cell("token " + SECRET)]),
            row([cell("T-1"), cell(SECRET)]),
        ]))
        self.write_bytes("docs/secret.ods", data)
        self.ordexa("intake", "add", "docs/secret.ods", "--kind", "prd", expect=0)
        raw = (self.root / ".ordexa" / "sources" / "secret.json").read_text("utf-8")
        self.assertNotIn(SECRET, raw)
        self.assertIn("<redacted>", raw)
        listing = self.ordexa("intake", "blocks", "--source", "secret", expect=0)[1]
        self.assertNotIn(SECRET, listing)
        self.assertIn("<redacted>", listing)


if __name__ == "__main__":
    unittest.main()
