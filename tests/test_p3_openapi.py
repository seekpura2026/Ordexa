"""P3-2 OpenAPI importer tests (docs/design/P3-importers.md): YAML subset, blocks, anchoring and CLI flows."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

from support import FIXTURES, REPO, ProjectCase

sys.path.insert(0, str(REPO))
from ordexa import importers, intake, openapi, secrets, verify  # noqa: E402
from ordexa.errors import OrdexaError  # noqa: E402

SECRET = "AKIA" + "ABCDEFGHIJKLMNOP"
FIXTURE = FIXTURES / "notification-openapi.yaml"


def error_of(rel, text):
    with unittest.TestCase().assertRaises(OrdexaError) as cm:
        importers.parse(rel, text, "t")
    return cm.exception.findings[0]


class YamlSubset(unittest.TestCase):

    def test_mappings_sequences_scalars_flow_comments_and_document_start(self):
        text = ("---\n"
                "# full-line comment\n"
                "plain: hello world # trailing comment\n"
                "hash: a#b\n"
                "single: 'it''s # kept'\n"
                "double: \"line1\\nline2 \\\"q\\\" \\u4e2d\"\n"
                "number: 42\n"
                "negative: -7\n"
                "ratio: 1.5\n"
                "yesword: yes\n"
                "truth: true\n"
                "falsy: false\n"
                "empty: null\n"
                "tilde: ~\n"
                "indentless:\n"
                "- one\n"
                "- two\n"
                "next: ok\n"
                "mapping:\n"
                "  child: 1\n"
                "  list:\n"
                "    - name: first\n"
                "      value: 1\n"
                "    - name: second\n"
                "      nested:\n"
                "        - x\n"
                "        - y\n"
                "flow:\n"
                "  - [1, two, {k: v, deep: [a, b]}]\n"
                "  - {a: 1, b: [x, y]}\n"
                "empty_flow: []\n"
                "empty_map: {}\n")
        value = openapi.yaml_load("t.yaml", text)
        self.assertEqual(value["plain"], "hello world")
        self.assertEqual(value["hash"], "a#b")
        self.assertEqual(value["single"], "it's # kept")
        self.assertEqual(value["double"], 'line1\nline2 "q" 中')
        self.assertEqual(value["number"], 42)
        self.assertEqual(value["negative"], -7)
        self.assertEqual(value["ratio"], 1.5)
        self.assertEqual(value["yesword"], "yes")
        self.assertIs(value["truth"], True)
        self.assertIs(value["falsy"], False)
        self.assertIsNone(value["empty"])
        self.assertIsNone(value["tilde"])
        self.assertEqual(value["indentless"], ["one", "two"])
        self.assertEqual(value["next"], "ok")
        self.assertEqual(value["mapping"], {"child": 1, "list": [
            {"name": "first", "value": 1}, {"name": "second", "nested": ["x", "y"]}]})
        self.assertEqual(value["flow"], [[1, "two", {"k": "v", "deep": ["a", "b"]}],
                                         {"a": 1, "b": ["x", "y"]}])
        self.assertEqual(value["empty_flow"], [])
        self.assertEqual(value["empty_map"], {})
        self.assertEqual(value.key_lines["mapping"], 19)

    def test_block_scalars_chomping_folding_and_indentation(self):
        text = ("literal: |\n"
                "  first\n"
                "  second\n"
                "strip: |-\n"
                "  no newline\n"
                "keep: |+\n"
                "  kept\n"
                "\n"
                "folded: >-\n"
                "  hello\n"
                "  world\n"
                "\n"
                "  next para\n"
                "literal_keep: >\n"
                "  one\n"
                "  two\n"
                "explicit: |2\n"
                "    x\n"
                "  y\n"
                "tail: end\n")
        value = openapi.yaml_load("t.yaml", text)
        self.assertEqual(value["literal"], "first\nsecond\n")
        self.assertEqual(value["strip"], "no newline")
        self.assertEqual(value["keep"], "kept\n\n")
        self.assertEqual(value["folded"], "hello world\nnext para")
        self.assertEqual(value["literal_keep"], "one two\n")
        self.assertEqual(value["explicit"], "  x\ny\n")
        self.assertEqual(value["tail"], "end")
        self.assertEqual(value.end, 20)

    def test_bom_crlf_and_document_end(self):
        value = openapi.yaml_load("t.yaml", "\ufeffa: 1\r\nb: 2\r\n...\r\n")
        self.assertEqual(value, {"a": 1, "b": 2})

    def test_errors_have_lines_and_are_actionable(self):
        cases = [
            ("a: 1\na: 2\n", "duplicate key 'a'", "line 2"),
            ("a:\n  b: 1\n   c: 2\n", "indentation", "line 3"),
            ("a: 'unclosed\n", "unclosed single-quoted string", "line 1"),
            ('a: "unclosed\n', "unclosed double-quoted string", "line 1"),
            ("a: {x: 1, x: 2}\n", "duplicate key 'x' in flow mapping", "line 1"),
            ("a: &anchor 1\n", "anchors", "line 1"),
            ("a: *alias\n", "aliases", "line 1"),
            ("a: !!str 1\n", "tags", "line 1"),
            ("<<: {a: 1}\n", "merge keys", "line 1"),
            ("%YAML 1.2\n---\na: 1\n", "directives", "line 1"),
            ("---\na: 1\n---\nb: 2\n", "multiple YAML documents", "line 3"),
            ("---\n---\na: 1\n", "multiple YAML documents", "line 2"),
            ("a:\n\tb: 1\n", "tab character in indentation", "line 2"),
            ("- - a\n", "nested sequence", "line 1"),
            ("a: [1, 2\n", "unclosed flow sequence", "line 1"),
            ("a: b: c\n", "unquoted value contains ': '", "line 1"),
            ("a: |x\n  y\n", "invalid block scalar header", "line 1"),
            ("a: |\n  x\n b: 2\n", "block scalar line is indented less", "line 3"),
            ("--- {a: 1}\n", "inline documents are not supported", "line 1"),
            ("? a\n: b\n", "explicit mapping keys", "line 1"),
            ("a: 1\n...\nb: 2\n", "content after the document end marker", "line 3"),
            ("a: 1\n  b: 2\n", "indentation", "line 2"),
        ]
        for text, fragment, line in cases:
            with self.assertRaises(OrdexaError) as cm:
                openapi.yaml_load("t.yaml", text)
            finding = cm.exception.findings[0]
            self.assertEqual(finding.code, "I02", text)
            self.assertEqual(finding.location, "t.yaml", text)
            self.assertIn(fragment, finding.message, text)
            self.assertIn(line, finding.message, text)


class OpenApiBenchmark(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.text = FIXTURE.read_text(encoding="utf-8")
        cls.headings, cls.blocks = importers.parse("notification-openapi.yaml", cls.text, "api")
        cls.by_ident = {block["ident"]: block for block in cls.blocks}

    def field(self, block, label):
        return next(value for name, value in block["fields"] if name == label)

    def test_headings_blocks_and_line_ranges(self):
        self.assertEqual(self.headings, [{
            "heading": intake.hash8("openapi"), "trail": ["openapi"], "title": "openapi", "line": 1, "level": 1}])
        self.assertEqual([(b["kind"], b["ident"]) for b in self.blocks], [
            ("operation", "POST /v1/notifications"),
            ("operation", "GET /v1/notifications/{id}"),
            ("schema", "NotificationRequest"), ("schema", "NotificationAccepted"),
            ("schema", "NotificationStatus"), ("schema", "Error")])
        self.assertEqual([(b["line"], b["end"]) for b in self.blocks], [
            (14, 78), (81, 107), (116, 156), (157, 173), (174, 193), (194, 201)])
        for block in self.blocks:
            self.assertRegex(block["id"], r"^api#[0-9a-f]{8}@[0-9a-f]{8}$")
            self.assertEqual(block["trail"], ["openapi"])
            self.assertEqual(block["title"], "openapi")
            self.assertEqual(block["text"], " | ".join(intake.cell(n, v) for n, v in block["fields"]))
            self.assertEqual(intake.texts(block)[4], block["ident"])
            self.assertEqual(block["ident_kind"], block["kind"])

    def test_operation_fields_parameters_request_and_responses(self):
        post = self.by_ident["POST /v1/notifications"]
        text = post["text"]
        self.assertTrue(text.startswith("method: POST | path: /v1/notifications"))
        self.assertEqual(self.field(post, "summary"), "发送一条邮件或短信通知")
        self.assertIn("bearerAuth", self.field(post, "security"))
        self.assertIn("https://notify.example.invalid", self.field(post, "servers"))
        param = [v for n, v in post["fields"] if n == "parameter"]
        self.assertEqual(len(param), 1)
        for fragment in ("name: Idempotency-Key", "in: header", "required: true", "type: string", "maxLength: 128",
                         "幂等键", "24 小时", "重复请求返回 200", "调用方使用 `<工单号>:<事件码>:<渠道>` 生成。"):
            self.assertIn(fragment, param[0])
        body = self.field(post, "requestBody")
        for fragment in ("required: true", "application/json", "$ref: #/components/schemas/NotificationRequest"):
            self.assertIn(fragment, body)
        labels = [n for n, _v in post["fields"]]
        self.assertEqual([x for x in labels if x.startswith("response ")],
                         ["response 202", "response 200", "response 400", "response 401", "response 429",
                          "response 503"])
        self.assertIn("幂等命中", self.field(post, "response 200"))
        self.assertIn("$ref: #/components/schemas/NotificationAccepted", self.field(post, "response 202"))
        self.assertIn("$ref: #/components/schemas/Error", self.field(post, "response 429"))
        self.assertIn("headers: {Retry-After: {schema: {type: integer, minimum: 1}}}",
                      self.field(post, "response 429"))
        self.assertIn("每个 Token 10 请求/秒", self.field(post, "response 429"))
        get = self.by_ident["GET /v1/notifications/{id}"]
        self.assertEqual(self.field(get, "summary"), "查询发送状态")
        self.assertIn("name: id; in: path; required: true; schema: {type: string}",
                      [v for n, v in get["fields"] if n == "parameter"][0])
        self.assertEqual([n for n, _v in get["fields"] if n.startswith("response ")],
                         ["response 200", "response 401", "response 404"])
        self.assertIn("$ref: #/components/schemas/NotificationStatus", self.field(get, "response 200"))
        self.assertIn("$ref: #/components/schemas/Error", self.field(get, "response 404"))

    def test_schema_fields_enum_properties_and_no_truncation(self):
        req = self.by_ident["NotificationRequest"]
        self.assertEqual(self.field(req, "name"), "NotificationRequest")
        self.assertEqual(self.field(req, "type"), "object")
        self.assertEqual(self.field(req, "required"),
                         "[channel, template_code, recipient, ticket_id, event, variables]")
        self.assertEqual(self.field(req, "additionalProperties"), "false")
        self.assertIn("property channel: type: string; enum: [email, sms]", req["text"])
        template = next(v for n, v in req["fields"] if n == "property template_code")
        for value in ("TICKET_CREATED", "TICKET_ASSIGNED", "FEE_TIMEOUT", "CONFIRM_DONE", "TICKET_REOPENED",
                      "SLA_ESCALATED"):
            self.assertIn(value, template)
        recipient = next(v for n, v in req["fields"] if n == "property recipient")
        self.assertIn("邮箱（email 渠道）或中国大陆 11 位手机号（sms 渠道）", recipient)
        variables = next(v for n, v in req["fields"] if n == "property variables")
        self.assertIn("additionalProperties: {type: string}", variables)
        self.assertIn("ticket_no、category、time_slot、fee、link", variables)
        accepted = self.by_ident["NotificationAccepted"]
        self.assertIn("property error: type: string; nullable: true", accepted["text"])
        status = self.by_ident["NotificationStatus"]
        self.assertIn("property updated_at: type: string; format: date-time", status["text"])
        error = self.by_ident["Error"]
        self.assertEqual(self.field(error, "required"), "[code, message]")
        self.assertIn("property code: type: string", error["text"])

    def test_units_for_citation(self):
        units = verify._units(self.by_ident["POST /v1/notifications"])
        self.assertIn("method: POST", units)
        self.assertIn("path: /v1/notifications", units)
        self.assertIn("summary: 发送一条邮件或短信通知", units)
        self.assertIn("name: NotificationRequest", verify._units(self.by_ident["NotificationRequest"]))


class OpenApiFeatures(unittest.TestCase):

    def test_path_parameters_tags_security_deprecated_and_schema_constraints(self):
        text = """openapi: 3.0.3
