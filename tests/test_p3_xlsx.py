"""P3 XLSX importer tests (docs/design/P3-importers.md §12): stdlib-built workbooks, no third-party library."""
import hashlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape as xesc

from support import REPO, ProjectCase

sys.path.insert(0, str(REPO))
from ordexa import importers, intake, secrets, verify  # noqa: E402
from ordexa.errors import OrdexaError  # noqa: E402

SECRET = "AKIA" + "ABCDEFGHIJKLMNOP"
NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"


def t(text):
    """A shared-string run item."""
    return "<t>{}</t>".format(xesc(text))


def shared(ref, index):
    return '<c r="{}" t="s"><v>{}</v></c>'.format(ref, index)


def number(ref, raw):
    return '<c r="{}"><v>{}</v></c>'.format(ref, xesc(str(raw)))


def inline(ref, text):
    return '<c r="{}" t="inlineStr"><is><t>{}</t></is></c>'.format(ref, xesc(text))


def inline_raw(ref, inner):
    return '<c r="{}" t="inlineStr"><is>{}</is></c>'.format(ref, inner)


def formula(ref, kind, cached, expr="1+1"):
    return '<c r="{}" t="{}"><f>{}</f><v>{}</v></c>'.format(
        ref, kind, xesc(expr), xesc(str(cached)))


def boolean(ref, raw):
    return '<c r="{}" t="b"><v>{}</v></c>'.format(ref, raw)


def error(ref, value):
    return '<c r="{}" t="e"><v>{}</v></c>'.format(ref, xesc(value))


def empty(ref):
    return '<c r="{}"/>'.format(ref)


def cell(ref, value, kind=None):
    """Helper for compact fixtures: kind s (shared index), inline, n, b, e, str."""
    if kind == "s":
        return shared(ref, value)
    if kind == "inline":
        return inline(ref, value)
    if kind == "b":
        return boolean(ref, "1" if value else "0")
    if kind == "e":
        return error(ref, value)
    if kind == "str":
        return formula(ref, "str", value)
    return number(ref, value)


def sheet_xml(rows):
    if isinstance(rows, str):
        return rows
    body = "".join('<row r="{}">{}</row>'.format(no, "".join(cells)) for no, cells in rows)
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="{}"><sheetData>{}</sheetData></worksheet>'.format(NS, body))


