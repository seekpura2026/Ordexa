"""P3-final1 YAML features (docs/design/P3-importers.md §10): anchors/aliases, merge keys, core tags, multi-doc."""
import sys
import unittest

from support import REPO

sys.path.insert(0, str(REPO))
from ordexa import importers, openapi  # noqa: E402
from ordexa.errors import OrdexaError  # noqa: E402


def error_of(rel, text):
    try:
        openapi.yaml_load_all(rel, text)
    except OrdexaError as exc:
        return exc.findings[0]
    raise AssertionError("expected I02 for " + repr(text))


class AnchorsAliases(unittest.TestCase):

    def test_scalar_mapping_sequence_and_deep_copy(self):
        text = """scalar: &s hello
copy_s: *s
mapping: &m
  a: 1
  nested:
    b: 2
copy_m: *m
seq: &q
  - one
  - two
copy_q: *q
empty: &n
null_copy: *n
integer: &i 7
copy_i: *i
flow: [&f 10, *f, {k: &k value}, *k]
"""
        value = openapi.yaml_load("t.yaml", text)
        self.assertEqual(value["scalar"], "hello")
        self.assertEqual(value["copy_s"], "hello")
        self.assertEqual(value["mapping"], {"a": 1, "nested": {"b": 2}})
        self.assertEqual(value["copy_m"], value["mapping"])
        self.assertIsNot(value["copy_m"], value["mapping"])
        value["copy_m"]["nested"]["b"] = 99
        self.assertEqual(value["mapping"]["nested"]["b"], 2)
        self.assertEqual(value["copy_q"], ["one", "two"])
        value["copy_q"].append("three")
        self.assertEqual(value["seq"], ["one", "two"])
        self.assertIsNone(value["null_copy"])
        self.assertEqual(value["copy_i"], 7)
        self.assertEqual(value["flow"], [10, 10, {"k": "value"}, "value"])

    def test_sequence_items_and_flow_anchors(self):
        text = """items:
  - &a first
  - *a
  - &b
    k: 1
  - *b
  - &c [1, {x: &d 2}]
  - *c
  - *d
  - &e {m: 1}
  - *e
flow: {x: &f 10, y: *f, z: [&g val, *g]}
"""
        value = openapi.yaml_load_all("t.yaml", text)[0]
        self.assertEqual(value["items"][1], "first")
        self.assertEqual(value["items"][3], {"k": 1})
        self.assertEqual(value["items"][5], [1, {"x": 2}])
        self.assertEqual(value["items"][6], 2)
        self.assertEqual(value["items"][7], {"m": 1})
        self.assertEqual(value["items"][8], {"m": 1})
        self.assertEqual(value["flow"], {"x": 10, "y": 10, "z": ["val", "val"]})

    def test_anchor_and_alias_errors(self):
        cases = [
            ("a: *missing\n", "unknown alias '*missing'", "line 1"),
            ("a: &x 1\nb: &x 2\n", "duplicate anchor '&x'", "line 2"),
            ("a: {x: &v 1, y: &v 2}\n", "duplicate anchor '&v'", "line 1"),
            ("a: [*x, &x 1]\n", "unknown alias '*x'", "line 1"),
            ("a: *x extra\n", "invalid alias", "line 1"),
            ("a: &\n", "malformed anchor or tag", "line 1"),
            ("a: &x\nb: *x\n", None, None),
        ]
        for text, fragment, line in cases:
            if fragment is None:
                self.assertEqual(openapi.yaml_load("t.yaml", text), {"a": None, "b": None})
                continue
            finding = error_of("t.yaml", text)
            self.assertEqual(finding.code, "I02")
            self.assertEqual(finding.location, "t.yaml")
            self.assertIn(fragment, finding.message)
            self.assertIn(line, finding.message)