info: {title: T, version: "1"}
security:
  - bearerAuth: []
paths:
  /items/{id}:
    parameters:
      - name: id
        in: path
        required: true
        schema: {type: string}
    get:
      operationId: getItem
      tags: [items, read]
      summary: Get item
      description: |-
        Line one.
        Line two.
      parameters:
        - name: q
          in: query
          schema: {type: integer, minimum: 1}
      responses:
        '200':
          description: ok
          content:
            application/json:
              schema:
                type: array
                items: {$ref: '#/components/schemas/Item'}
    put:
      deprecated: true
      security: []
      responses:
        default:
          $ref: '#/components/responses/Err'
components:
  schemas:
    Item:
      type: object
      required: [id]
      properties:
        id: {type: string}
        kind: {type: string, enum: [a, b], default: a}
        tags: {type: array, items: {type: string}, maxItems: 5}
    Alias:
      $ref: '#/components/schemas/Item'
"""
        _, blocks = importers.parse("t.yaml", text, "t")
        by_ident = {b["ident"]: b for b in blocks}
        get = by_ident["getItem"]
        self.assertIn("tags: [items, read]", get["text"])
        self.assertIn("summary: Get item", get["text"])
        self.assertIn("description: Line one.\\nLine two.", get["text"])
        params = [v for n, v in get["fields"] if n == "parameter"]
        self.assertEqual(len(params), 2)
        self.assertIn("name: id; in: path; required: true; schema: {type: string}", params[0])
        self.assertIn("name: q; in: query; schema: {type: integer; minimum: 1}", params[1])
        self.assertIn("security: [{bearerAuth: []}]", get["text"])
        self.assertIn("$ref: #/components/schemas/Item", get["text"])
        put = next(b for b in blocks if b["ident"] == "PUT /items/{id}")
        self.assertIn("deprecated: true", put["text"])
        self.assertIn("security: []", put["text"])
        self.assertNotIn("bearerAuth", put["text"])
        self.assertIn("$ref: #/components/responses/Err", put["text"])
        item = by_ident["Item"]
        self.assertIn("property id: type: string", item["text"])
        self.assertIn("property kind: type: string; enum: [a, b]; default: a", item["text"])
        self.assertIn("property tags: type: array; items: {type: string}; maxItems: 5", item["text"])
        alias = by_ident["Alias"]
        self.assertIn("name: Alias", alias["text"])
        self.assertIn("$ref: #/components/schemas/Item", alias["text"])

    def test_empty_operations_all_methods_and_duplicate_operation_id(self):
        text = """openapi: 3.0.3