def make_xlsx(sheets, shared_items=None, extra=None, rels_extra="", xml_override=None):
    """Build a minimal ZIP workbook. ``sheets`` is [(name, rows-or-raw-xml)]; shared_items are <si> inners."""
    entries = {}
    sheet_decls = []
    rels = []
    for index, (name, rows) in enumerate(sheets, 1):
        rid = "rId{}".format(index)
        target = "worksheets/sheet{}.xml".format(index)
        sheet_decls.append('<sheet name="{}" sheetId="{}" r:id="{}"/>'.format(xesc(name), index, rid))
        rels.append('<Relationship Id="{}" Type="{}/worksheet" Target="{}"/>'.format(rid, REL, target))
        entries["xl/" + target] = sheet_xml(rows).encode("utf-8")
    if shared_items is not None:
        rid = "rId{}".format(len(sheets) + 1)
        rels.append('<Relationship Id="{}" Type="{}/sharedStrings" Target="sharedStrings.xml"/>'.format(rid, REL))
        entries["xl/sharedStrings.xml"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<sst xmlns="{}" count="{}" uniqueCount="{}">{}</sst>'.format(
                NS, len(shared_items), len(shared_items),
                "".join("<si>{}</si>".format(item) for item in shared_items))).encode("utf-8")
    entries["xl/workbook.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="{}" xmlns:r="{}"><sheets>{}</sheets></workbook>'.format(
            NS, REL, "".join(sheet_decls))).encode("utf-8")
    entries["xl/_rels/workbook.xml.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="{}">{}{}</Relationships>'.format(PKG, "".join(rels), rels_extra)).encode("utf-8")
    entries["[Content_Types].xml"] = (
        b'<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/'
        b'package/2006/content-types"/>')
    if extra:
        for name, value in extra.items():
            entries[name] = value if isinstance(value, bytes) else value.encode("utf-8")
    for name, value in (xml_override or {}).items():
        entries[name] = value if isinstance(value, bytes) else value.encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, value in entries.items():
            archive.writestr(name, value)
    return buf.getvalue()


def error_of(data, rel="t.xlsx"):
    with unittest.TestCase().assertRaises(OrdexaError) as cm:
        importers.parse(rel, data, "t")
    return cm.exception.findings[0]


def register_xlsx(root, rel, data, kind="prd", alias=None):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return intake.register(root, path, kind, alias)


class XlsxParser(unittest.TestCase):

    def test_single_sheet_types_shared_inline_formula_bool_error_empty_and_sparse(self):
        shared_items = [t("id"), t(" name "), t("score"), t("note"), t("active"), t("formula"), t("code"),
                        t("empty"), t("T-1"), t("T-2"), "<r><t>Ali</t></r><r><t>ce</t></r>"]
        rows = [
            (1, [shared("A1", 0), shared("B1", 1), shared("C1", 2), shared("D1", 3), shared("E1", 4),
                 inline("F1", "formula"), inline("G1", "code"), inline("H1", "empty")]),
            (2, [shared("A2", 8), shared("B2", 10), number("C2", "3.50"), boolean("E2", "1"),
                 formula("F2", "str", "computed"), error("G2", "#DIV/0!"), empty("H2")]),
            (3, [shared("A3", 9), inline("B3", "Bob"), number("C3", "0"), inline("D3", "a & b < c"),
                 boolean("E3", "0"), formula("F3", "str", "other", "2+2"), error("G3", "#N/A"), inline("H3", "")]),
            (4, [empty("A4"), number("B4", " ")]),
            (5, [shared("A5", 9), inline("B5", "Cara"), number("C5", "1e3")]),
        ]
        _, blocks = importers.parse("t.xlsx", make_xlsx([("Users", rows)], shared_items), "t")
        self.assertEqual(len(blocks), 3)
        first, second, third = blocks
        self.assertEqual(first["fields"], [
            ["id", "T-1"], ["name", "Alice"], ["score", "3.50"], ["note", ""], ["active", "true"],
            ["formula", "computed"], ["code", "#DIV/0!"], ["empty", ""]])
        self.assertEqual(first["text"], "id: T-1 | name: Alice | score: 3.50 | note: | active: true | "
                                        "formula: computed | code: #DIV/0! | empty:")
        self.assertEqual(second["fields"], [
            ["id", "T-2"], ["name", "Bob"], ["score", "0"], ["note", "a & b < c"], ["active", "false"],
            ["formula", "other"], ["code", "#N/A"], ["empty", ""]])
        self.assertEqual(third["fields"][:3], [["id", "T-2"], ["name", "Cara"], ["score", "1e3"]])
        self.assertEqual(third["fields"][3:], [["note", ""], ["active", ""], ["formula", ""], ["code", ""],
                                                ["empty", ""]])
        self.assertEqual([(b["line"], b["end"]) for b in blocks], [(2, 2), (3, 3), (5, 5)])
        self.assertEqual([b["kind"] for b in blocks], ["row", "row", "row"])
        self.assertEqual([b["ident"] for b in blocks], ["T-1", "T-2", "T-2"])
        self.assertTrue(all(b["keycol"] == 0 for b in blocks))
        self.assertEqual(first["title"], "Users")
        self.assertEqual(first["trail"], ["Users"])
        self.assertEqual(verify._units(first), [
            "id: T-1", "name: Alice", "score: 3.50", "note:", "active: true", "formula: computed",
            "code: #DIV/0!", "empty:"])
        self.assertEqual(intake.texts(first)[0], "id:T-1|name:Alice|score:3.50|note:|active:true|formula:computed|"
                                                 "code:#DIV/0!|empty:")

    def test_rich_text_phonetic_runs_and_preserved_whitespace(self):
        shared_items = [
            t("id"),
            t("value"),
            "<r><t>Kan</t></r><r><t>ji</t></r><rPh sb=\"0\" eb=\"1\"><t>ignored</t></rPh>",
            '<t xml:space="preserve"> pad </t>',
        ]
        rows = [
            (1, [shared("A1", 0), shared("B1", 1)]),
            (2, [inline("A2", "K-1"),
                 inline_raw("B2", '<r><t>in</t></r><r><t>line</t></r><rPh sb="0" eb="1"><t>x</t></rPh>')]),
            (3, [inline("A3", "K-2"), shared("B3", 2)]),
            (4, [inline("A4", "K-3"), shared("B4", 3)]),
        ]
        _, blocks = importers.parse("t.xlsx", make_xlsx([("Rich", rows)], shared_items), "t")
        self.assertEqual([b["fields"][1][1] for b in blocks], ["inline", "Kanji", " pad "])
        self.assertEqual([b["ident"] for b in blocks], ["K-1", "K-2", "K-3"])

    def test_multi_sheet_headings_ids_and_move_stability(self):
        rows1 = [(1, [inline("A1", "id"), inline("B1", "name")]), (2, [inline("A2", "X1"), inline("B2", "Alice")])]
        rows2 = [(1, [inline("A1", "id"), inline("B1", "name")]), (2, [inline("A2", "X1"), inline("B2", "Alice")])]
        data = make_xlsx([("Users", rows1), ("Roles", rows2)])
        headings, blocks = importers.parse("one.xlsx", data, "t")
        self.assertEqual([h["title"] for h in headings], ["Users", "Roles"])
        self.assertEqual([h["trail"] for h in headings], [["Users"], ["Roles"]])
        self.assertNotEqual(headings[0]["heading"], headings[1]["heading"])
        self.assertEqual([b["title"] for b in blocks], ["Users", "Roles"])
        self.assertEqual([b["heading"] for b in blocks], [headings[0]["heading"], headings[1]["heading"]])
        self.assertEqual(len({b["id"] for b in blocks}), 2)
        self.assertEqual([b["ident"] for b in blocks], ["X1", "X1"])
        self.assertTrue(all(b["id"].startswith("t#") and "@" in b["id"] for b in blocks))
        moved_headings, moved_blocks = importers.parse("elsewhere/renamed.xlsx", data, "t")
        self.assertEqual([b["id"] for b in moved_blocks], [b["id"] for b in blocks])
        self.assertEqual([h["heading"] for h in moved_headings], [h["heading"] for h in headings])

    def test_header_row_rules_identity_and_rownum(self):
        data = make_xlsx([
            ("Rules", [
                (1, [inline("A1", " ")]),
                (3, [inline("A3", "rule"), inline("B3", "note")]),
                (4, [inline("A4", "R4：员工可以预订"), inline("B4", "first")]),
                (5, [inline("A5", "MUST R5：员工可以取消"), inline("B5", "second")])]),
            ("No", [
                (1, [inline("A1", " No. "), inline("B1", "title")]),
                (2, [inline("A2", "1"), inline("B2", "alpha")])])])
        headings, blocks = importers.parse("t.xlsx", data, "t")
        self.assertEqual([h["title"] for h in headings], ["Rules", "No"])
        rules = [b for b in blocks if b["title"] == "Rules"]
        self.assertEqual([b["ident"] for b in rules], ["R4", "R5"])
        self.assertNotIn("keycol", rules[0])
        self.assertEqual([(b["line"], b["end"]) for b in rules], [(4, 4), (5, 5)])
        no = blocks[-1]
        self.assertEqual(no["title"], "No")
        self.assertEqual((no["ident"], no["keycol"], no["rownum"]), ("1", 0, True))
        self.assertEqual(no["fields"][0][0], "No.")
        for block in blocks:
            self.assertEqual(block["kind"], "row")

    def test_redaction_escaping_and_secret_sheet_name(self):
        shared_items = [t("id"), t("note"), t("1"), t("2")]
        rows = [
            (1, [shared("A1", 0), inline("B1", "to|ken " + SECRET)]),
            (2, [shared("A2", 2), inline("B2", "a|b\\c\n\t" + SECRET)]),
            (3, [shared("A3", 3), inline("B3", json.dumps({"k": SECRET}, separators=(",", ":")))]),
        ]
        data = make_xlsx([("S " + SECRET, rows)], shared_items)
        headings, blocks = importers.parse("t.xlsx", data, "t")
        self.assertEqual(headings[0]["title"], "S <redacted>")
        self.assertEqual(headings[0]["trail"], ["S <redacted>"])
        self.assertEqual(blocks[0]["fields"], [["id", "1"],
                                                ["to\\|ken <redacted>", "a\\|b\\\\c\\n\\t<redacted>"]])
        self.assertEqual(blocks[1]["fields"][1][1], '{"k":"<redacted>"}')
        self.assertEqual(secrets.find(json.dumps({"headings": headings, "blocks": blocks}, ensure_ascii=False)), [])
        # a secret-shaped value redacts whole fields; identity still works from the first cell
        self.assertEqual([b["ident"] for b in blocks], ["1", "2"])
        self.assertNotIn(SECRET, json.dumps({"headings": headings, "blocks": blocks}, ensure_ascii=False))

    def test_header_and_value_errors(self):
        cases = [
            (make_xlsx([("Bad", [(1, [inline("A1", "id"), inline("C1", "name")]),
                                 (2, [inline("A2", "1"), inline("C2", "x")])])]),
             "sheet 'Bad' header row 1 column B has an empty header name (column 2)"),
            (make_xlsx([("Bad", [(1, [inline("A1", "id"), empty("B1")]),
                                 (2, [inline("A2", "1"), inline("B2", "2")])])]),
             "sheet 'Bad' header row 1 column B has an empty header name (column 2)"),
            (make_xlsx([("Bad", [(1, [inline("A1", "id"), inline("B1", "id")]),
                                 (2, [inline("A2", "1"), inline("B2", "2")])])]),
             "sheet 'Bad' header has duplicate column name 'id' (columns A and B; columns 1 and 2)"),
            (make_xlsx([("Bad", [(1, [inline("A1", "id"), inline("B1", "name")])])]),
             "sheet 'Bad' has a header row but no data rows"),
            (make_xlsx([("Bad", [(1, [inline("A1", "id"), inline("B1", "name")]),
                                 (2, [inline("A2", "1"), inline("B2", "x"), inline("D2", "extra")])])]),
             "sheet 'Bad' row 2 has a value in column D (column 4) beyond the header (columns A..B)"),
            (make_xlsx([("Empty", [(1, [empty("A1"), inline("B1", " ")])])]), "sheet 'Empty' is empty"),
            (make_xlsx([("NoHead", [(1, [empty("A1")])])]), "sheet 'NoHead' is empty"),
            (make_xlsx([]), "workbook has no worksheets"),
        ]
        for data, fragment in cases:
            finding = error_of(data)
            self.assertEqual(finding.code, "I02")
            self.assertEqual(finding.location, "t.xlsx")
            self.assertIn(fragment, finding.message)

    def test_bad_zip_doctype_paths_and_encryption(self):
        self.assertIn("not a valid XLSX workbook", error_of(b"not a zip").message)
        self.assertIn("missing xl/workbook.xml", error_of(raw_zip({"dummy.txt": "x"})).message)
        good = make_xlsx([("S", [(1, [inline("A1", "id")]), (2, [inline("A2", "1")])])])
        doctype = make_xlsx([("S", [(1, [inline("A1", "id")]), (2, [inline("A2", "1")])])],
                            xml_override={"xl/workbook.xml": '<?xml version="1.0"?>'
                                          '<!DOCTYPE workbook [<!ENTITY x "y">]><workbook xmlns="{}"><sheets/>'
                                          '</workbook>'.format(NS)})
        self.assertIn("DOCTYPE/ENTITY", error_of(doctype).message)
        entity = make_xlsx([("S", [(1, [inline("A1", "id")]), (2, [inline("A2", "1")])])],
                           xml_override={"xl/worksheets/sheet1.xml": '<?xml version="1.0"?>'
                                         '<!ENTITY x "y"><worksheet xmlns="{}"><sheetData/></worksheet>'.format(NS)})
        self.assertIn("DOCTYPE/ENTITY", error_of(entity).message)
        self.assertIn("path traversal or absolute path",
                      error_of(make_xlsx([("S", [(1, [inline("A1", "id")]), (2, [inline("A2", "1")])])],
                                         extra={"../evil.txt": "x"})).message)
        self.assertIn("path traversal or absolute path",
                      error_of(make_xlsx([("S", [(1, [inline("A1", "id")]), (2, [inline("A2", "1")])])],
                                         extra={"/evil.txt": "x"})).message)
        trav = zip_override(good, "xl/_rels/workbook.xml.rels",
                            '<?xml version="1.0"?><Relationships xmlns="{}"><Relationship Id="rId1" '
                            'Type="{}/worksheet" Target="../evil.xml"/></Relationships>'.format(PKG, REL))
        self.assertIn("uses path traversal", error_of(trav).message)
        encrypted = encrypt_marker(good)
        self.assertIn("encrypted ZIP entries are not supported", error_of(encrypted).message)

    def test_limits_and_external_parts_ignored(self):
        rows = [(1, [inline("A1", "id")]), (2, [inline("A2", "1")])]
        # entries over the 16 MiB cap (compressed small)
        big = make_xlsx([("S", rows)], extra={"big.bin": b"0" * (16 * 1024 * 1024 + 1)})
        self.assertIn("is too large", error_of(big).message)
        self.assertIn("16 MiB", error_of(big).message)
        self.assertIn("is too large", error_of(b"\0" * (32 * 1024 * 1024 + 1)).message)
        many = make_xlsx([("S", rows)], extra={"x/f{}.bin".format(i): "x" for i in range(513)})
        self.assertIn("entries; the limit is 512", error_of(many).message)
        chunk = b"0" * (13 * 1024 * 1024)
        total = make_xlsx([("S", rows)], extra={"b{}.bin".format(i): chunk for i in range(5)})
        self.assertIn("uncompressed size exceeds the limit of 64 MiB", error_of(total).message)
        # external links and unrelated parts are ignored
        ok = make_xlsx([("S", rows)], extra={"xl/externalLinks/externalLink1.xml": "<externalLink/>"},
                       rels_extra='<Relationship Id="rId99" Type="{}/externalLink" '
                                  'Target="https://example.invalid/x" TargetMode="External"/>'.format(REL))
        _, blocks = importers.parse("t.xlsx", ok, "t")
        self.assertEqual(len(blocks), 1)

    def test_detect_supported_and_unsupported(self):
        self.assertEqual(importers.detect("a.xlsx"), "xlsx")
        self.assertEqual(importers.detect("a.XLSX"), "xlsx")
        self.assertEqual(importers.detect("a.xls"), "xls")
        self.assertIn(".xlsx", importers.SUPPORTED)
        self.assertIn(".xls", importers.SUPPORTED)
        for name in ("a.xlsm", "a.txt", "README"):
            with self.assertRaises(OrdexaError) as cm:
                importers.detect(name)
            self.assertEqual(cm.exception.findings[0].code, "I02")
            self.assertIn("unsupported source format", cm.exception.findings[0].message)
            self.assertIn(".xlsx", cm.exception.findings[0].message)
        with self.assertRaises(OrdexaError):
            importers.parse("t.xlsx", "text not bytes", "t")


def raw_zip(entries):
    """A ZIP created directly from {name: text-or-bytes} (no workbook scaffolding)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, value in entries.items():
            archive.writestr(name, value if isinstance(value, bytes) else value.encode("utf-8"))
    return buf.getvalue()


def zip_override(data, name, value):
    """Rewrite one ZIP entry of ``data`` (test helper)."""
    src = zipfile.ZipFile(io.BytesIO(data))
    entries = {info.filename: src.read(info.filename) for info in src.infolist()}
    src.close()
    entries[name] = value.encode("utf-8") if isinstance(value, str) else value
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        for key, value in entries.items():
            archive.writestr(key, value)
    return buf.getvalue()


def encrypt_marker(data):
    """Set the encrypted flag bit in local and central ZIP headers (stdlib cannot write encrypted entries)."""
    raw = bytearray(data)
    pos = 0
    while True:
        pos = raw.find(b"PK\x03\x04", pos)
        if pos < 0:
            break
        raw[pos + 6] |= 1
        raw[pos + 7] = 0
        pos += 4
    pos = 0
    while True:
        pos = raw.find(b"PK\x01\x02", pos)
        if pos < 0:
            break
        raw[pos + 8] |= 1
        raw[pos + 9] = 0
        pos += 4
    return bytes(raw)


class XlsxFlow(ProjectCase):
    """Real CLI flows: register, blocks, re-registration, move, redaction, bad files leave the registry."""

    def setUp(self):
        super().setUp()
        self.ordexa("init", expect=0)

    def write_bytes(self, rel, data):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def source(self, alias):
        return json.loads((self.root / ".ordexa" / "sources" / (alias + ".json")).read_text("utf-8"))

    def workbook(self, extra_note="ok", shared_items=None):
        shared_items = shared_items or [t("id"), t("name"), t("T-1"), t("T-2"), t("Alice"), t("Bob")]
        rows = [
            (1, [shared("A1", 0), shared("B1", 1)]),
            (2, [shared("A2", 2), shared("B2", 4)]),
            (3, [shared("A3", 3), inline("B3", extra_note)]),
        ]
        return make_xlsx([("Users", rows), ("Notes", [
            (1, [shared("A1", 0), shared("B1", 1)]),
            (2, [inline("A2", "N-1"), inline("B2", "a|b\\c\n")])])], shared_items)

    def test_register_blocks_redaction_anchor_move_and_bad_files(self):
        data = self.workbook()
        self.write_bytes("docs/sla.xlsx", data)
        out = self.ordexa("intake", "add", "docs/sla.xlsx", "--kind", "prd", expect=0)[1]
        self.assertIn("Registered docs/sla.xlsx as 'sla': 3 blocks (3 new, 0 changed)", out)
        record = self.source("sla")
        self.assertEqual(record["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual([h["title"] for h in record["headings"]], ["Users", "Notes"])
        self.assertEqual(len(record["blocks"]), 3)
        self.assertTrue(all(b["kind"] == "row" and b["fields"] for b in record["blocks"]))
        ids = {b["ident"]: b["id"] for b in record["blocks"] if b.get("ident")}
        listing = self.ordexa("intake", "blocks", "--source", "sla", expect=0)[1]
        self.assertIn("] Users (line 1)", listing)
        self.assertIn("] Notes (line 1)", listing)
        self.assertIn("docs/sla.xlsx:2  id: T-1 | name: Alice", listing)
        self.assertIn("docs/sla.xlsx:2  id: N-1 | name: a\\|b\\\\c\\n", listing)
        self.assertNotIn("E14", self.ordexa("verify", expect=1)[1])
        self.assertEqual(intake.source_drift(self.root, [self.source("sla")]), [])
        # edit by ID anchors the changed row and keeps the other row's ID
        changed = self.workbook("edited")
        self.write_bytes("docs/sla.xlsx", changed)
        out = self.ordexa("intake", "add", "docs/sla.xlsx", "--kind", "prd", expect=0)[1]
        self.assertIn("1 changed: 1 anchored", out)
        updated = self.source("sla")
        new_ids = {b["ident"]: b["id"] for b in updated["blocks"] if b.get("ident")}
        self.assertEqual(new_ids["T-1"], ids["T-1"])
        self.assertNotEqual(new_ids["T-2"], ids["T-2"])
        change = next(c for c in updated["changed"] if c.get("ident") == "T-2")
        self.assertEqual((change["how"], change["successor"]), ("id T-2", new_ids["T-2"]))
        # moving the file with the same alias keeps every ID
        (self.root / "docs" / "sla.xlsx").unlink()
        self.write_bytes("docs/moved.xlsx", changed)
        out = self.ordexa("intake", "add", "docs/moved.xlsx", "--kind", "prd", "--as", "sla", expect=0)[1]
        self.assertIn("3 blocks (0 new, 0 changed)", out)
        self.assertEqual({b["id"] for b in self.source("sla")["blocks"]}, {b["id"] for b in updated["blocks"]})
        # a bad workbook replacing an existing alias leaves the registry byte-for-byte unchanged
        registry = self.root / ".ordexa" / "sources" / "sla.json"
        before = registry.read_bytes()
        self.write_bytes("docs/moved.xlsx", b"definitely not a zip")
        code, out = self.ordexa("intake", "add", "docs/moved.xlsx", "--kind", "prd", "--as", "sla")
        self.assertEqual(code, 1, out)
        self.assertIn("I02", out)
        self.assertIn("not a valid XLSX workbook", out)
        self.assertEqual(registry.read_bytes(), before)
        self.write_bytes("docs/bad.xlsx", make_xlsx([("Bad", [(1, [inline("A1", "id")])])]))
        code, out = self.ordexa("intake", "add", "docs/bad.xlsx", "--kind", "prd")
        self.assertEqual(code, 1, out)
        self.assertIn("header row but no data rows", out)
        self.assertEqual(sorted(p.name for p in (self.root / ".ordexa" / "sources").glob("*.json")), ["sla.json"])

    def test_secret_redaction_in_registry_and_display(self):
        rows = [(1, [inline("A1", "id"), inline("B1", "token " + SECRET)]),
                (2, [inline("A2", "T-1"), inline("B2", SECRET)])]
        data = make_xlsx([("S", rows)])
        self.write_bytes("docs/secret.xlsx", data)
        self.ordexa("intake", "add", "docs/secret.xlsx", "--kind", "prd", expect=0)
        raw = (self.root / ".ordexa" / "sources" / "secret.json").read_text("utf-8")
        self.assertNotIn(SECRET, raw)
        self.assertIn("<redacted>", raw)
        listing = self.ordexa("intake", "blocks", "--source", "secret", expect=0)[1]
        self.assertNotIn(SECRET, listing)
        self.assertIn("<redacted>", listing)


if __name__ == "__main__":
    unittest.main()
