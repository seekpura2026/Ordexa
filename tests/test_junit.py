"""P3-3 stage A: strict JUnit XML parser and hygiene checks (docs/design/P3-adapters.md)."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ordexa import junit  # noqa: E402
from ordexa.junit import JunitError  # noqa: E402

SECRET = "AKIA" + "ABCDEFGHIJKLMNOP"


def suite(*cases, attrs=""):
    return '<testsuite name="s"{}>{}</testsuite>'.format(attrs, "".join(cases))


def case(name, body="", cls="tests.test_x", time=None, extra=""):
    attr = 'classname="{}" name="{}"'.format(cls, name)
    if time is not None:
        attr += ' time="{}"'.format(time)
    if extra:
        attr += " " + extra
    return "<testcase {}{}>{}</testcase>".format(attr, "", body) if body else "<testcase {}/>".format(attr)


def error_of(test, data, fragment=None, **kwargs):
    with test.assertRaises(JunitError) as cm:
        junit.parse_report(data, **kwargs)
    if fragment:
        test.assertIn(fragment, str(cm.exception))
    return str(cm.exception)


class NormalReports(unittest.TestCase):

    def test_full_report_statuses_counts_and_fields(self):
        xml = ("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
               "<testsuites name=\"all\" tests=\"5\" time=\"3.5\">\n"
               "  <testsuite name=\"unit\" tests=\"5\">\n"
               "    <testcase classname=\"tests.test_login\" name=\"test_ok [SC-0012]\" time=\"0.5\"/>\n"
               "    <testcase classname=\"tests.test_login\" name=\"test_bad [SC-0013]\" time=\"1.25\">\n"
               "      <failure message=\"assert 1 == 2\" type=\"AssertionError\">trace line\nmore</failure>\n"
               "    </testcase>\n"
               "    <testcase classname=\"tests.test_login\" name=\"test_err [SC-0014]\">\n"
               "      <error message=\"ImportError: missing\" type=\"ImportError\">stack body</error>\n"
               "    </testcase>\n"
               "    <testcase classname=\"tests.test_login\" name=\"test_skip [SC-0015]\">\n"
               "      <skipped message=\"not ready\">reason text</skipped>\n"
               "    </testcase>\n"
               "    <testcase classname=\"tests.test_other\" name=\"test_extra\" time=\"0.1\"/>\n"
               "  </testsuite>\n"
               "</testsuites>\n")
        report = junit.parse_report(xml)
        counts = {"passed": 2, "failed": 1, "error": 1, "skipped": 1, "total": 5, "tokens": 4,
                  "untracked": 1, "duplicates": 0}
        self.assertEqual(report["counts"], counts)
        self.assertEqual(sorted(report["by_token"]), ["SC_0012", "SC_0013", "SC_0014", "SC_0015"])
        self.assertEqual(report["duplicates"], {})
        self.assertEqual([c["name"] for c in report["untracked"]], ["test_extra"])
        self.assertEqual(report["skipped_tokens"], ["SC_0015"])
        ok = report["by_token"]["SC_0012"]
        self.assertEqual((ok["name"], ok["classname"], ok["time"], ok["status"], ok["token"]),
                         ("test_ok [SC-0012]", "tests.test_login", 0.5, "passed", "SC_0012"))
        self.assertEqual((ok["message"], ok["text"], ok["type"]), (None, None, None))
        bad = report["by_token"]["SC_0013"]
        self.assertEqual((bad["status"], bad["token"], bad["time"]), ("failed", "SC_0013", 1.25))
        self.assertEqual(bad["message"], "assert 1 == 2")
        self.assertEqual(bad["text"], "trace line\nmore")
        self.assertEqual(bad["type"], "AssertionError")
        err = report["by_token"]["SC_0014"]
        self.assertEqual((err["status"], err["type"], err["time"]), ("error", "ImportError", None))
        skipped = report["by_token"]["SC_0015"]
        self.assertEqual((skipped["status"], skipped["message"], skipped["text"]),
                         ("skipped", "not ready", "reason text"))
        self.assertEqual(report["cases"][0]["classname"], "tests.test_login")

    def test_single_suite_nested_suites_and_namespaces(self):
        single = '<testsuite><testcase name="one [SC-0001]" classname="m"/></testsuite>'
        report = junit.parse_report(single)
        self.assertEqual(list(report["by_token"]), ["SC_0001"])
        nested = ("<testsuites xmlns=\"urn:junit\">"
                  "<!-- ignored metadata -->"
                  "<testsuite name=\"outer\">"
                  "<testsuite name=\"inner\">"
                  "<testcase time=\"0.1\" name=\"中文测试 [sc-0042]\" classname=\"套件.模块\"/>"
                  "</testsuite>"
                  "<testsuite name=\"inner2\"/>"
                  "<testcase name=\"second [SC_0043]\" classname=\"套件.模块\"/>"
                  "</testsuite></testsuites>")
        report = junit.parse_report(nested)
        self.assertEqual(sorted(report["by_token"]), ["SC_0042", "SC_0043"])
        self.assertEqual(report["by_token"]["SC_0042"]["classname"], "套件.模块")
        self.assertEqual(report["counts"]["total"], 2)
        self.assertEqual(report["counts"]["passed"], 2)
        prefixed = ("<j:testsuites xmlns:j=\"urn:x\"><j:testsuite>"
                    "<j:testcase name=\"p [SC-0009]\" classname=\"m\"/></j:testsuite></j:testsuites>")
        report = junit.parse_report(prefixed)
        self.assertEqual(list(report["by_token"]), ["SC_0009"])
        self.assertEqual(report["by_token"]["SC_0009"]["classname"], "m")

    def test_parameterized_outcomes_are_separate_cases(self):
        xml = suite(case("check [a]", cls="t"), case("check [b]", cls="t"),
                    case("check [c]", cls="t", body="<failure message=\"bad\"/>"))
        report = junit.parse_report(xml)
        self.assertEqual(report["counts"]["total"], 3)
        self.assertEqual(len(report["untracked"]), 3)
        self.assertEqual(report["counts"]["failed"], 1)
        self.assertEqual(report["by_token"], {})

    def test_attribute_order_is_irrelevant(self):
        xml = ("<testsuite><testcase time=\"2\" classname=\"c\" name=\"a [SC-0001]\"/>"
               "<testcase name=\"b [SC-0002]\" time=\"bad\" classname=\"c\"/></testsuite>")
        report = junit.parse_report(xml)
        self.assertEqual(report["by_token"]["SC_0001"]["time"], 2.0)
        self.assertIsNone(report["by_token"]["SC_0002"]["time"])

    def test_unknown_elements_are_ignored(self):
        xml = ("<testsuite><properties><property name=\"k\" value=\"v\"/></properties>"
               "<testcase name=\"a [SC-0001]\"><system-out><failure/></system-out></testcase>"
               "<system-out>text</system-out></testsuite>")
        report = junit.parse_report(xml)
        self.assertEqual(report["by_token"]["SC_0001"]["status"], "passed")
        self.assertEqual(report["counts"]["total"], 1)

    def test_precedence_failure_error_skipped_and_multiple_children(self):
        xml = suite(
            case("f [SC-0001]", body="<skipped message=\"s\"/><failure message=\"f\"/>"),
            case("e [SC-0002]", body="<failure message=\"f\"/><error message=\"e\" type=\"E\"/>"),
            case("fe [SC-0003]", body="<failure message=\"first\"/><failure message=\"second\"/>"),
            case("s [SC-0004]", body="<skipped/>"),
            case("es [SC-0005]", body="<skipped/><error message=\"boom\"/>"),
        )
        report = junit.parse_report(xml)
        self.assertEqual(report["by_token"]["SC_0001"]["status"], "failed")
        self.assertEqual(report["by_token"]["SC_0001"]["message"], "f")
        self.assertEqual(report["by_token"]["SC_0002"]["status"], "error")
        self.assertEqual(report["by_token"]["SC_0002"]["message"], "e")
        self.assertEqual(report["by_token"]["SC_0003"]["status"], "failed")
        self.assertEqual(report["by_token"]["SC_0003"]["message"], "first")
        self.assertEqual(report["by_token"]["SC_0004"]["status"], "skipped")
        self.assertEqual(report["by_token"]["SC_0004"]["message"], None)
        self.assertEqual(report["by_token"]["SC_0005"]["status"], "error")
        self.assertEqual(report["skipped_tokens"], ["SC-0004".replace("-", "_")])

    def test_unicode_escapes_cdata_and_nested_failure_text(self):
        xml = ("<testsuite><testcase name=\"测试[SC-0001]\" classname=\"包.模块\">"
               "<failure message=\"期望 5 &amp; 得到 6 &quot;x&quot;\">&lt;!DOCTYPE 是文本</failure>"
               "</testcase>"
               "<testcase name=\"cd [SC-0002]\"><failure><![CDATA[中文 <tag> & raw]]></failure></testcase>"
               "<testcase name=\"nest [SC-0003]\"><error>a<detail>b</detail>c</error></testcase>"
               "</testsuite>")
        report = junit.parse_report(xml)
        self.assertEqual(report["by_token"]["SC_0001"]["name"], "测试[SC-0001]")
        self.assertEqual(report["by_token"]["SC_0001"]["classname"], "包.模块")
        self.assertEqual(report["by_token"]["SC_0001"]["message"], "期望 5 & 得到 6 \"x\"")
        self.assertEqual(report["by_token"]["SC_0001"]["text"], "<!DOCTYPE 是文本")
        self.assertEqual(report["by_token"]["SC_0002"]["text"], "中文 <tag> & raw")
        self.assertEqual(report["by_token"]["SC_0003"]["text"], "abc")

    def test_redaction_truncation_and_time(self):
        message = SECRET + " " + "x" * 100
        xml = suite(case("a [SC-0001]", body="<failure message=\"{}\" type=\"{}\">{}</failure>".format(
            message, SECRET, SECRET)))
        report = junit.parse_report(xml, max_text=20)
        item = report["by_token"]["SC_0001"]
        self.assertNotIn(SECRET, item["message"])
        self.assertNotIn(SECRET, item["text"])
        self.assertNotIn(SECRET, item["type"])
        self.assertEqual(item["message"], ("<redacted> " + "x" * 100)[:20])
        self.assertEqual(item["text"], "<redacted>")
        self.assertEqual(item["type"], "<redacted>")
        times = [("0.25", 0.25), ("0", 0.0), ("-1", None), ("nan", None), ("inf", None), ("x", None),
                 (None, None)]
        cases = [case("t{} [SC-{:04d}]".format(i, i), time=t) for i, (t, _v) in enumerate(times)]
        report = junit.parse_report(suite(*cases))
        for i, (_raw, value) in enumerate(times):
            self.assertEqual(report["by_token"]["SC_{:04d}".format(i)]["time"], value)


class TokensAndValidation(unittest.TestCase):

    def test_default_token_variants(self):
        names = ["t [SC-0012]", "t2 [sc-0013]", "t3 [ SC-0014 ]", "t4 [SC_0015]", "t5 [SC-7]",
                 "t6 [sc_0016]", "no token", "[NOT-1]"]
        report = junit.parse_report(suite(*[case(n) for n in names]))
        self.assertEqual(sorted(report["by_token"]),
                         ["SC_0012", "SC_0013", "SC_0014", "SC_0015", "SC_0016", "SC_7"])
        self.assertEqual(len(report["untracked"]), 2)
        self.assertEqual([c["name"] for c in report["untracked"]], ["no token", "[NOT-1]"])

    def test_custom_regexes_and_errors(self):
        xml = '<testsuite><testcase name="case @req:sc-0100" classname="m"/></testsuite>'
        report = junit.parse_report(xml, token_re=r"@req:(sc-\d+)")
        self.assertEqual(list(report["by_token"]), ["SC_0100"])
        report = junit.parse_report(xml.replace("case @req:sc-0100", "SC-0101 here"),
                                    token_re=re.compile(r"SC-\d+"))
        self.assertEqual(list(report["by_token"]), ["SC_0101"])
        report = junit.parse_report('<testsuite><testcase name="x [SC-0102]" classname="m [SC-0999]"/></testsuite>')
        self.assertEqual(list(report["by_token"]), ["SC_0102"])
        with self.assertRaises(JunitError) as cm:
            junit.parse_report(xml, token_re="[unclosed")
        self.assertIn("invalid token_re", str(cm.exception))
        with self.assertRaises(JunitError) as cm:
            junit.parse_report(xml, token_re=123)
        self.assertIn("token_re", str(cm.exception))
        error_of(self, suite(case("x")), "empty token", token_re=r"(?:)")
        error_of(self, suite(case("both [SC-0001] [SC-0002]")), "more than one scenario token")
        report = junit.parse_report(suite(case("same [SC-0001] [sc-0001]")))
        self.assertEqual(list(report["by_token"]), ["SC_0001"])

    def test_duplicates_and_validate(self):
        xml = suite(case("a [SC-0001]", cls="t"), case("b [SC-0001]", cls="t", body="<failure/>"),
                    case("c [SC-0002]", cls="t"), case("d [SC-0002]", cls="t"),
                    case("e [SC-0002]", cls="t"), case("skip [SC-0003]", body="<skipped/>"))
        report = junit.parse_report(xml)
        self.assertNotIn("SC_0001", report["by_token"])
        self.assertEqual(len(report["duplicates"]["SC_0001"]), 2)
        self.assertEqual(len(report["duplicates"]["SC_0002"]), 3)
        self.assertEqual(report["counts"]["duplicates"], 2)
        self.assertEqual(report["counts"]["tokens"], 3)
        self.assertEqual(report["by_token"]["SC_0003"]["status"], "skipped")
        problems = junit.validate(report, expected={"SC_0001", "SC_0002", "SC_0003", "SC_0009"})
        self.assertEqual(len(problems), 4)
        self.assertIn("token SC_0001 is on 2 testcases: t::a [SC-0001], t::b [SC-0001]", problems[0])
        self.assertTrue(any("token SC_0003 is on a skipped testcase" in p for p in problems))
        self.assertTrue(any("no testcase carries token SC_0009" in p for p in problems))
        self.assertFalse(junit.acceptable(report, expected={"SC_0001", "SC_0002", "SC_0003", "SC_0009"}))
        self.assertEqual(junit.validate(junit.parse_report(suite(case("a [SC-0001]"))),
                                        expected=["SC_0001"]), [])
        self.assertTrue(junit.acceptable(junit.parse_report(suite(case("a [SC-0001]"))),
                                         expected={"SC_0001"}))
        self.assertEqual(junit.validate(report), [p for p in problems if "no testcase" not in p])

    def test_check_report_and_no_global_state(self):
        good = suite(case("a [SC-0001]"))
        self.assertEqual(junit.check_report(good, expected={"SC_0001"}), [])
        missing = junit.check_report(good, expected={"SC_0002"})
        self.assertEqual(missing, ["no testcase carries token SC_0002"])
        hygiene = junit.check_report("<!DOCTYPE testsuite>" + good)
        self.assertEqual(len(hygiene), 1)
        self.assertIn("DOCTYPE", hygiene[0])
        self.assertTrue(junit.check_report("not xml"))
        report = junit.parse_report(suite(case("a [SC-0001]")))
        report["by_token"].clear()
        again = junit.parse_report(suite(case("a [SC-0001]")), token_re=r"@none")
        self.assertEqual(again["untracked"][0]["name"], "a [SC-0001]")
        fresh = junit.parse_report(suite(case("a [SC-0001]")))
        self.assertEqual(list(fresh["by_token"]), ["SC_0001"])


class HygieneAndErrors(unittest.TestCase):

    def test_doctype_and_entity_variants_are_refused_before_parsing(self):
        good = suite(case("a [SC-0001]"))
        payloads = [
            ("<!DOCTYPE testsuite>" + good, "DOCTYPE"),
            ("<!doctype testsuites>" + good, "DOCTYPE"),
            ("<!   DOCTYPE testsuite>" + good, "DOCTYPE"),
            ("<\n!\tDocType testsuite>" + good, "DOCTYPE"),
            ("< ! DOCTYPE testsuite>" + good, "DOCTYPE"),
            ("<!DOCTYPE testsuite [<!ENTITY xxe SYSTEM \"file:///etc/passwd\">]>" + good, "DOCTYPE"),
            ("<!ENTITY x \"hello\">" + good, "ENTITY"),
            ("<! entity x \"hello\">" + good, "ENTITY"),
            ("<!\nENtity x SYSTEM \"http://example.invalid/x\">" + good, "ENTITY"),
            (good.replace("</testsuite>", "<!-- <!DOCTYPE x> --></testsuite>"), "DOCTYPE"),
            (good.replace("</testsuite>", "<system-out><![CDATA[<!ENTITY y 'z'>]]></system-out></testsuite>"),
             "ENTITY"),
        ]
        for payload, word in payloads:
            error = error_of(self, payload, word)
            self.assertIn("not allowed", error)
        external = ("<?xml version=\"1.0\"?>\n<!DOCTYPE testsuite [\n"
                    "<!ENTITY xxe SYSTEM \"file:///etc/hostname\">\n]>\n" + good)
        self.assertIn("DOCTYPE", error_of(self, external, "DOCTYPE"))
        for payload, word in payloads[:3]:
            data = payload.encode("utf-16")
            self.assertIn(word, error_of(self, data, word))

    def test_malformed_non_xml_and_empty_reports(self):
        for data, fragment in [
            ("", "invalid JUnit XML"),
            ("   \n", "invalid JUnit XML"),
            ("not xml at all", "invalid JUnit XML"),
            ("<testsuite><testcase name=\"a\"></testsuite>", "invalid JUnit XML"),
            ('<testsuite><testcase name="a" name="b"/></testsuite>', "invalid JUnit XML"),
            ("<html><body/></html>", "not a JUnit report"),
            ("<testsuites/>", "no testcases"),
            ("<testsuite></testsuite>", "no testcases"),
            ("<testsuite><testsuite/></testsuite>", "no testcases"),
            ("<testsuite><testcase/></testsuite>", "name attribute"),
            ("<testsuite><testcase name=\"  \"/></testsuite>", "empty name"),
        ]:
            error_of(self, data, fragment)
        error_of(self, 42, "str or bytes")
        error_of(self, b"\x89PNG\r\n\x1a\n", "UTF-8")
        error_of(self, b"<testsuite>\xff</testsuite>", "UTF-8")

    def test_encoding_bom_utf16_and_declarations(self):
        xml = '<?xml version="1.0" encoding="UTF-8"?>' + suite(case("中文 [SC-0001]"))
        utf16 = ('<?xml version="1.0" encoding="UTF-16"?>' + suite(case("中文 [SC-0001]"))).encode("utf-16")
        for data in (xml.encode("utf-8"), xml.encode("utf-8-sig"), utf16):
            report = junit.parse_report(data)
            self.assertEqual(list(report["by_token"]), ["SC_0001"])
            self.assertEqual(report["by_token"]["SC_0001"]["name"], "中文 [SC-0001]")
        be = ("﻿<?xml version=\"1.0\" encoding=\"UTF-16\"?>" + suite(case("b [SC-0002]"))).encode("utf-16-be")
        self.assertEqual(list(junit.parse_report(be)["by_token"]), ["SC_0002"])
        error_of(self, suite(case("a")).encode("utf-32"), "UTF-32")
        error_of(self, b"<testsuite>\x00</testsuite>", "NUL")
        error_of(self, '<?xml version="1.0" encoding="ISO-8859-1"?>' + suite(case("a")), "unsupported XML encoding")
        error_of(self, '<?xml version="1.0" encoding="UTF-16"?>'.encode("utf-8") + suite(case("a")).encode(),
                 "but the report is UTF-8")
        error_of(self, ('<?xml version="1.0" encoding="UTF-8"?>' + suite(case("a"))).encode("utf-16"),
                 "but the report is UTF-16")
        error_of(self, "\ud800", "not valid Unicode")

    def test_size_and_parameter_limits(self):
        xml = suite(case("中文 [SC-0001]"))
        raw = xml.encode("utf-8")
        size = len(raw)
        self.assertGreater(size, len(xml))
        self.assertEqual(junit.parse_report(raw, max_bytes=size)["counts"]["total"], 1)
        error_of(self, raw, "byte limit", max_bytes=size - 1)
        error_of(self, xml, "byte limit", max_bytes=size - 1)
        for bad in (0, -1, True, "10", 1.5):
            error_of(self, xml, "max_bytes", max_bytes=bad)
        for bad in (0, -5, True, "10"):
            error_of(self, xml, "max_text", max_text=bad)
        xml_limit = suite(case("a [SC-0001]", body="<failure message=\"abcdef\">abcdef</failure>"))
        report = junit.parse_report(xml_limit, max_text=3)
        self.assertEqual(report["by_token"]["SC_0001"]["message"], "abc")
        self.assertEqual(report["by_token"]["SC_0001"]["text"], "abc")


if __name__ == "__main__":
    unittest.main()