info: {}
paths:
  /x:
    get:
    post: {}
    put:
    delete:
    options:
    head:
    patch:
    trace:
  /a:
    get:
      operationId: dup
  /b:
    post:
      operationId: dup
"""
        _, blocks = importers.parse("t.yaml", text, "t")
        self.assertEqual([b["ident"] for b in blocks], [
            "GET /x", "POST /x", "PUT /x", "DELETE /x", "OPTIONS /x", "HEAD /x", "PATCH /x", "TRACE /x",
            "GET /a", "POST /b"])
        empty = blocks[0]
        self.assertEqual(empty["fields"], [["method", "GET"], ["path", "/x"]])
        self.assertEqual((empty["line"], empty["end"]), (5, 5))
        self.assertIn("operationId: dup", blocks[8]["text"])
        self.assertIn("operationId: dup", blocks[9]["text"])

    def test_secrets_redacted_in_text_fields_and_ident(self):
        text = """openapi: 3.0.3
info: {title: T, version: "1"}
paths:
  /notify:
    post:
      operationId: send
      summary: "send %s"
      description: "token %s"
      parameters:
        - name: X-Key
          in: header
          required: true
          schema: {type: string}
          description: "uses %s"
      responses:
        '200':
          description: ok
components:
  schemas:
    Token:
      type: object
      description: "holds %s"
      properties:
        token:
          type: string
          description: "%s"
