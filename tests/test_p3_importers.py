"""P3-1 importers (docs/design/P3-importers.md): CSV/TSV and JSON tables as cited source blocks."""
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


def error_of(test, rel, text):
    with test.assertRaises(OrdexaError) as cm:
        importers.parse(rel, text, "t")
    return cm.exception.findings[0]


class CsvParser(unittest.TestCase):

    def test_quotes_commas_newlines_empty_bom_and_chinese_header(self):
        text = ('\ufeff' '编号,标题,说明,备注\r\n'
                'SLA-01,"打印机, 卡纸","第一行\n第二行",\r\n'
                'SLA-02,"引号""示例",普通,x\r\n')
        headings, blocks = importers.parse("t.csv", text, "t")
        self.assertEqual(headings, [{"heading": intake.hash8("table"), "trail": ["table"], "title": "table",
                                    "line": 1, "level": 1}])
        self.assertEqual(len(blocks), 2)
        first, second = blocks
        self.assertEqual(first["fields"], [["编号", "SLA-01"], ["标题", "打印机, 卡纸"],
                                           ["说明", "第一行\\n第二行"], ["备注", ""]])
        self.assertEqual(first["text"], "编号: SLA-01 | 标题: 打印机, 卡纸 | 说明: 第一行\\n第二行 | 备注:")
        self.assertEqual((first["line"], first["end"]), (2, 3))
        self.assertEqual((second["line"], second["end"]), (4, 4))
        self.assertEqual(second["fields"], [["编号", "SLA-02"], ["标题", '引号"示例'], ["说明", "普通"],
                                            ["备注", "x"]])
        for block in blocks:
            self.assertEqual(block["kind"], "row")
            self.assertEqual(block["keycol"], 0)
            self.assertRegex(block["id"], r"^t#[0-9a-f]{8}@[0-9a-f]{8}$")
            self.assertEqual(block["trail"], ["table"])
            self.assertEqual(block["title"], "table")
        self.assertEqual(first["ident"], "SLA-01")
        self.assertEqual(second["ident"], "SLA-02")
        texts = intake.texts(first)
        self.assertEqual(texts[0], "编号:SLA-01|标题:打印机,卡纸|说明:第一行\\n第二行|备注:")
        self.assertEqual(texts[1], "标题:打印机,卡纸|说明:第一行\\n第二行|备注:")
        self.assertEqual(texts[4], "SLA-01")

    def test_tsv_and_blank_lines(self):
        text = "代码\t说明\nA-1\t甲\n\nA-2\t乙\n"
        _, blocks = importers.parse("t.tsv", text, "t")
        self.assertEqual([b["text"] for b in blocks], ["代码: A-1 | 说明: 甲", "代码: A-2 | 说明: 乙"])
        self.assertEqual([(b["line"], b["end"]) for b in blocks], [(2, 2), (4, 4)])
        self.assertEqual([b["ident"] for b in blocks], ["A-1", "A-2"])
        self.assertEqual([b["keycol"] for b in blocks], [0, 0])

    def test_id_column_headers_and_content_leading_ids(self):
        for header in ("id", "编号", "ticket_no", "No.", "#", "序号"):
            text = "{},title\nT-1,alpha\n".format(header)
            _, blocks = importers.parse("t.csv", text, "t")
            self.assertEqual(blocks[0]["ident"], "T-1", header)
            self.assertEqual(blocks[0]["keycol"], 0, header)
        _, blocks = importers.parse("t.csv", "No.,title\n1,alpha\n", "t")
        self.assertEqual((blocks[0]["ident"], blocks[0]["keycol"]), ("1", 0))
        _, blocks = importers.parse("t.csv", "规则,说明\nR4：员工可以预订,一\nMUST R5：员工可以取消,二\n", "t")
        self.assertEqual([b["ident"] for b in blocks], ["R4", "R5"])
        self.assertNotIn("keycol", blocks[0])
        _, blocks = importers.parse("t.csv", "规则,说明\nR4,一\n", "t")
        self.assertEqual((blocks[0]["ident"], blocks[0]["keycol"]), ("R4", 0))

    def test_csv_errors(self):
        cases = [
            ("t.csv", "", "CSV source is empty"),
            ("t.csv", "  \n", "CSV source is empty"),
            ("t.csv", "a,b\n", "header row but no data rows"),
            ("t.csv", ",\n1,2\n", "header row is empty"),
            ("t.csv", ",a\n1,2\n", "column 1 has an empty header name"),
            ("t.csv", "a,a\n1,2\n", "duplicate column name 'a'"),
            ("t.csv", "a,b\n1,2,3\n", "row at line 2 has 3 field(s); the header has 2"),
            ("t.csv", 'a,b\n"x"y,2\n', "CSV is malformed at line 2"),
            ("t.csv", 'a,b\n"x\n', "CSV is malformed"),
            ("t.tsv", "a\tb\n1\n", "TSV row at line 2 has 1 field(s); the header has 2"),
        ]
        for rel, text, fragment in cases:
            finding = error_of(self, rel, text)
            self.assertEqual(finding.code, "I02", text)
            self.assertEqual(finding.location, rel)
            self.assertIn(fragment, finding.message, text)

    def test_display_escaping_and_redaction(self):
        text = "id,note\nT-1,\"a|b\\c\n\t{{}}\"\nT-2,{}\n".format(SECRET)
        _, blocks = importers.parse("t.csv", text, "t")
        self.assertIn("a\\|b\\\\c\\n\\t{}", blocks[0]["fields"][1][1])
        self.assertEqual(blocks[1]["fields"][1][1], "<redacted>")
        for block in blocks:
            self.assertEqual(secrets.find(block["text"]), [])
            self.assertEqual(secrets.find(json.dumps(block, ensure_ascii=False)), [])


