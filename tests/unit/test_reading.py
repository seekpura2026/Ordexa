"""读报告和认文件的小规则。"""
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import context  # noqa: F401
import base
import plan
import reports
import review
import state
import work
from support import REPO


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

    def test_rule_names(self):
        """工具认识的规则名，和 page_rules.js、checkState 会报的一样多。"""
        script = (REPO / "tool/page_rules.js").read_text(encoding="utf-8")
        helper = (REPO / "starters/node-next/tests/support/page.ts").read_text(encoding="utf-8")
        said = re.findall(r"(?:stop|note|once)\)?\('([a-z-]+)'", script) + re.findall(r"rule: '([a-z-]+)'", helper)
        self.assertEqual(set(said), set(plan.RULES))

    def test_shot_names(self):
        for state, name in [("库存不足", "库存不足"), ("出错/超时", "出错-超时"), ("../../x", "x"), ('a:b*?"<c>|d', "a-b-c-d"), ("///", "没写状态名"), ("有 空格", "有-空格")]:
            self.assertEqual(work.file_name(state), name)
        for rules, name in [({"state": "默认", "role": "仓库/主管"}, "默认-仓库-主管-390.jpg"), ({"state": "默认", "role": ""}, "默认-390.jpg"), ({"state": "默认"}, "默认-390.jpg")]:
            self.assertEqual(work.shot_name(rules, 390), name)

    def test_what_a_helper_brings_in(self):
        names = ["tests/support/axe.ts", "tests/support/size.tsx", "tests/support/more/index.ts", "tests/shared.mjs", "tests/support/old.ts", "tests/support/data.json"]
        text = """import { a } from './axe'\nimport './size'\nexport * from "./more"\nconst b = await import('../shared.mjs')\nrequire('./old.js')
import d from './data.json'\nimport x from 'node:fs'\nimport y from './没有'\nimport z from '../../../../外面'\nimport {\n  k,\n} from './axe'"""
        with tempfile.TemporaryDirectory() as folder:
            for name in names:
                (Path(folder) / name).parent.mkdir(parents=True, exist_ok=True)
                (Path(folder) / name).write_text("x", encoding="utf-8")
            self.assertEqual(sorted(set(state.imported(Path(folder), "tests/support/page.ts", text))), sorted(names))

    def test_page_notes_in_the_request(self):
        """每个状态只看最近一次查的；同一条规则、同一页一行；最多三十行。"""
        def event(states, rows):
            return {"ok": True, "rules": {"checked": [["P-01", s] for s in states], "rows": [{"page": "P-01", "state": s, "rule": r, "count": 2, "what": f"b：{r}"} for s, r in rows]}}
        project = SimpleNamespace(construction=Path("/主仓库/construction"))
        package = SimpleNamespace(browser_pages=lambda: {"P-01": {}}, told_sizes=lambda pages: "390 一种宽度")
        seen = SimpleNamespace(package=package, events=[event(["默认", "空"], [("默认", "touch"), ("空", "touch"), ("默认", "disabled")]), {"ok": True}, event(["默认"], [("默认", "touch")])])
        lines = review.page_lines(project, seen, {"P-01"})
        self.assertIn("/主仓库/construction/shots/<页面编号>/<状态>-<角色>-<宽度>.jpg", "\n".join(lines).replace("`", ""))
        self.assertEqual([x for x in lines if x.startswith("  - ")], ["  - P-01 [touch] 空 2 处、默认 2 处。例如 b：touch"])
        self.assertIn("也没有提醒", "\n".join(review.page_lines(project, seen, {"P-02"})))
        seen.events.append(event(["默认"], [("默认", f"r{n:02}") for n in range(40)]))
        lines = review.page_lines(project, seen, {"P-01"})
        self.assertEqual((len([x for x in lines if x.startswith("  - ")]), lines[-1]), (31, "  - 还有 11 行"))

    def test_junit(self):
        cases = {
            '<failure type="AssertionError" message="1 != 2"/>': "failed:assertion", '<failure message="AssertionError: assert 1 == 2">x</failure>': "failed:assertion",
            '<failure message="ModuleNotFoundError: No module named x"/>': "failed:error", '<failure type="TypeError" message="x"/>': "failed:error",
            '<failure message="Failed" type="">main_test.go:9: want 3, got 4</failure>': "failed:assertion", '<failure type="Xunit.Sdk.EqualException" message="x"/>': "failed:assertion",
            # 找不到控件是该有的失败；程序崩了、起不来、连不上、引不进来，不是
            '<failure type="androidx.test.espresso.NoMatchingViewException" message="No views in hierarchy found matching: with text: 提交"/>': "failed:assertion",
            '<error type="org.openqa.selenium.NoSuchElementException" message="no such element"/>': "failed:assertion",
            '<failure message="Error: Test Failed: No elements found for “MATCHER(id == “submit”)”"/>': "failed:assertion", '<failure message="Error: expect(element).toBeVisible()"/>': "failed:assertion",
            '<failure message="Element &quot;提交&quot; not found"/>': "failed:assertion", '<failure message="assert \'App crashed\' in out"/>': "failed:assertion",
            '<failure type="AssertionError" message="expected: connection refused, got: ok"/>': "failed:assertion",
            '<failure message="App crashed in 提交按钮"/>': "failed:error", '<failure message="Unable to launch app com.example.shop"/>': "failed:error",
            '<failure message="Failed to connect to 127.0.0.1:7001"/>': "failed:error", '<failure message="ConnectionRefusedError: [Errno 61] Connection refused"/>': "failed:error",
            '<failure message="ImportError: cannot import name take"/>': "failed:error", '<error type="NoSuchElementException" message="App crashed"/>': "failed:error",
            '<error message="fixture failed"/>': "failed:error", "<skipped/>": "skipped", "<flakyFailure/>": "flaky", "": "passed"}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "r.xml"
            for inside, wanted in cases.items():
                path.write_text(f'<testsuites><testsuite><testcase classname="c" name="B-001 x">{inside}</testcase></testsuite></testsuites>', encoding="utf-8")
                self.assertEqual(reports.read("junit", path).tests[0]["status"], wanted, inside)
            # pytest 连文件都读不进来：说真正的原因，不当成一条测试
            path.write_text('<testsuites><testsuite><testcase classname="" name="tests.test_take"><error message="collection failure">tests/test_take.py:1: in &lt;module&gt;\n    import supplies\nE   ModuleNotFoundError: No module named \'supplies\'</error></testcase></testsuite></testsuites>', encoding="utf-8")
            report = reports.read("junit", path)
            self.assertEqual((report.tests, report.problems), ([], ["测试文件 tests.test_take 没能读进来：ModuleNotFoundError: No module named 'supplies'"]))
            for broken in ("", "<testsuite>", "不是 XML"):
                path.write_text(broken, encoding="utf-8")
                self.assertTrue(reports.read("junit", path).problems)


if __name__ == "__main__":
    unittest.main()