""" % (SECRET, SECRET, SECRET, SECRET, SECRET)
        _, blocks = importers.parse("t.yaml", text, "t")
        dumped = json.dumps(blocks, ensure_ascii=False)
        self.assertNotIn(SECRET, dumped)
        self.assertEqual(secrets.find(dumped), [])
        self.assertIn("<redacted>", dumped)
        self.assertIn("summary: send <redacted>", blocks[0]["text"])
        self.assertEqual(blocks[0]["ident"], "send")

    def test_yaml_extension_and_yaml_holding_json(self):
        self.assertEqual(importers.detect("api.yml"), "openapi")
        yaml_text = """openapi: 3.0.3
info: {title: T, version: "1"}
paths:
  /ping:
    get:
      summary: ping
      responses: {'200': {description: ok}}
"""
        for rel in ("api.yaml", "api.yml"):
            headings, blocks = importers.parse(rel, yaml_text, "api")
            self.assertEqual(headings[0]["title"], "openapi")
            self.assertEqual(blocks[0]["ident"], "GET /ping")
        json_text = json.dumps({"openapi": "3.0.3", "info": {"title": "T", "version": "1"},
                                "paths": {"/ping": {"get": {"summary": "ping"}}}})
        headings, blocks = importers.parse("api.yaml", json_text, "api")
        self.assertEqual(headings[0]["title"], "openapi")
        self.assertIn("summary: ping", blocks[0]["text"])

    def test_validation_errors(self):
        cases = [
            ("", "empty document"),
            ("# only a comment\n", "empty document"),
            ("a: 1\n", "missing top-level 'openapi'"),
            ('openapi: "2.0"\ninfo: {}\npaths: {"/x": {get: {}}}\n', "unsupported 'openapi' version"),
            ('openapi: "4.0"\ninfo: {}\npaths: {"/x": {get: {}}}\n', "unsupported 'openapi' version"),
            ("openapi: 3.0.3\npaths: {}\n", "missing top-level 'info'"),
            ("openapi: 3.0.3\ninfo: []\npaths: {}\n", "'info' must be a mapping"),
            ("openapi: 3.0.3\ninfo: {}\n", "missing top-level 'paths'"),
            ("openapi: 3.0.3\ninfo: {}\npaths: []\n", "'paths' must be a mapping"),
            ("openapi: 3.0.3\ninfo: {}\npaths: {}\n", "no operations found"),
            ('openapi: 3.0.3\ninfo: {}\npaths: {"x/y": {get: {}}}\n', "must start with '/'"),
            ('openapi: 3.0.3\ninfo: {}\npaths: {"/x": []}\n', "path item for '/x'"),
            ('openapi: 3.0.3\ninfo: {}\npaths: {"/x": {get: "x"}}\n', "operation GET /x"),
            ('openapi: 3.0.3\ninfo: {}\npaths: {"/x": {connect: {}}}\n', "invalid method 'connect'"),
            ('openapi: 3.0.3\ninfo: {}\npaths: {"/x": {GET: {}}}\n', "invalid method 'GET'"),
            ('openapi: 3.0.3\ninfo: {}\npaths: {"/x": {get: {operationId: 7}}}\n', "operationId"),
            ('openapi: 3.0.3\ninfo: {}\npaths:\n  /x:\n    get:\n      parameters: {}\n',
             "parameters must be a list"),
            ('openapi: 3.0.3\ninfo: {}\npaths:\n  /x:\n    get:\n      responses: []\n',
             "responses must be a mapping"),
            ('openapi: 3.0.3\ninfo: {}\npaths:\n  /x:\n    get: {}\ncomponents: []\n',
             "'components' must be a mapping"),
            ('openapi: 3.0.3\ninfo: {}\npaths:\n  /x:\n    get: {}\ncomponents:\n  schemas: []\n',
             "'components.schemas' must be a mapping"),
            ('openapi: 3.0.3\ninfo: {}\npaths:\n  /x:\n    get: {}\ncomponents:\n  schemas:\n    Bad: "x"\n',
             "schema 'Bad'"),
        ]
        for text, fragment in cases:
            finding = error_of("t.yaml", text)
            self.assertEqual(finding.code, "I02", text)
            self.assertIn(fragment, finding.message, text)


class OpenApiJson(unittest.TestCase):

    def test_json_detection_lines_and_blocks(self):
        text = """{
  "openapi": "3.0.3",
  "info": {"title": "T", "version": "1"},
  "paths": {
    "/pets": {
      "get": {
        "operationId": "listPets",
        "summary": "List pets",
        "responses": {
          "200": {"description": "ok"}
        }
      }
    }
  },
  "components": {
    "schemas": {
      "Pet": {"type": "object"}
    }
  }
}
"""
        headings, blocks = importers.parse("api.json", text, "api")
        self.assertEqual(headings[0]["title"], "openapi")
        self.assertEqual([(b["kind"], b["ident"], b["line"], b["end"]) for b in blocks],
                         [("operation", "listPets", 6, 12), ("schema", "Pet", 17, 17)])
        self.assertIn("summary: List pets", blocks[0]["text"])

    def test_json_table_and_wrapper_still_use_json_table(self):
        _, array = importers.parse("rows.json", '[{"id": "T-1", "name": "x"}]', "rows")
        self.assertEqual(array[0]["kind"], "row")
        self.assertEqual(array[0]["title"], "table")
        self.assertEqual(array[0]["fields"], [["id", "T-1"], ["name", "x"]])
        _, wrapped = importers.parse("rows.json", '{"meta": {"v": 1}, "items": [{"id": "T-2"}]}', "rows")
        self.assertEqual([(b["kind"], b["ident"]) for b in wrapped], [("row", "T-2")])

    def test_json_openapi_structure_without_openapi_key_routes_to_validation(self):
        finding = error_of("api.json", '{"info": {"title": "T", "version": "1"}, "paths": {"/x": {"get": {}}}}')
        self.assertEqual(finding.code, "I02")
        self.assertIn("missing top-level 'openapi'", finding.message)
        finding = error_of("api.json", '{"openapi": "3.0.3", "info": {}, "paths": {"/x": {"connect": {}}}}')
        self.assertIn("invalid method 'connect'", finding.message)

    def test_json_openapi_errors(self):
        cases = [
            ('{"openapi": "3.0.3", "openapi": "3.1.0", "info": {}, "paths": {"/x": {"get": {}}}}',
             "duplicate object key"),
            ('{"openapi": "3.0.3", "info": {}, "paths": {"/x": {"get": {"x": 1e999}}}}',
             "not finite"),
            ('{"openapi": "3.0.3", "info": {}, "paths": {"/x": {"get": {"summary": "\\ud800"}}}}',
             "unpaired Unicode surrogate"),
            ('{"openapi": "3.0.3", "info": {}, "paths": {"/x": {"get": {}}}', "invalid JSON"),
        ]
        for text, fragment in cases:
            finding = error_of("api.json", text)
            self.assertEqual(finding.code, "I02", text)
            self.assertIn(fragment, finding.message, text)


class OpenApiAnchoring(unittest.TestCase):

    def register(self, root, rel, text, kind="spec", alias="api"):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        done = intake.register(root, path, kind, alias)
        record = json.loads((root / ".ordexa" / "sources" / (done["alias"] + ".json")).read_text("utf-8"))
        return done, record

    def doc(self, send_summary="Send", send_response="accepted", status_summary="Status",
            user_desc="user v1", extra=False, drop_error=False):
        extra_text = ""
        if extra:
            extra_text = """  /extra:
    post:
      operationId: create
      summary: Extra
      responses:
        '201':
          description: made