class JsonParser(unittest.TestCase):

    def test_object_array_scalars_columns_and_lines(self):
        text = ('[\n'
                '  {"id": "T-1", "name": "设备", "ok": true, "count": 3, "ratio": 1.5, "none": null},\n'
                '  {"id": "T-2", "name": "网络", "ok": false, "extra": "x"}\n'
                ']\n')
        _, blocks = importers.parse("t.json", text, "t")
        self.assertEqual(len(blocks), 2)
        first, second = blocks
        self.assertEqual(first["fields"], [["id", "T-1"], ["name", "设备"], ["ok", "true"], ["count", "3"],
                                           ["ratio", "1.5"], ["none", "null"]])
        self.assertEqual(first["text"], "id: T-1 | name: 设备 | ok: true | count: 3 | ratio: 1.5 | none: null")
        self.assertEqual(second["fields"], [["id", "T-2"], ["name", "网络"], ["ok", "false"], ["extra", "x"]])
        self.assertEqual([(b["line"], b["end"]) for b in blocks], [(2, 2), (3, 3)])
        self.assertEqual([b["ident"] for b in blocks], ["T-1", "T-2"])
        self.assertTrue(all(b["keycol"] == 0 for b in blocks))
        self.assertEqual(verify._units(first), ["id: T-1", "name: 设备", "ok: true", "count: 3", "ratio: 1.5",
                                                "none: null"])

    def test_bom_wrapper_rules_and_line_numbers(self):
        for key in ("items", "rows", "data", "records", "payload"):
            text = json.dumps({"meta": {"total": 1}, key: [{"id": "T-1", "v": 1}]}, ensure_ascii=False, indent=1)
            _, blocks = importers.parse("t.json", text, "t")
            self.assertEqual(len(blocks), 1, key)
            self.assertEqual(blocks[0]["ident"], "T-1", key)
            self.assertGreater(blocks[0]["line"], 1, key)
        _, blocks = importers.parse("t.json", '{"items": [{"a": 1}], "warnings": []}', "t")
        self.assertEqual(len(blocks), 1)
        text = '\ufeff{\n  "data": [\n    {"id": "T-1"},\n    {"id": "T-2"\n    }\n  ]\n}\n'
        _, blocks = importers.parse("t.json", text, "t")
        self.assertEqual([(b["line"], b["end"]) for b in blocks], [(3, 3), (4, 5)])
        _, blocks = importers.parse("t.json", '[{"a": "x", "empty": ""}]', "t")
        self.assertEqual(blocks[0]["text"], "a: x | empty:")
        _, blocks = importers.parse("t.json", '[{"rule": "R4：员工可以预订", "note": "a"}]', "t")
        self.assertEqual(blocks[0]["ident"], "R4")
        self.assertNotIn("keycol", blocks[0])
        _, blocks = importers.parse("t.json", '[{"rule": "R4", "note": "a"}]', "t")
        self.assertEqual((blocks[0]["ident"], blocks[0]["keycol"]), ("R4", 0))
        _, blocks = importers.parse("t.json", '[{"id": "T-1", "v": 1}, {"v": 2}]', "t")
        self.assertEqual([b["text"] for b in blocks], ["id: T-1 | v: 1", "v: 2"])
        self.assertIsNone(intake.texts(blocks[1])[4])

    def test_errors(self):
        cases = [
            ("", "JSON source is empty"),
            ("   ", "JSON source is empty"),
            ("[]", "array is empty"),
            ("{}", "unsupported JSON top level"),
            ('{"meta": {"x": 1}}', "unsupported JSON top level"),
            ('{"items": [], "rows": []}', "ambiguous JSON wrapper"),
            ('{"items": []}', "has no records"),
            ('{"items": [1]}', "is not an array of objects"),
            ('[{"a": 1},]', "invalid JSON at line 1"),
            ('[{"a": 1}] x', "Extra data"),
            ('{"a": 1, "a": 2}', "duplicate object key 'a'"),
            ('[{"a": 1, "a": 2}]', "duplicate object key 'a'"),
            ("[1]", "is a number, not an object"),
            ("[{}]", "has no fields"),
            ('[{"": 1}]', "empty field name"),
            ("NaN", "invalid JSON"),
            ('[{"a": 1e999}]', "not a finite number"),
            ('[{"a": "\\ud800"}]', "unpaired Unicode surrogate"),
            ('"x"', "found a string"),
        ]
        for text, fragment in cases:
            finding = error_of(self, "t.json", text)
            self.assertEqual(finding.code, "I02", text)
            self.assertIn(fragment, finding.message, text)

    def test_nested_objects_arrays_empty_and_order(self):
        text = ('[{"id": "T-1", "user": {"name": "A", "age": 3}, "tags": ["x", "y"], "meta": {}, '
                '"items": [], "flag": true, "none": null},\n'
                ' {"id": "T-2", "user": {"name": "B", "roles": ["admin", {"x": 1}]}, '
                '"extra": {"deep": {"k": 1.5}}}]\n')
        _, blocks = importers.parse("t.json", text, "t")
        first, second = blocks
        self.assertEqual(first["fields"], [
            ["id", "T-1"], ["user.name", "A"], ["user.age", "3"], ["tags", '["x","y"]'], ["meta", "{}"],
            ["items", "[]"], ["flag", "true"], ["none", "null"]])
        self.assertEqual(first["text"], 'id: T-1 | user.name: A | user.age: 3 | tags: ["x","y"] | '
                                        'meta: {} | items: [] | flag: true | none: null')
        self.assertEqual(second["fields"], [
            ["id", "T-2"], ["user.name", "B"], ["user.roles", '["admin",{"x":1}]'],
            ["extra.deep.k", "1.5"]])
        self.assertEqual([b["ident"] for b in blocks], ["T-1", "T-2"])
        self.assertTrue(all(b["keycol"] == 0 for b in blocks))
        self.assertEqual(verify._units(first), [
            "id: T-1", "user.name: A", "user.age: 3", 'tags: ["x","y"]', "meta: {}", "items: []",
            "flag: true", "none: null"])
        _, lead = importers.parse("t.json", '[{"rule": {"label": "R4：员工可以预订"}, "note": "x"}]', "t")
        self.assertEqual(lead[0]["ident"], "R4")
        self.assertNotIn("keycol", lead[0])
        self.assertEqual(lead[0]["fields"][0], ["rule.label", "R4：员工可以预订"])

    def test_nested_redaction_escaping_and_errors(self):
        record = {"id": "T-1", "user": {"token": SECRET, "note": "a|b\\c\n\t", "list": ["ok", SECRET]},
                  "meta": {SECRET: {"v": 1}}}
        _, blocks = importers.parse("t.json", json.dumps([record], ensure_ascii=False), "t")
        fields = blocks[0]["fields"]
        self.assertEqual(fields[:4], [
            ["id", "T-1"], ["user.token", "<redacted>"], ["user.note", "a\\|b\\\\c\\n\\t"],
            ["user.list", '["ok","<redacted>"]']])
        self.assertEqual(fields[4][0], "meta.<redacted>.v")
        self.assertEqual(secrets.find(json.dumps(blocks, ensure_ascii=False)), [])
        cases = [
            ('[{"a.b": 1, "a": {"b": 2}}]', ["record 1", "line 1", "field 'a.b'", "conflicts"]),
            ('[{"a": {"b": 2}, "a.b": 1}]', ["record 1", "line 1", "field 'a.b'", "conflicts"]),
            ('[{"a": {"": 1}}]', ["record 1", "line 1", "empty field name"]),
            ('[{"a": [1e999]}]', ["record 1", "line 1", "not a finite number"]),
            ('[{"a": ["\\ud800"]}]', ["unpaired Unicode surrogate"]),
        ]
        for text, fragments in cases:
            finding = error_of(self, "t.json", text)
            self.assertEqual(finding.code, "I02", text)
            for fragment in fragments:
                self.assertIn(fragment, finding.message, text)
        deep = 1
        for index in range(33):
            deep = {"k{}".format(index): deep}
        value = json.dumps([deep])
        _, ok = importers.parse("t.json", value, "t")
        self.assertEqual(ok[0]["fields"][0][1], "1")
        nested = 1
        for index in range(34):
            nested = {"k{}".format(index): nested}
        finding = error_of(self, "t.json", json.dumps([nested]))
        self.assertEqual(finding.code, "I02")
        self.assertIn("nested deeper than 32", finding.message)
        self.assertIn("record 1", finding.message)
        self.assertIn("line 1", finding.message)
        self.assertIn("field 'k33", finding.message)

    def test_redaction_and_escapes(self):
        text = json.dumps([{"id": "T-1", "token": SECRET, "note": "a|b\\c\n\t"}], ensure_ascii=False)
        _, blocks = importers.parse("t.json", text, "t")
        self.assertEqual(blocks[0]["fields"][1][1], "<redacted>")
        self.assertEqual(blocks[0]["fields"][2][1], "a\\|b\\\\c\\n\\t")
        self.assertEqual(secrets.find(json.dumps(blocks, ensure_ascii=False)), [])

    def test_detect(self):
        self.assertEqual(importers.detect("a.MD"), "markdown")
        self.assertEqual(importers.detect("a.markdown"), "markdown")
        self.assertEqual(importers.detect("a.csv"), "csv")
        self.assertEqual(importers.detect("a.tsv"), "tsv")
        self.assertEqual(importers.detect("a.JSON"), "json")
        self.assertEqual(importers.detect("a.yaml"), "openapi")
        self.assertEqual(importers.detect("a.yml"), "openapi")
        self.assertEqual(importers.detect("a.xlsx"), "xlsx")
        self.assertEqual(importers.detect("a.xls"), "xls")
        self.assertIn(".xlsx", importers.SUPPORTED)
        self.assertIn(".xls", importers.SUPPORTED)
        for path in ("a.xlsm", "a.txt", "README"):
            with self.assertRaises(OrdexaError) as cm:
                importers.detect(path)
            finding = cm.exception.findings[0]
            self.assertEqual(finding.code, "I02")
            self.assertIn("unsupported source format", finding.message)