class MergeKeys(unittest.TestCase):

    def test_single_list_explicit_override_order_and_flow(self):
        text = """base: &base
  host: localhost
  port: 80
tls: &tls {secure: true, port: 443}
svc:
  <<: *base
  port: 8080
  name: api
order:
  <<: [*base, *tls]
  secure: false
pre:
  port: 1
  <<: *base
seqmerge:
  <<:
    - *base
    - *tls
flow: {<<: *base, port: 9, extra: 1}
inline:
  <<: {a: 1}
  b: 2
"""
        value = openapi.yaml_load("t.yaml", text)
        self.assertEqual(value["svc"], {"port": 8080, "host": "localhost", "name": "api"})
        self.assertEqual(value["order"], {"secure": False, "host": "localhost", "port": 80})
        self.assertEqual(value["pre"], {"port": 1, "host": "localhost"})
        self.assertEqual(value["seqmerge"], {"host": "localhost", "port": 80, "secure": True})
        self.assertEqual(value["flow"], {"port": 9, "host": "localhost", "extra": 1})
        self.assertEqual(value["inline"], {"b": 2, "a": 1})

    def test_merge_errors_and_duplicate_explicit_key(self):
        cases = [
            ("a:\n  <<: 1\n", "merge key '<<'", "line 2"),
            ("a:\n  <<: [1]\n", "sequence items must be mappings", "line 2"),
            ("x: &x {a: 1}\ny:\n  <<: *x\n  <<: *x\n", "duplicate merge key", "line 4"),
            ("x: &x {a: 1}\ny:\n  <<: *x\n  a: 1\n  a: 2\n", "duplicate key 'a'", "line 5"),
            ("a: {<<: 1}\n", "merge key '<<'", "line 1"),
        ]
        for text, fragment, line in cases:
            finding = error_of("t.yaml", text)
            self.assertEqual(finding.code, "I02")
            self.assertIn(fragment, finding.message)
            self.assertIn(line, finding.message)

    def test_merge_in_openapi_operations_and_schemas(self):
        text = """openapi: 3.0.3
info: {title: T, version: "1"}
paths:
  /ping:
    get:
      <<: &operation
        summary: ping
        responses: {'200': {description: ok}}
      operationId: ping
components:
  schemas:
    Base: &base
      type: object
      description: base
    Derived:
      <<: *base
      description: derived
"""
        _, blocks = importers.parse("api.yaml", text, "api")
        by_ident = {b["ident"]: b for b in blocks}
        self.assertEqual(by_ident["ping"]["ident_kind"], "operation")
        fields = dict(by_ident["ping"]["fields"])
        self.assertEqual(fields["summary"], "ping")
        self.assertEqual(fields["operationId"], "ping")
        self.assertIn("response 200", fields)
        derived = dict(by_ident["Derived"]["fields"])
        self.assertEqual(derived["type"], "object")
        self.assertEqual(derived["description"], "derived")


class CoreTags(unittest.TestCase):

    def test_core_tags_convert(self):
        text = """s1: !!str 1
s2: !!str true
s3: !!str null
s4: !!str "raw"
i1: !!int "42"
i2: !!int 7
f1: !!float "1.5"
f2: !!float 2
b1: !!bool "true"
b2: !!bool false
n1: !!null ~
n2: !!null null
m1: !!map {a: 1}
m2: !!map
  b: 2
q1: !!seq [1, 2]
q2: !!seq
  - x
tag_and_anchor: &ta !!str 99
copy: *ta
anchored_tag: !!int &tb "8"
copy2: *tb
"""
        value = openapi.yaml_load("t.yaml", text)
        self.assertEqual((value["s1"], value["s2"], value["s3"], value["s4"]), ("1", "true", "null", "raw"))
        self.assertEqual((value["i1"], value["i2"]), (42, 7))
        self.assertEqual((value["f1"], value["f2"]), (1.5, 2.0))
        self.assertEqual((value["b1"], value["b2"]), (True, False))
        self.assertIsNone(value["n1"])
        self.assertIsNone(value["n2"])
        self.assertEqual(value["m1"], {"a": 1})
        self.assertEqual(value["m2"], {"b": 2})
        self.assertEqual(value["q1"], [1, 2])
        self.assertEqual(value["q2"], ["x"])
        self.assertEqual((value["tag_and_anchor"], value["copy"]), ("99", "99"))
        self.assertEqual((value["anchored_tag"], value["copy2"]), (8, 8))

    def test_tag_errors_and_unknown_tag(self):
        cases = [
            ("a: !!int \"x\"\n", "tag !!int", "line 1"),
            ("a: !!int 1.5\n", "tag !!int", "line 1"),
            ("a: !!float \"x\"\n", "tag !!float", "line 1"),
            ("a: !!bool 1\n", "tag !!bool", "line 1"),
            ("a: !!null foo\n", "tag !!null", "line 1"),
            ("a: !!str [1]\n", "tag !!str", "line 1"),
            ("a: !!map [1]\n", "tag !!map", "line 1"),
            ("a: !!seq {x: 1}\n", "tag !!seq", "line 1"),
            ("a: !!unknown 1\n", "unknown YAML tag '!!unknown'", "line 1"),
            ("a: !custom 1\n", "unknown YAML tag '!custom'", "line 1"),
            ("a: !!str &s 1\nb: &s 2\n", "duplicate anchor", "line 2"),
        ]
        for text, fragment, line in cases:
            finding = error_of("t.yaml", text)
            self.assertEqual(finding.code, "I02")
            self.assertIn(fragment, finding.message)
            self.assertIn(line, finding.message)