"""
        error_text = "" if drop_error else """    Error:
      type: object
      properties:
        code:
          type: string
"""
        return """openapi: 3.0.3
info:
  title: Test API
  version: "1"
paths:
  /notify:
    post:
      operationId: send
      summary: %s
      responses:
        '202':
          description: %s
  /status:
    get:
      summary: %s
      responses:
        '200':
          description: ok
%scomponents:
  schemas:
    User:
      type: object
      description: %s
      properties:
        id:
          type: string
    Other:
      type: string
%s""" % (send_summary, send_response, status_summary, extra_text, user_desc, error_text)

    def test_edit_add_delete_keeps_ids_and_reports_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first, old = self.register(root, "docs/api.yaml", self.doc())
            old_ids = {b["ident"]: b["id"] for b in old["blocks"]}
            self.assertEqual((first["blocks"], first["new"], first["changed"]), (5, 5, 0))
            done, new = self.register(root, "docs/api.yaml", self.doc(
                send_summary="Send v2", send_response="accepted v2", status_summary="Status v2",
                user_desc="user v2", extra=True, drop_error=True))
            new_ids = {b["ident"]: b["id"] for b in new["blocks"]}
            self.assertEqual((done["blocks"], done["new"], done["changed"], done["anchored"], done["moved"],
                              done["lost"]), (5, 4, 4, 3, 0, 1))
            self.assertEqual(new_ids["Other"], old_ids["Other"])
            for ident in ("send", "GET /status", "User"):
                self.assertNotEqual(new_ids[ident], old_ids[ident], ident)
            self.assertIn("create", new_ids)
            self.assertNotIn("Error", new_ids)
            changed = {c["ident"]: c for c in new["changed"]}
            self.assertEqual((changed["send"]["how"], changed["send"]["successor"]),
                             ("id send", new_ids["send"]))
            self.assertEqual((changed["GET /status"]["how"], changed["GET /status"]["successor"]),
                             ("id GET /status", new_ids["GET /status"]))
            self.assertEqual((changed["User"]["how"], changed["User"]["successor"]),
                             ("id User", new_ids["User"]))
            self.assertEqual((changed["Error"]["how"], changed["Error"]["successor"]), ("deleted", None))
            self.assertEqual(changed["send"]["at"], new["sha256"])
            since = {b["ident"]: b["since"] for b in new["blocks"]}
            self.assertEqual(since["Other"], old["sha256"])
            self.assertEqual(since["send"], new["sha256"])
            again, last = self.register(root, "docs/api.yaml", self.doc(
                send_summary="Send v2", send_response="accepted v2", status_summary="Status v2",
                user_desc="user v2", extra=True, drop_error=True))
            self.assertEqual((again["new"], again["changed"]), (0, 0))
            self.assertEqual({b["ident"]: b["id"] for b in last["blocks"]}, new_ids)

    def test_operation_identity_change_is_deleted_and_new(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first = """openapi: 3.0.3