class Anchoring(unittest.TestCase):

    def register(self, root, rel, text, kind="prd", alias=None):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        done = intake.register(root, path, kind, alias)
        record = json.loads((root / ".ordexa" / "sources" / (done["alias"] + ".json")).read_text("utf-8"))
        return done, record

    def test_csv_edit_add_delete_keeps_ids_and_reports_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old_csv = ("编号,分类,响应时限\nSLA-01,打印机,4小时\nSLA-02,网络,2小时\nSLA-03,门禁,8小时\n")
            new_csv = ("编号,分类,响应时限\nSLA-01,打印机,6小时\nSLA-02,网络,2小时\nSLA-04,空调,12小时\n")
            first, old = self.register(root, "docs/sla.csv", old_csv)
            old_ids = {b["ident"]: b["id"] for b in old["blocks"]}
            self.assertEqual((first["blocks"], first["new"], first["changed"]), (3, 3, 0))
            done, new = self.register(root, "docs/sla.csv", new_csv)
            new_ids = {b["ident"]: b["id"] for b in new["blocks"]}
            self.assertEqual((done["blocks"], done["new"], done["changed"], done["anchored"], done["moved"],
                              done["lost"]), (3, 2, 2, 1, 0, 1))
            self.assertEqual(new_ids["SLA-02"], old_ids["SLA-02"])
            self.assertNotEqual(new_ids["SLA-01"], old_ids["SLA-01"])
            self.assertNotIn("SLA-03", new_ids)
            changed = {c["ident"]: c for c in new["changed"]}
            self.assertEqual((changed["SLA-01"]["how"], changed["SLA-01"]["successor"]),
                             ("id SLA-01", new_ids["SLA-01"]))
            self.assertEqual(changed["SLA-01"]["at"], new["sha256"])
            self.assertEqual((changed["SLA-03"]["how"], changed["SLA-03"]["successor"]), ("deleted", None))
            since = {b["ident"]: b["since"] for b in new["blocks"]}
            self.assertEqual(since["SLA-01"], new["sha256"])
            self.assertEqual(since["SLA-02"], old["sha256"])
            self.assertEqual(since["SLA-04"], new["sha256"])
            again, last = self.register(root, "docs/sla.csv", new_csv)
            self.assertEqual((again["new"], again["changed"]), (0, 0))
            self.assertEqual({b["ident"]: b["id"] for b in last["blocks"]}, new_ids)

    def test_json_edit_by_id_and_numeric_or_leading_ids(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first, old = self.register(root, "docs/tickets.json",
                                       '[{"id": "T-1", "title": "a"}, {"id": "T-2", "title": "b"}]\n', "spec")
            old_ids = {b["ident"]: b["id"] for b in old["blocks"]}
            done, new = self.register(root, "docs/tickets.json",
                                      '[{"id": "T-1", "title": "a edited"}, {"id": "T-2", "title": "b"}]\n', "spec")
            ids = {b["ident"]: b["id"] for b in new["blocks"]}
            self.assertEqual((done["new"], done["changed"], done["anchored"]), (1, 1, 1))
            self.assertEqual(ids["T-2"], old_ids["T-2"])
            changed = next(c for c in new["changed"] if c.get("ident") == "T-1")
            self.assertEqual((changed["how"], changed["successor"]), ("id T-1", ids["T-1"]))
            _, no1 = self.register(root, "no.csv", "No.,title\n1,a\n2,b\n")
            done, no2 = self.register(root, "no.csv", "No.,title\n1,a edited\n2,b\n")
            no_ids = {b["ident"]: b["id"] for b in no2["blocks"]}
            self.assertEqual(no_ids["2"], next(b["id"] for b in no1["blocks"] if b["ident"] == "2"))
            changed = next(c for c in no2["changed"] if c.get("ident") == "1")
            self.assertEqual((changed["how"], changed["successor"]), ("id 1", no_ids["1"]))
            _, lead1 = self.register(root, "lead.csv", "rule,note\nR4：staff can book,first\nR5：x,second\n")
            done, lead2 = self.register(root, "lead.csv", "rule,note\nR4：staff can book rooms,first\nR5：x,second\n")
            ledger_ids = {b["ident"]: b["id"] for b in lead2["blocks"]}
            self.assertEqual(ledger_ids["R5"], next(b["id"] for b in lead1["blocks"] if b["ident"] == "R5"))
            changed = next(c for c in lead2["changed"] if c.get("ident") == "R4")
            self.assertEqual((changed["how"], changed["successor"]), ("id R4", ledger_ids["R4"]))

    def test_bad_update_does_not_replace_the_registry(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.register(root, "docs/sla.csv", "编号,分类\nSLA-01,打印机\n")
            path = root / ".ordexa" / "sources" / "sla.json"
            before = path.read_bytes()
            (root / "docs/sla.csv").write_text("编号,分类\nSLA-01\n", encoding="utf-8")
            with self.assertRaises(OrdexaError) as cm:
                intake.register(root, root / "docs/sla.csv", "prd")
            self.assertEqual(cm.exception.findings[0].code, "I02")
            self.assertEqual(path.read_bytes(), before)


class ImportFlow(ProjectCase):
    """Real CLI flows: init -> intake -> blocks -> ledger -> plan/verify -> re-register."""

    def setUp(self):
        super().setUp()
        self.ordexa("init", expect=0)

    def source(self, alias):
        return json.loads((self.root / ".ordexa" / "sources" / (alias + ".json")).read_text("utf-8"))

    def test_csv_json_end_to_end_coverage_and_plan(self):
        self.write("docs/sla.csv", "编号,分类,响应时限,解决时限\nSLA-01,打印机,4小时,24小时\n"
                                   "SLA-02,网络,2小时,8小时\nSLA-03,门禁,8小时,48小时\n")
        self.write("docs/tickets.json", json.dumps({
            "meta": {"exported": "2026-01-01"},
            "items": [
                {"id": "T-1001", "title": "打印机卡纸", "resolved": True},
                {"id": "T-1002", "title": "网络中断", "resolved": False}]}, ensure_ascii=False, indent=2) + "\n")
        out = self.ordexa("intake", "add", "docs/sla.csv", "--kind", "prd", expect=0)[1]
        self.assertIn("Registered docs/sla.csv as 'sla': 3 blocks (3 new, 0 changed)", out)
        out = self.ordexa("intake", "add", "docs/tickets.json", "--kind", "spec", expect=0)[1]
        self.assertIn("Registered docs/tickets.json as 'tickets': 2 blocks (2 new, 0 changed)", out)
        out = self.ordexa("intake", "blocks", expect=0)[1]
        self.assertIn("[sla#", out)
        self.assertIn("table (line 1)", out)
        self.assertIn("docs/sla.csv:2  编号: SLA-01 | 分类: 打印机 | 响应时限: 4小时 | 解决时限: 24小时", out)
        self.assertIn("docs/tickets.json:6  id: T-1001 | title: 打印机卡纸 | resolved: true", out)
        uncovered = self.ordexa("intake", "blocks", "--uncovered", expect=0)[1]
        self.assertEqual(len([line for line in uncovered.splitlines() if "  docs/" in line]), 5)
        out = self.ordexa("verify", expect=1)[1]
        self.assertIn("E05 docs/sla.csv:2", out)
        self.assertIn("E05 docs/tickets.json:6", out)
        ids = {b["ident"]: b["id"] for alias in ("sla", "tickets") for b in self.source(alias)["blocks"]}
        sla_heading = "sla#" + self.source("sla")["headings"][0]["heading"]
        tickets_heading = "tickets#" + self.source("tickets")["headings"][0]["heading"]
        self.add([
            {"kind": "requirement", "as": "r1", "source_ids": ["SLA-01"], "blocks": [ids["SLA-01"]],
             "priority": "MUST", "statement": "响应时限: 4小时"},
            {"kind": "scenario", "requirement": "@r1", "title": "response time", "layer": "unit"},
            {"kind": "requirement", "as": "r2", "source_ids": ["SLA-02"], "blocks": [ids["SLA-02"]],
             "priority": "SHOULD", "statement": "分类: 网络", "deferred": "not in this release"},
            {"kind": "exclusion", "block": ids["SLA-03"], "reason": "out of scope"},
            {"kind": "requirement", "as": "r3", "source_ids": ["T-1001"], "blocks": [ids["T-1001"]],
             "priority": "MUST", "statement": "title: 打印机卡纸"},
            {"kind": "scenario", "requirement": "@r3", "title": "ticket known", "layer": "unit"},
            {"kind": "exclusion", "heading": tickets_heading, "reason": "sample export"},
            {"kind": "task", "as": "t1", "outcome": "print tickets", "write_scope": ["src/"],
             "scenarios": ["SC-0001", "SC-0002"]},
        ])
        out = self.ordexa("verify", expect=0)[1]
        self.assertNotIn("E05", out)
        self.assertEqual(self.ordexa("intake", "blocks", "--uncovered", expect=0)[1].strip(), "")
        self.ordexa("plan", "--scope", expect=0)
        scope = (self.root / "plan" / "SCOPE.md").read_text("utf-8")
        self.assertIn("覆盖：共 5 个块：需求引用 3，外部引用 0，待定问题引用 0，排除 2，未覆盖 0。", scope)
        self.assertIn("out of scope", scope)
        self.assertIn("sample export", scope)
        self.assertIn(sla_heading, self.ordexa("intake", "blocks", expect=0)[1])
        self.commit({}, "sources, ledger and scope")
        self.ordexa("review", "scope", "--verdict", "confirmed", "--channel", "chat", "--quote", "OK", expect=0)
        self.ordexa("plan", expect=0)
        card = (self.root / "plan" / "tasks" / "T-0001.md").read_text("utf-8")
        self.assertIn("print tickets", card)
        self.assertNotIn("E05", self.ordexa("verify", expect=0)[1])

    def test_csv_reregistration_edit_add_delete(self):
        first = ("编号,分类,响应时限\nSLA-01,打印机,4小时\nSLA-02,网络,2小时\nSLA-03,门禁,8小时\n")
        second = ("编号,分类,响应时限\nSLA-01,打印机,6小时\nSLA-02,网络,2小时\nSLA-04,空调,12小时\n")
        self.write("docs/sla.csv", first)
        self.ordexa("intake", "add", "docs/sla.csv", "--kind", "prd", expect=0)
        old = self.source("sla")
        old_ids = {b["ident"]: b["id"] for b in old["blocks"]}
        self.write("docs/sla.csv", second)
        out = self.ordexa("intake", "add", "docs/sla.csv", "--kind", "prd", expect=0)[1]
        self.assertIn("3 blocks (2 new, 2 changed: 1 anchored, 0 moved, 1 without anchor)", out)
        new = self.source("sla")
        new_ids = {b["ident"]: b["id"] for b in new["blocks"]}
        self.assertEqual(new_ids["SLA-02"], old_ids["SLA-02"])
        self.assertNotEqual(new_ids["SLA-01"], old_ids["SLA-01"])
        self.assertEqual((new["blocks"][0]["line"], new["blocks"][1]["line"], new["blocks"][2]["line"]),
                         (2, 3, 4))
        changed = {c["ident"]: c for c in new["changed"]}
        self.assertEqual((changed["SLA-01"]["how"], changed["SLA-01"]["successor"]),
                         ("id SLA-01", new_ids["SLA-01"]))
        self.assertEqual((changed["SLA-03"]["how"], changed["SLA-03"]["successor"]), ("deleted", None))
        blocks = self.ordexa("intake", "blocks", "--source", "sla", expect=0)[1]
        self.assertNotIn("SLA-03", blocks)
        self.assertIn("docs/sla.csv:4  编号: SLA-04 | 分类: 空调 | 响应时限: 12小时", blocks)

    def test_nested_json_end_to_end(self):
        self.write("docs/tickets.json", json.dumps([
            {"id": "T-1", "user": {"name": "张三"}, "tags": ["vip", "beta"]},
            {"id": "T-2", "user": {"name": "李四"}, "tags": []}], ensure_ascii=False, indent=1) + "\n")
        out = self.ordexa("intake", "add", "docs/tickets.json", "--kind", "spec", expect=0)[1]
        self.assertIn("Registered docs/tickets.json as 'tickets': 2 blocks (2 new, 0 changed)", out)
        listing = self.ordexa("intake", "blocks", expect=0)[1]
        self.assertIn('id: T-1 | user.name: 张三 | tags: ["vip","beta"]', listing)
        self.assertIn("id: T-2 | user.name: 李四 | tags: []", listing)
        source = self.source("tickets")
        ids = {b["ident"]: b["id"] for b in source["blocks"]}
        self.assertEqual(source["blocks"][0]["fields"],
                         [["id", "T-1"], ["user.name", "张三"], ["tags", '["vip","beta"]']])
        self.assertIn("E05 docs/tickets.json:2", self.ordexa("verify", expect=1)[1])
        self.add([
            {"kind": "requirement", "as": "r1", "source_ids": ["T-1"], "blocks": [ids["T-1"]],
             "priority": "MUST", "statement": "user.name: 张三"},
            {"kind": "scenario", "requirement": "@r1", "title": "nested user known", "layer": "unit"},
            {"kind": "exclusion", "block": ids["T-2"], "reason": "sample"}])
        out = self.ordexa("verify", expect=0)[1]
        self.assertNotIn("E05", out)

    def test_markdown_source_behavior_is_unchanged(self):
        text = ("# Notes PRD\n\n## 1. Rules\n\n- MUST R1：Users can add a note.\n\n"
                "| ID | Rule |\n|---|---|\n| R2 | Notes are private. |\n\n```json\n{\"limit\": 80}\n```\n")
        self.write("docs/PRD.md", text)
        out = self.ordexa("intake", "add", "docs/PRD.md", "--kind", "prd", expect=0)[1]
        self.assertIn("Registered docs/PRD.md as 'prd': 3 blocks (3 new, 0 changed)", out)
        registered = self.source("prd")
        parsed = intake.parse(text, "prd")
        self.assertEqual(registered["headings"], parsed[0])
        self.assertEqual([b["id"] for b in registered["blocks"]], [b["id"] for b in parsed[1]])
        self.assertEqual([b["text"] for b in registered["blocks"]], [b["text"] for b in parsed[1]])
        self.assertTrue(all("fields" not in b for b in registered["blocks"]))
        listing = self.ordexa("intake", "blocks", expect=0)[1]
        self.assertIn("1. Rules (line 3)", listing)
        self.assertIn("docs/PRD.md:5", listing)

    def test_bad_files_are_i02_and_never_write_the_registry(self):
        self.write("ok.csv", "a,b\n1,2\n")
        self.ordexa("intake", "add", "ok.csv", "--kind", "prd", expect=0)
        registry = self.root / ".ordexa" / "sources"
        before = (registry / "ok.json").read_bytes()
        cases = [
            ("bad_empty.csv", "", "CSV source is empty"),
            ("bad_header.csv", "a,b\n", "header row but no data rows"),
            ("bad_dup.csv", "a,a\n1,2\n", "duplicate column name 'a'"),
            ("bad_quote.csv", 'a,b\n"x"y,2\n', "malformed"),
            ("bad_count.csv", "a,b\n1\n", "field(s); the header has 2"),
            ("bad.json", '[{"a": 1},', "invalid JSON"),
            ("nested_conflict.json", '[{"a.b": 1, "a": {"b": 2}}]', "conflicts with another field"),
            ("bad.yaml", "a: 1\n", "missing top-level 'openapi'"),
        ]
        for name, text, fragment in cases:
            self.write("docs/" + name, text)
            code, out = self.ordexa("intake", "add", "docs/" + name, "--kind", "prd")
            self.assertEqual(code, 1, name + " " + out)
            self.assertIn("I02", out, name)
            self.assertIn(fragment, out, name)
        (self.root / "docs" / "bad_utf8.csv").write_bytes(b"a,b\n\xff,2\n")
        code, out = self.ordexa("intake", "add", "docs/bad_utf8.csv", "--kind", "prd")
        self.assertEqual(code, 1, out)
        self.assertIn("not UTF-8", out)
        self.assertEqual(sorted(p.name for p in registry.glob("*.json")), ["ok.json"])
        self.write("ok.csv", "a,b\n1\n")
        code, out = self.ordexa("intake", "add", "ok.csv", "--kind", "prd")
        self.assertEqual(code, 1, out)
        self.assertIn("field(s); the header has 2", out)
        self.assertEqual((registry / "ok.json").read_bytes(), before)

    def test_secrets_are_redacted_in_the_registry(self):
        self.write("docs/secret.csv", "id,note\nT-1,token {}\n".format(SECRET))
        self.ordexa("intake", "add", "docs/secret.csv", "--kind", "prd", expect=0)
        raw = (self.root / ".ordexa" / "sources" / "secret.json").read_text("utf-8")
        self.assertNotIn(SECRET, raw)
        self.assertIn("<redacted>", raw)


if __name__ == "__main__":
    unittest.main()