class MultiDocument(unittest.TestCase):

    def test_load_all_documents_end_marker_and_empty_input(self):
        self.assertEqual(openapi.yaml_load_all("t.yaml", ""), [])
        self.assertEqual(openapi.yaml_load_all("t.yaml", "# only comments\n\n"), [])
        self.assertEqual(openapi.yaml_load_all("t.yaml", "a: 1\n"), [{"a": 1}])
        text = "---\na: 1\n---\nb: 2\n...\n---\nc: 3\n"
        self.assertEqual(openapi.yaml_load_all("t.yaml", text), [{"a": 1}, {"b": 2}, {"c": 3}])
        self.assertEqual(openapi.yaml_load("t.yaml", "\ufeffa: 1\n"), {"a": 1})
        self.assertIsNone(openapi.yaml_load("t.yaml", "# nothing\n"))
        with self.assertRaises(OrdexaError) as cm:
            openapi.yaml_load("t.yaml", "---\na: 1\n---\nb: 2\n")
        self.assertEqual(cm.exception.findings[0].code, "I02")
        self.assertIn("multiple YAML documents", cm.exception.findings[0].message)

    def test_anchor_scope_resets_per_document(self):
        text = "---\na: &x 1\n---\nb: *x\n"
        finding = error_of("t.yaml", text)
        self.assertIn("unknown alias '*x'", finding.message)
        self.assertIn("line 4", finding.message)
        text = "---\na: &x 1\n---\nb: &x 2\nc: *x\n"
        self.assertEqual(openapi.yaml_load_all("t.yaml", text), [{"a": 1}, {"b": 2, "c": 2}])
        text = "---\na: &x {k: 1}\n---\nb: &x {k: 2}\nc: *x\n"
        self.assertEqual(openapi.yaml_load_all("t.yaml", text), [{"a": {"k": 1}}, {"b": {"k": 2}, "c": {"k": 2}}])

    def test_empty_documents_fail_with_line(self):
        cases = [
            ("---\n---\na: 1\n", "empty YAML document", "line 2"),
            ("---\n", "empty YAML document", "line 1"),
            ("a: 1\n---\n", "empty YAML document", "line 2"),
            ("a: 1\n---\n---\nb: 2\n", "empty YAML document", "line 3"),
        ]
        for text, fragment, line in cases:
            finding = error_of("t.yaml", text)
            self.assertEqual(finding.code, "I02")
            self.assertIn(fragment, finding.message)
            self.assertIn(line, finding.message)

    def test_openapi_parse_merges_top_level_keys_in_order(self):
        text = """--- # first
openapi: 3.0.3
info: {title: T, version: "1"}
--- # second
paths:
  /ping:
    get:
      operationId: ping
      summary: pong
      responses: {'200': {description: ok}}
components:
  schemas:
    Pong: &pong
      type: object
      properties:
        id: {type: string}
    Copy:
      <<: *pong
      description: copied
"""
        headings, blocks = importers.parse("api.yaml", text, "api")
        self.assertEqual(headings[0]["title"], "openapi")
        self.assertEqual([b["ident"] for b in blocks], ["ping", "Pong", "Copy"])
        ping = dict(blocks[0]["fields"])
        self.assertEqual(ping["summary"], "pong")
        copy = dict(blocks[2]["fields"])
        self.assertEqual(copy["type"], "object")
        self.assertEqual(copy["description"], "copied")
        self.assertIn("property id", copy)

    def test_openapi_multidoc_errors(self):
        dup = """---
openapi: 3.0.3
info: {title: T, version: "1"}
paths: {}
---
paths: {}
"""
        with self.assertRaises(OrdexaError) as cm:
            importers.parse("api.yaml", dup, "api")
        finding = cm.exception.findings[0]
        self.assertEqual(finding.code, "I02")
        self.assertIn("duplicate top-level key 'paths'", finding.message)
        self.assertIn("YAML document 2", finding.message)
        self.assertIn("line 6", finding.message)
        nonmap = """---
openapi: 3.0.3
info: {title: T, version: "1"}
paths: {}
---
- x
"""
        with self.assertRaises(OrdexaError) as cm:
            importers.parse("api.yaml", nonmap, "api")
        finding = cm.exception.findings[0]
        self.assertEqual(finding.code, "I02")
        self.assertIn("YAML document 2", finding.message)
        self.assertIn("must be a mapping", finding.message)
        self.assertIn("found a list", finding.message)
        with self.assertRaises(OrdexaError) as cm:
            importers.parse("api.yaml", "---\n---\nopenapi: 3.0.3\n", "api")
        self.assertIn("empty YAML document", cm.exception.findings[0].message)
        with self.assertRaises(OrdexaError) as cm:
            importers.parse("api.yaml", "- a\n- b\n", "api")
        self.assertIn("top level must be a mapping", cm.exception.findings[0].message)

    def test_retained_unsupported_yaml_features(self):
        cases = [
            ("? a\n: b\n", "explicit mapping keys", "line 1"),
            ("- - a\n", "nested sequence", "line 1"),
            ("%YAML 1.2\n---\na: 1\n", "directives", "line 1"),
            ("--- {a: 1}\n", "inline documents are not supported", "line 1"),
            ("a: \"one\n  two\"\n", "unclosed double-quoted string", "line 1"),
            ("a: [1,\n  2]\n", "unclosed flow sequence", "line 1"),
            ("a: one\n  two\n", "indentation", "line 2"),
        ]
        for text, fragment, line in cases:
            finding = error_of("t.yaml", text)
            self.assertEqual(finding.code, "I02")
            self.assertIn(fragment, finding.message)
            self.assertIn(line, finding.message)


if __name__ == "__main__":
    unittest.main()