info: {title: T, version: "1"}
paths:
  /x:
    get:
      operationId: oldName
      summary: same
      responses: {'200': {description: ok}}
"""
            second = first.replace("oldName", "newName")
            _, old = self.register(root, "docs/api.yaml", first)
            done, new = self.register(root, "docs/api.yaml", second)
            self.assertEqual((done["new"], done["changed"], done["anchored"], done["lost"]), (1, 1, 0, 1))
            self.assertEqual(new["changed"][0]["how"], "deleted")
            self.assertNotEqual(new["blocks"][0]["id"], old["blocks"][0]["id"])

    def test_bad_update_leaves_registry_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.register(root, "docs/api.yaml", self.doc())
            path = root / ".ordexa" / "sources" / "api.json"
            before = path.read_bytes()
            for text, fragment in [("openapi: 3.0.3\ninfo: {}\n", "missing top-level 'paths'"),
                                   ("openapi: 3.0.3\nopenapi: 3.0.3\n", "duplicate key 'openapi'"),
                                   ("openapi: 3.0.3\ninfo: {}\npaths: {/x: {connect: {}}}\n",
                                    "invalid method 'connect'")]:
                (root / "docs" / "api.yaml").write_text(text, encoding="utf-8")
                with self.assertRaises(OrdexaError) as cm:
                    intake.register(root, root / "docs" / "api.yaml", "spec")
                self.assertEqual(cm.exception.findings[0].code, "I02")
                self.assertIn(fragment, cm.exception.findings[0].message)
                self.assertEqual(path.read_bytes(), before)


class OpenApiCli(ProjectCase):
    """Real CLI flows: init -> intake -> blocks -> ledger/verify/scope -> re-register -> bad files."""

    def setUp(self):
        super().setUp()
        self.ordexa("init", expect=0)

    def source(self, alias):
        return json.loads((self.root / ".ordexa" / "sources" / (alias + ".json")).read_text("utf-8"))

    def ids_by_ident(self, alias):
        return {b["ident"]: b["id"] for b in self.source(alias)["blocks"]}

    def test_yaml_reference_fixture_end_to_end(self):
        self.write("docs/api.yaml", FIXTURE.read_text(encoding="utf-8"))
        out = self.ordexa("intake", "add", "docs/api.yaml", "--kind", "spec", expect=0)[1]
        self.assertIn("Registered docs/api.yaml as 'api': 6 blocks (6 new, 0 changed)", out)
        source = self.source("api")
        heading = "api#" + source["headings"][0]["heading"]
        listing = self.ordexa("intake", "blocks", expect=0)[1]
        self.assertIn("[{}] openapi (line 1)".format(heading), listing)
        self.assertIn("docs/api.yaml:14  method: POST | path: /v1/notifications", listing)
        self.assertIn("docs/api.yaml:81  method: GET | path: /v1/notifications/{id}", listing)
        self.assertIn("docs/api.yaml:116  name: NotificationRequest", listing)
        self.assertIn("docs/api.yaml:194  name: Error", listing)
        uncovered = self.ordexa("verify", expect=1)[1]
        self.assertIn("E05 docs/api.yaml:14", uncovered)
        self.assertIn("E05 docs/api.yaml:116", uncovered)
        ids = self.ids_by_ident("api")
        exclusions = [{"kind": "exclusion", "block": ids[name], "reason": "schema " + name}
                      for name in ("NotificationRequest", "NotificationAccepted", "NotificationStatus", "Error")]
        self.add([
            {"kind": "requirement", "as": "r1", "source_ids": ["POST /v1/notifications"],
             "blocks": [ids["POST /v1/notifications"]], "priority": "MUST",
             "statement": "summary: 发送一条邮件或短信通知"},
            {"kind": "scenario", "requirement": "@r1", "title": "send notification", "layer": "unit"},
            {"kind": "requirement", "as": "r2", "source_ids": ["GET /v1/notifications/{id}"],
             "blocks": [ids["GET /v1/notifications/{id}"]], "priority": "MUST", "statement": "查询发送状态"},
            {"kind": "scenario", "requirement": "@r2", "title": "query status", "layer": "unit"},
        ] + exclusions)
        out = self.ordexa("verify", expect=0)[1]
        self.assertNotIn("E05", out)
        self.assertIn("O08", out)
        self.assertIn("excerpt", out)
        self.assertEqual(self.ordexa("intake", "blocks", "--uncovered", expect=0)[1].strip(), "")
        self.ordexa("plan", "--scope", expect=0)
        scope = (self.root / "plan" / "SCOPE.md").read_text("utf-8")
        self.assertIn("覆盖：共 6 个块：需求引用 2，外部引用 0，待定问题引用 0，排除 4，未覆盖 0。", scope)
        self.assertIn("schema NotificationRequest", scope)

    def test_json_openapi_reregistration_and_table_dispatch(self):
        def api(old):
            paths = {
                "/pets": {"get": {"operationId": "listPets", "summary": "List pets" if old else "List pets v2",
                                  "responses": {"200": {"description": "ok" if old else "ok v2"}}}},
                "/pets/{id}": {},
            }
            if old:
                paths["/pets"]["post"] = {"operationId": "createPet", "summary": "Create pet",
                                          "responses": {"201": {"description": "made"}}}
                paths["/pets/{id}"]["delete"] = {"operationId": "deletePet", "summary": "Delete pet",
                                                 "responses": {"204": {"description": "gone"}}}
            else:
                paths["/pets"]["post"] = {"operationId": "createPet", "summary": "Create pet v2",
                                          "responses": {"201": {"description": "made"}}}
                paths["/pets/{id}"]["put"] = {"operationId": "updatePet", "summary": "Update pet",
                                              "responses": {"200": {"description": "updated"}}}
            schemas = {"Pet": {"type": "object", "description": "pet v1" if old else "pet v2"},
                       "Error": {"type": "object", "description": "err"}}
            if not old:
                schemas["Extra"] = {"type": "string"}
            return json.dumps({"openapi": "3.0.3", "info": {"title": "Pets", "version": "1"},
                               "paths": paths, "components": {"schemas": schemas}}, ensure_ascii=False, indent=2)

        old_doc = api(True)
        self.write("docs/api.json", old_doc + "\n")
        out = self.ordexa("intake", "add", "docs/api.json", "--kind", "spec", expect=0)[1]
        self.assertIn("Registered docs/api.json as 'api': 5 blocks (5 new, 0 changed)", out)
        old = self.source("api")
        old_ids = {b["ident"]: b["id"] for b in old["blocks"]}
        self.assertEqual(self.source("api")["headings"][0]["title"], "openapi")
        listing = self.ordexa("intake", "blocks", "--source", "api", expect=0)[1]
        self.assertIn("openapi (line 1)", listing)
        self.assertIn("docs/api.json:{}  method: GET | path: /pets".format(old["blocks"][0]["line"]), listing)

        new_doc = api(False)
        self.write("docs/api.json", new_doc + "\n")
        out = self.ordexa("intake", "add", "docs/api.json", "--kind", "spec", expect=0)[1]
        self.assertIn("Registered docs/api.json as 'api': 6 blocks (5 new, 4 changed: 3 anchored, 0 moved, "
                      "1 without anchor)", out)
        new = self.source("api")
        new_ids = {b["ident"]: b["id"] for b in new["blocks"]}
        self.assertEqual(new_ids["Error"], old_ids["Error"])
        for ident in ("listPets", "createPet", "Pet"):
            self.assertNotEqual(new_ids[ident], old_ids[ident], ident)
        self.assertIn("updatePet", new_ids)
        self.assertNotIn("deletePet", new_ids)
        changed = {c["ident"]: c for c in new["changed"]}
        self.assertEqual((changed["listPets"]["how"], changed["listPets"]["successor"]),
                         ("id listPets", new_ids["listPets"]))
        self.assertEqual((changed["createPet"]["how"], changed["createPet"]["successor"]),
                         ("id createPet", new_ids["createPet"]))
        self.assertEqual((changed["Pet"]["how"], changed["Pet"]["successor"]), ("id Pet", new_ids["Pet"]))
        self.assertEqual((changed["deletePet"]["how"], changed["deletePet"]["successor"]), ("deleted", None))
        self.assertEqual(next(b["since"] for b in new["blocks"] if b["ident"] == "Error"), old["sha256"])
        self.assertEqual(next(b["since"] for b in new["blocks"] if b["ident"] == "listPets"), new["sha256"])
        listing = self.ordexa("intake", "blocks", "--source", "api", expect=0)[1]
        self.assertIn("method: PUT | path: /pets/{id} | operationId: updatePet", listing)
        self.assertNotIn("Delete pet", listing)

        self.write("docs/rows.json", '[{"id": "T-1", "name": "x"}]\n')
        out = self.ordexa("intake", "add", "docs/rows.json", "--kind", "spec", expect=0)[1]
        self.assertIn("Registered docs/rows.json as 'rows': 1 blocks (1 new, 0 changed)", out)
        self.assertEqual(self.source("rows")["blocks"][0]["title"], "table")
        self.assertEqual(self.source("rows")["blocks"][0]["kind"], "row")
        self.write("docs/wrap.json", '{"items": [{"id": "T-2"}]}\n')
        self.ordexa("intake", "add", "docs/wrap.json", "--kind", "spec", expect=0)
        self.assertEqual(self.source("wrap")["blocks"][0]["title"], "table")
        self.assertEqual(self.source("wrap")["blocks"][0]["fields"], [["id", "T-2"]])

        registry = self.root / ".ordexa" / "sources"
        before = (registry / "api.json").read_bytes()
        bad = [
            ("docs/bad.yaml", "openapi: 3.0.3\npaths: {}\n", "missing top-level 'info'"),
            ("docs/bad2.yaml", "openapi: 3.0.3\ninfo: {}\npaths:\n  /x:\n    connect: {}\n",
             "invalid method 'connect'"),
            ("docs/bad3.yaml", "a: 1\na: 2\n", "duplicate key 'a'"),
            ("docs/bad.json", '{"openapi": "3.0.3", "info": {}, "paths": {"/x": {"connect": {}}}}',
             "invalid method 'connect'"),
        ]
        for name, text, fragment in bad:
            self.write(name, text)
            code, out = self.ordexa("intake", "add", name, "--kind", "spec")
            self.assertEqual(code, 1, name + " " + out)
            self.assertIn("I02", out, name)
            self.assertIn(fragment, out, name)
        self.write("docs/api.json", '{"openapi": "3.0.3", "info": {}}\n')
        code, out = self.ordexa("intake", "add", "docs/api.json", "--kind", "spec")
        self.assertEqual(code, 1, out)
        self.assertIn("missing top-level 'paths'", out)
        self.assertEqual((registry / "api.json").read_bytes(), before)
        self.assertEqual(sorted(p.name for p in registry.glob("*.json")),
                         ["api.json", "rows.json", "wrap.json"])

    def test_heading_exclusion_and_markdown_csv_regression(self):
        self.write("docs/ping.yml", """openapi: 3.0.3
