"""读报告和认文件的小规则。"""
import base64
import json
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

    def test_routes_after_the_hash(self):
        """route 里带 # 的，# 前后都要对：后台的 /admin/#/login 不是顾客端的 /#/login。直接打开的文件，前面不比。"""
        for route, url, good in [("/#/settings", "http://x/index.html#/settings?tab=1", True), ("/#/settings", "http://x/app/#/settings", False), ("/admin/#/login", "http://x/#/login", False), ("/admin/#/login", "http://x/admin#/login", True), ("/#/settings", "http://x/#/orders", False), ("/#/orders/[id]", "file:///a/b.html#/orders/7", True),
                                 ("/#/", "http://x/", True), ("/#/settings", "http://x/settings", False), ("/settings", "http://x/settings#top", True)]:
            self.assertEqual(reports.on_route(route, url), good, (route, url))

    def test_a_page_that_is_meant_to_be_404(self):
        """正当的 404 页：fails 里声明了页面自己那个请求的，放行，照样看 axe 查出什么；没声明的照旧拦。"""
        def look(violations=(), **more):
            page, axe = ({"name": name, "body": base64.b64encode(json.dumps({"state": "不存在", "url": "http://x/works/9", **rest}).encode()).decode()}
                         for name, rest in (("page", {"status": 404, **more}), ("axe", {"testEngine": {"name": "axe-core"}, "passes": [1], "violations": list(violations)})))
            return reports.axe_problem([{"title": "x", "attachments": [page, axe]}], ["不存在"], "/works/[id]")[0]
        self.assertEqual(look(expected=True), "")
        self.assertEqual(look(status=500, expected=True), "")
        self.assertIn("返回 500", look(status=500))
        self.assertIn("无障碍违规", look([{"id": "image-alt", "help": "x", "nodes": [1]}], expected=True))
        self.assertIn("返回 404", look())
        self.assertIn("checkState 的 fails", look())

    def test_what_the_test_said_for_the_phone(self):
        spec = {"title": "B-012 扫柜子", "tests": [{"annotations": [{"type": "测试替手机答的", "description": "scanCode CABINET-7"}, {"type": "issue", "description": "x"}], "results": [{"status": "passed", "annotations": [{"type": "测试替手机答的", "description": "scanCode CABINET-7"}]}]}]}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "r.json"
            path.write_text(json.dumps({"suites": [{"title": "a", "specs": [spec]}]}), encoding="utf-8")
            self.assertEqual(reports.read("playwright", path).tests[0]["phone"], ["scanCode CABINET-7"])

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
        package = SimpleNamespace(browser_pages=lambda: {"P-01": {}}, told_sizes=lambda pages: "390 一种宽度", pictures=lambda folder, page: drawn.get((folder, page), []))
        drawn = {("design/look", "P-01"): ["design/look/P-01-390.png"], ("design/proto", "P-01"): ["design/proto/P-01-默认.png"], ("design/proto", "P-02"): ["design/proto/P-02-默认.png"]}
        seen = SimpleNamespace(package=package, events=[event(["默认", "空"], [("默认", "touch"), ("空", "touch"), ("默认", "disabled")]), {"ok": True}, event(["默认"], [("默认", "touch")])])
        lines = review.page_lines(project, seen, {"P-01"})
        self.assertIn("/主仓库/construction/shots/<页面编号>/<状态>-<角色>-<宽度>.jpg", "\n".join(lines).replace("`", ""))
        self.assertEqual([x for x in lines if x.startswith("  - ")], ["  - P-01 [touch] 空 2 处、默认 2 处。例如 b：touch"])
        self.assertIn("- 对着看的图：P-01 定稿图 `package/design/look/P-01-390.png`", lines)
        self.assertIn("- 对着看的图：P-02 原型 `package/design/proto/P-02-默认.png`", review.page_lines(project, seen, {"P-02"}), "没有定稿图的，写原型那张")
        self.assertNotIn("对着看的图", "\n".join(review.page_lines(project, seen, {"P-03"})), "都没有就不写")
        self.assertIn("也没有提醒", "\n".join(review.page_lines(project, seen, {"P-02"})))
        seen.events.append(event(["出错"], [("出错", "server-error")]))
        lines = review.page_lines(project, seen, {"P-01"})
        self.assertIn("  - P-01 “出错”：b：server-error", lines)
        self.assertTrue(any("是框架自带的那张就写 must" in x for x in lines))
        seen.events.append(event(["出错"], []))
        seen.events.append(event(["默认"], [("默认", f"r{n:02}") for n in range(40)]))
        lines = review.page_lines(project, seen, {"P-01"})
        self.assertEqual((len([x for x in lines if x.startswith("  - ")]), lines[-1]), (31, "  - 还有 11 行"))

    def test_what_a_test_measured(self):
        """量到的数：Vitest 从 meta.speed.said 拿，别的语言从 JUnit 里名叫 speed 的 property 拿。"""
        said = "5 万条里查：80 毫秒，要 200 以内"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "r"
            for kind, text in (("vitest", json.dumps({"testResults": [{"name": "a", "status": "passed", "assertionResults": [{"fullName": "B-001 查", "status": "passed", "meta": {"speed": {"said": said}}}, {"fullName": "B-002 看", "status": "passed", "meta": {}}]}]})),
                               ("junit", f'<testsuite><testcase name="B-001 查"><properties><property name="speed" value="{said}"/></properties></testcase><testcase name="B-002 看"/></testsuite>')):
                path.write_text(text, encoding="utf-8")
                self.assertEqual([t["speed"] for t in reports.read(kind, path).tests], [[said], []], kind)

    def test_the_line_shown_to_people(self):
        """只有位置、测试名的行跳过，断言失败和崩掉看得出区别；一行有内容的都没有，给头两行。"""
        for text, wanted in {
                "thread 'tests::b_001' panicked at src/lib.rs:12:9:\nassertion `left == right` failed\n  left: 1": "assertion `left == right` failed",
                "thread 'tests::b_001' panicked at src/lib.rs:12:39:\ncalled `Option::unwrap()` on a `None` value": "called `Option::unwrap()` on a `None` value",
                "StockTest::testB001\nFailed asserting that 1 matches expected 2.": "Failed asserting that 1 matches expected 2.",
                "Failed\n    stock_test.go:9: \n  \tError Trace:\tstock_test.go:9\n  \tError:      \tNot equal: \n  \t   \texpected: 2": "Error: Not equal: expected: 2",
                "Failed\n    stock_test.go:9: \n  \tError Trace:\tstock_test.go:9\n  \tError:      \tReceived unexpected error:\n  \t   \tdial tcp: connection refused": "Error: Received unexpected error: dial tcp: connection refused",
                "stock_test.cc:9\nExpected equality of these values:\n  Take(2)": "Expected equality of these values: Take(2)",
                "unknown file\nC++ exception with description \"map::at\" thrown": "C++ exception with description \"map::at\" thrown",
                "Failed\n=== RUN   TestTake\n    main_test.go:9: want 3, got 4": "main_test.go:9: want 3, got 4", "Failed\nstock_test.go:9:": "Failed stock_test.go:9:", "": ""}.items():
            self.assertEqual(reports.one_line(reports.said_line(text)), wanted, text)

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
            # 异常名只看最后一段：以 Error、Exception 结尾的是出错；没有异常名的看第一行，写着超时、崩了、连不上的也是
            **{f'<failure message="{said}"/>': "failed:error" for said in ("requests.exceptions.ConnectTimeout: x", "requests.exceptions.ReadTimeout: x", "httpx.ReadTimeout: timed out", "socket.timeout: timed out", "socket.gaierror: [Errno 8] nodename nor servname provided",
                                                                               "subprocess.TimeoutExpired: Command 'x' timed out after 1 seconds", "Pay::ApiError: 502", "Application com.x is not running", "Test exceeded Timeout value of 1000ms", "Test execution timed out after 50 milliseconds",
                                                                               "SetUp : System.NullReferenceException : Object reference not set", "Failed: Timeout (&gt;1.0s) from pytest-timeout.", "Caught error: Error Domain=NSURLErrorDomain &quot;Could not connect to the server.&quot;",
                                                                               "failed: caught error: &quot;Could not connect to the server.&quot;")},
            **{f'<failure type="{name}" message="x"/>': "failed:error" for name in ("Pay::ApiError", "Net::ReadTimeout", "JSON::ParserError", "com.shop.PayClient$GatewayException", "com.shop.compare.PriceClientException", "Shop.Pay+GatewayException", "Xunit.Sdk.TestTimeoutException")},
            '<failure message="Failed" type="">=== RUN   TestTake&#10;--- FAIL: TestTake (0.00s)&#10;panic: index out of range [recovered]</failure>': "failed:error",
            '<failure message="Failed" type="">    stock_test.go:12: dial tcp 127.0.0.1:8080: connect: connection refused</failure>': "failed:error",
            # 认不准的也收，red 会把原话印出来
            **{f'<failure type="{name}" message="x"/>': "failed:assertion" for name in ("Refused", "com.shop.StockService$OutOfStock", "Errno::ENOENT")},
            # 断言一类的名字，和自己写的话正好像个名字的
            **{f'<failure type="{name}" message="x"/>': "failed:assertion" for name in ("org.mockito.exceptions.verification.WantedButNotInvoked", "org.opentest4j.MultipleFailuresError", "org.junit.ComparisonFailure")},
            **{f'<failure message="{said}&#10;  Expected: 3&#10;  But was: 4"/>': "failed:assertion" for said in ("Order.Total", "Stock.Take: 应该剩 3", "打印机没连上时要说一声")},
            # 找不到控件，不管用什么隔开；PHPUnit 把它写成 error
            **{f'<{tag} type="{name}" message="x"/>': "failed:assertion" for tag, name in (("failure", "Selenium::WebDriver::Error::NoSuchElementError"), ("error", "Facebook\\WebDriver\\Exception\\NoSuchElementException"), ("failure", "androidx.test.uiautomator.UiObjectNotFoundException"),
                                                                                              ("failure", "org.openqa.selenium.TimeoutException"), ("failure", "TestingLibraryElementError"))},
            '<error type="org.openqa.selenium.WebDriverException" message="x"/>': "failed:error",
            # 认出是断言的，不再翻后面的源码和对比
            '<failure message="AssertionError: assert \'SyntaxError\' in \'ok\'">def test_x():&#10;    # ECONNRESET 时要重连&#10;    assert "SyntaxError" in out</failure>': "failed:assertion",
            '<failure message="Expected values to be strictly equal:&#10;&#10;\'ok\' !== \'ECONNREFUSED\'"/>': "failed:assertion",
            # 标准库取空列表也叫这个名字，那是代码崩了，不是找不到控件
            '<failure type="java.util.NoSuchElementException" message="No value present"/>': "failed:error", '<error type="java.util.NoSuchElementException" message="x"/>': "failed:error",
            '<failure message="NoSuchElementException: Collection contains no element matching the predicate."/>': "failed:error",
            '<failure message="selenium.common.exceptions.NoSuchElementException: Message: no such element"/>': "failed:assertion",
            # 断言里提到没连上、没装上，还是断言失败
            **{f'<failure message="{said}"/>': "failed:assertion" for said in ("XCTAssertEqual failed: (&quot;没连上&quot;) is not equal to (&quot;已连上&quot;)", "XCTAssertTrue failed - 打印机没连上时要说一声", "Expectation failed: (status → &quot;is not running&quot;) == &quot;running&quot;",
                                                                                  "状态应该是“已连上”，实际是“没连上”", "Failed: DID NOT RAISE TimeoutError", "main_test.go:9: want 3, got 4", "order.total: want 3, got 4", "Value of: Take(1)")},
            '<failure type="RSpec::Expectations::ExpectationNotMetError" message="expected 3"/>': "failed:assertion", '<failure type="Xunit.Sdk.TrueException" message="x"/>': "failed:assertion", '<failure type="REQUIRE" message="x"/>': "failed:assertion",
            # 要对的两边正好是“没连上”这种字
            '<failure type="RSpec::Expectations::ExpectationNotMetError" message="&#10;expected: &quot;Connection refused&quot;&#10;     got: &quot;ok&quot;"/>': "failed:assertion",
            '<failure message="expected: &quot;Connection refused&quot;&#10;     got: &quot;ok&quot;"/>': "failed:assertion",
            '<failure type="PHPUnit\\Framework\\ExpectationFailedException">PrinterTest::testOffline&#10;Failed asserting that two strings are equal.&#10;--- Expected&#10;+++ Actual&#10;-\'没连上\'&#10;+\'\'</failure>': "failed:assertion",
            '<failure message="Failed asserting that \'已连上\' is identical to \'没连上\'."/>': "failed:assertion",
            '<failure message="XCTAssertEqual failed: (&quot;ok&quot;) is not equal to (&quot;Connection refused&quot;)"/>': "failed:assertion",
            '<failure message="Expectation failed: (printer.said → &quot;ok&quot;) == &quot;Connection refused&quot;"/>': "failed:assertion",
            # 文件名、测试名、自己写的话里有“超时”，不是跑超时了；超时只认测试工具自己固定的那几句
            **{f'<failure message="{said}"/>': "failed:assertion" for said in ("登录超时后应该回 401，实际 200", "failed - 超时后要提示", "Failed: 登录超时后没有提示", "Timed out after 1.001s.&#10;Expected&#10;    0&#10;to equal&#10;    1",
                                                                                  "Asynchronous wait failed: Exceeded timeout of 5 seconds, with unfulfilled expectations: &quot;保存完&quot;.")},
            '<failure message="Failed" type="">    timeout_test.go:9: status = 200, want 504</failure>': "failed:assertion",
            "<failure>thread 'tests::gateway_timeout_gives_504' panicked at src/lib.rs:12:9:&#10;assertion `left == right` failed</failure>": "failed:assertion",
            **{f'<failure message="{said}"/>': "failed:error" for said in ("test timed out after 100 milliseconds", "panic: test timed out after 1s", "Test 'Take' exceeded execution timeout period.")},
            # 替身没被调用、等不到结果、条件不成立，名字以 Exception、Error 结尾，也是断言失败
            **{f'<{tag} type="{name}" message="x"/>': "failed:assertion" for tag, name in (("failure", "NSubstitute.Exceptions.ReceivedCallsException"), ("error", "Mockery\\Exception\\InvalidCountException"), ("error", "org.awaitility.core.ConditionTimeoutException"),
                                                                                              ("failure", "org.spockframework.runtime.ConditionNotSatisfiedError"), ("failure", "org.spockframework.mock.TooFewInvocationsError"), ("failure", "Bunit.ElementNotFoundException"))},
            '<error message="fixture failed"/>': "failed:error", "<skipped/>": "skipped", "<flakyFailure/>": "flaky", "<flakyError/>": "flaky", "<rerunError/>": "flaky", "": "passed"}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "r.xml"
            for inside, wanted in cases.items():
                path.write_text(f'<testsuites><testsuite><testcase classname="c" name="B-001 x">{inside}</testcase></testsuite></testsuites>', encoding="utf-8")
                self.assertEqual(reports.read("junit", path).tests[0]["status"], wanted, inside)
            # pytest 连文件都读不进来：说真正的原因，不当成一条测试
            path.write_text('<testsuites><testsuite><testcase classname="" name="tests.test_take"><error message="collection failure">tests/test_take.py:1: in &lt;module&gt;\n    import supplies\nE   ModuleNotFoundError: No module named \'supplies\'</error></testcase></testsuite></testsuites>', encoding="utf-8")
            report = reports.read("junit", path)
            self.assertEqual((report.tests, report.problems), ([], ["测试文件 tests.test_take 没能读进来：ModuleNotFoundError: No module named 'supplies'"]))
            # 关掉的测试没有 skipped 子元素，只写在属性上
            for more in ('status="notrun" result="suppressed"', 'status="disabled"', 'result="skipped"'):
                path.write_text(f'<testsuite><testcase name="B-001 x" {more}/></testsuite>', encoding="utf-8")
                self.assertEqual(reports.read("junit", path).tests[0]["status"], "skipped", more)
            for broken in ("", "<testsuite>", "不是 XML"):
                path.write_text(broken, encoding="utf-8")
                self.assertTrue(reports.read("junit", path).problems)


if __name__ == "__main__":
    unittest.main()
