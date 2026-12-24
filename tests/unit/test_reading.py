"""读报告和认文件的小规则。"""
import tempfile
import unittest
from pathlib import Path

import context  # noqa: F401
import base
import reports
import work


class Reading(unittest.TestCase):
    def test_globs(self):
        for pattern, path, good in [
            ("tests/api/**/*.test.ts", "tests/api/a.test.ts", True), ("tests/api/**/*.test.ts", "tests/api/x/y/a.test.ts", True),
            ("tests/*.ts", "tests/x/a.ts", False), ("src/**", "src/a/b", True), ("app/[id]/*.ts", "app/[id]/a.ts", True), ("app/[id]/*.ts", "app/i/a.ts", False),
            ("t/*.{ts,tsx}", "t/a.tsx", True), ("t/*.{ts,tsx}", "t/a.js", False)]:
            self.assertEqual(base.matches(path, [pattern]), good, (pattern, path))

    def test_exam_file_names(self):
        for pattern, name in [("tests/api/**/*.test.ts", "tests/api/ordexa-exam.test.ts"), ("tests/{unit,api}/**/*.test.{ts,tsx}", "tests/unit/ordexa-exam.test.ts"),
                              ("**/*_test.py", "ordexa-exam_test.py"), ("tests/test_*.py", "tests/test_ordexa-exam.py")]:
            self.assertEqual(work.exam_file(pattern), name)
            self.assertTrue(base.matches(name, [pattern]))

    def test_routes(self):
        for route, path, good in [("/", "/", True), ("/", "/x", False), ("/orders/[id]", "/orders/7", True), ("/orders/:id", "/orders/7/", True), ("/orders/[id]", "/orders", False),
                                  ("/docs/[...slug]", "/docs/a/b", True), ("/docs/[[...slug]]", "/docs", True), ("/items?tab=1", "/items", True)]:
            self.assertEqual(bool(reports.route_regex(route).fullmatch(path)), good, (route, path))

    def test_numbers(self):
        for title, good in [("B-012 拒绝", True), ("组 › B-012", True), ("B-0123", False), ("SUB-012", False), ("[B-012]", True), ("测试B-012，", True)]:
            self.assertEqual(base.mentions(title, "B-012"), good, title)

    def test_junit(self):
        cases = {
            '<failure type="AssertionError" message="1 != 2"/>': "failed:assertion", '<failure message="AssertionError: assert 1 == 2">x</failure>': "failed:assertion",
            '<failure message="ModuleNotFoundError: No module named x"/>': "failed:error", '<failure type="TypeError" message="x"/>': "failed:error",
            '<failure message="Failed" type="">main_test.go:9: want 3, got 4</failure>': "failed:assertion", '<failure type="Xunit.Sdk.EqualException" message="x"/>': "failed:assertion",
            '<error message="fixture failed"/>': "failed:error", "<skipped/>": "skipped", "<flakyFailure/>": "flaky", "": "passed"}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "r.xml"
            for inside, wanted in cases.items():
                path.write_text(f'<testsuites><testsuite><testcase classname="c" name="B-001 x">{inside}</testcase></testsuite></testsuites>', encoding="utf-8")
                self.assertEqual(reports.read("junit", path).tests[0]["status"], wanted, inside)
            for broken in ("", "<testsuite>", "不是 XML"):
                path.write_text(broken, encoding="utf-8")
                self.assertTrue(reports.read("junit", path).problems)


if __name__ == "__main__":
    unittest.main()