info: {title: Ping, version: "1"}
paths:
  /ping:
    get:
      summary: ping
      responses: {'200': {description: ok}}
""")
        out = self.ordexa("intake", "add", "docs/ping.yml", "--kind", "spec", expect=0)[1]
        self.assertIn("Registered docs/ping.yml as 'ping': 1 blocks (1 new, 0 changed)", out)
        heading = "ping#" + self.source("ping")["headings"][0]["heading"]
        self.add([{"kind": "exclusion", "heading": heading, "reason": "whole API excluded"}])
        self.assertNotIn("E05", self.ordexa("verify", expect=0)[1])
        self.assertEqual(self.ordexa("intake", "blocks", "--uncovered", expect=0)[1].strip(), "")
        self.ordexa("plan", "--scope", expect=0)
        scope = (self.root / "plan" / "SCOPE.md").read_text("utf-8")
        self.assertIn(heading, scope)
        self.assertIn("(openapi)", scope)
        self.assertIn("whole API excluded", scope)

        self.write("docs/PRD.md", "# Notes\n\n## 1. Rules\n\n- MUST R1：Users can add a note.\n")
        out = self.ordexa("intake", "add", "docs/PRD.md", "--kind", "prd", expect=0)[1]
        self.assertIn("Registered docs/PRD.md as 'prd':", out)
        self.assertTrue(all("fields" not in b for b in self.source("prd")["blocks"]))
        self.write("docs/sla.csv", "编号,分类,响应时限\nSLA-01,打印机,4小时\n")
        out = self.ordexa("intake", "add", "docs/sla.csv", "--kind", "prd", expect=0)[1]
        self.assertIn("Registered docs/sla.csv as 'sla': 1 blocks (1 new, 0 changed)", out)
        row = self.source("sla")["blocks"][0]
        self.assertEqual((row["kind"], row["title"], row["ident"]), ("row", "table", "SLA-01"))
        self.assertEqual(row["fields"], [["编号", "SLA-01"], ["分类", "打印机"], ["响应时限", "4小时"]])


if __name__ == "__main__":
    unittest.main()
