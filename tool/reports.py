"""读测试工具的原始报告。每个测试读成一行：完整标题、结果、说明、附件（axe、页面规则、截图）。

结果只有这几种：passed  failed:assertion  failed:error  skipped  flaky
"""
from __future__ import annotations

import base64
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit

from base import mentions

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
CODE_FRAME = re.compile(r"^\s*>?\s*\d+ \|", re.M)
SHOT = re.compile(r"shot-(\d+(?:@[\d.]+)?)")
NOT_READY = re.compile(r"net::ERR_|NS_ERROR_|ECONNREFUSED|ECONNRESET|Cannot find (module|package)|SyntaxError", re.I)


PHONE = "测试替手机答的"   # 小程序模板的 phone() 记在 annotations 里的类型


class Report:
    def __init__(self):
        self.tests = []     # {title, status, message, attachments}
        self.problems = []  # 不属于任何一条测试的错误：找不到模块、网站起不来……

    def add(self, title, status, message="", attachments=(), phone=(), speed=()):
        """phone：这条测试替手机答了什么。speed：它量到的数，一句话。"""
        self.tests.append({"title": title, "status": status, "message": message.strip()[:1500], "attachments": list(attachments), "phone": list(phone), "speed": list(speed)})

    def of(self, ident):
        return [t for t in self.tests if mentions(t["title"], ident)]

    def failed(self):
        return [t for t in self.tests if t["status"].startswith("failed")]


def plain(text):
    return ANSI.sub("", str(text or ""))


def head(message):
    """去掉颜色和附带的源码片段；片段里也有 expect( 字样，不能拿来判断。"""
    message = plain(message)
    cut = CODE_FRAME.search(message)
    return message[:cut.start()] if cut else message


# ---- Vitest ----

def vitest_status(test):
    messages = [plain(m) for m in test.get("failureMessages") or []]
    text = "\n".join(messages)
    status = test.get("status")
    if status == "passed":
        return ("flaky" if messages else "passed"), text
    if status != "failed":
        return "skipped", text
    assertion = messages and all(
        re.match(r"(AssertionError|TestingLibraryElementError)\b", m)
        or re.match(r"Error: Snapshot .* mismatched", m)
        or re.search(r"__VITEST_(REJECTS|RESOLVES|POLL_CHAIN)__", m) for m in messages)
    return ("failed:assertion" if assertion else "failed:error"), text


def read_vitest(path):
    report = Report()
    for suite in json.loads(Path(path).read_text(encoding="utf-8", errors="replace")).get("testResults") or []:
        tests = suite.get("assertionResults") or []
        for test in tests:
            title = " › ".join([*(test.get("ancestorTitles") or []), test.get("title") or ""])
            status, message = vitest_status(test)
            speed = (test.get("meta") or {}).get("speed") or {}
            report.add(title, status, message, speed=[str(speed["said"])[:300]] if speed.get("said") else [])
        if suite.get("status") == "failed" and not any(t.get("status") == "failed" for t in tests):
            report.problems.append(plain(suite.get("message")).strip() or "这个测试文件没能跑起来：" + str(suite.get("name")))
    return report


# ---- Playwright ----

def playwright_assertion(messages):
    text = "\n".join(messages)
    if NOT_READY.search(text):
        return False
    if re.search(r"^(?:\w*Error: )*(?:.*\n+)?expect(?:\.\w+)?\(.*?\)\.", text, re.M):
        return True
    return "waiting for " in text and re.search(r"waiting for (?:locator|getBy|frameLocator|get_by)", text) is not None


def playwright_status(test):
    results = test.get("results") or []
    if not results:
        return "skipped", "", []
    last = results[-1]
    messages = [head(e.get("message") or e.get("value")) for r in results for e in r.get("errors") or []]
    text = "\n".join(messages)
    if last.get("status") == "skipped":
        return "skipped", text, []
    if last.get("status") == "passed" and test.get("expectedStatus", "passed") == "passed":
        flaky = test.get("status") == "flaky" or len(results) > 1
        return ("flaky" if flaky else "passed"), text, last.get("attachments") or []
    if test.get("expectedStatus") == "failed":
        return "failed:error", "写了 test.fail()：它把失败当成通过，不算数", []
    return ("failed:assertion" if playwright_assertion(messages) else "failed:error"), text, last.get("attachments") or []


def read_playwright(path, port=None):
    report = Report()
    data = json.loads(Path(path).read_text(encoding="utf-8", errors="replace"))
    report.problems += [head(e.get("message") or e.get("value")).strip() for e in data.get("errors") or []]
    server = (data.get("config") or {}).get("webServer") or {}
    address = str(server.get("url") or server.get("port") or "")
    if port and server.get("reuseExistingServer") and str(port) not in address:
        report.problems.append(f"playwright 配置写死了网址 {address}，又允许复用已经开着的网站，测到的可能是旧网站")

    def walk(suite, titles):
        for spec in suite.get("specs") or []:
            for test in spec.get("tests") or []:
                status, message, attachments = playwright_status(test)
                notes = [a for x in (test, *(test.get("results") or [])[-1:]) for a in x.get("annotations") or [] if a.get("type") == PHONE]
                report.add(" › ".join([*titles, spec.get("title") or ""]), status, message, attachments, dict.fromkeys(str(a.get("description") or "")[:200] for a in notes))
        for child in suite.get("suites") or []:
            walk(child, [*titles, child.get("title") or ""])

    for top in data.get("suites") or []:
        walk(top, [])
    return report


# ---- JUnit ----

# <failure> 是不是真停在断言上，靠认字，认不全：认不准的也收，由 red 把原话印出来给人看
# 异常名：type 里写的，和第一行话开头的。. :: \ $ + 都是分隔，只看最后一段
NAME = re.compile(r"\s*([\w.:\\$+]*\w)(?=\s*:\s|\s*$)")
ASSERTS = re.compile(r"(?:^|[.:\\$+])(?:\w*(?:Assert|Expectation|MultipleFailures|TestFailed)\w*|ComparisonFailure)$|^org\.mockito\.exceptions\.verification\.|^Xunit\.Sdk\.(?!TestTimeout)", re.I)
# 找不到要看的控件：界面还没做出来，算该有的失败。标准库取空列表也叫 NoSuchElementException，那是崩了
NOT_FOUND = re.compile(r"(?:selenium|webdriver|appium|espresso)\W.*(?:NoSuchElement|ElementNot|NoMatchingView|Timeout)\w*$|(?:^|\W)(?:UiObjectNotFound|NoMatchingView|TestingLibraryElement)\w+$"
                       # 替身没被调用、等不到结果、条件不成立：空的实现正好这样
                       r"|(?:^|[.:\\$+])(?:ReceivedCalls|InvalidCount|ConditionTimeout|ConditionNotSatisfied|Too(?:Few|Many)Invocations|ElementNotFound)(?:Error|Exception)$", re.I)
ERRORS = re.compile(r"(?:Error|Exception|[.:]\w*timeout|TimeoutExpired)$", re.I)
# 第一行话：这样开头的是断言；没有异常名又提到这些的，是没跑起来、连不上。超时只认测试工具自己固定的那几句：文件名、测试名、自己写的话里也会有这两个字
SAID = re.compile(r"(?:Error: *|Failed: *)?(?:assert|expect|XCTAssert|XCTFail|Failed asserting|DID NOT RAISE|Test Failed: No )", re.I)
STOPPED = re.compile(r"^(?:failed: )?caught error|^panic:|^(?:OneTime)?SetUp\s*:|Test exceeded Timeout value of|Test exceeded execution time allowance|exceeded execution timeout period|test (?:execution )?timed out after|from pytest-timeout|\bcrash(?:ed|es)?\b|(?:unable|failed|could not|cannot) (?:to )?(?:launch|start|connect)|connection (?:refused|reset|closed)|is not running|" + NOT_READY.pattern, re.I)


def first_line(text):
    """失败的第一行原话。Go 的报告里先是一句 Failed 和几行 === RUN，跳过它们。"""
    rows = [x.strip() for x in text.splitlines() if x.strip()]
    return next((x for x in rows if not re.match(r"Failed$|=== |--- FAIL", x)), rows[0] if rows else "")


# 只有位置、只有测试名的行：Rust、GoogleTest、testify、PHPUnit 把真正的话写在它们后面
PLACE = re.compile(r"(?:Failed|=== .*|--- FAIL.*|unknown file|thread '.*' (?:\(\d+\) )?panicked at \S+|\S+\.\w+:\d+(?::\d+)*|Error Trace:.*|[\w\\]*Test\w*::\w+(?: with data set .*)?):?")


def said_line(text):
    """给人看的那一行原话：跳过只有位置、测试名的。说到一半（冒号结尾）的带上下一行；一行有内容的都没有，就给头两行。"""
    rows = [x.strip() for x in text.splitlines() if x.strip()]
    real = [x for x in rows if not PLACE.fullmatch(x)]
    return " ".join(real[:2] if real and real[0].endswith(":") else real[:1] or rows[:2])


def junit_failure(kind, text):
    first = first_line(text)
    names = [m.group(1) for m in (NAME.match(kind), NAME.match(first)) if m]
    if SAID.match(first) or any(ASSERTS.search(n) or NOT_FOUND.search(n) for n in names):
        return "failed:assertion"
    return "failed:error" if any(ERRORS.search(n) for n in names) or STOPPED.search(kind) or STOPPED.search(first) else "failed:assertion"


def junit_status(case):
    # GoogleTest 关掉的测试没有 skipped，只写在属性上
    if case.find("skipped") is not None or case.get("status") in ("notrun", "disabled", "skipped") or case.get("result") in ("suppressed", "skipped"):
        return "skipped", ""
    bad = next((x for x in map(case.find, ("error", "failure")) if x is not None), None)
    if bad is None:
        return ("flaky" if any(case.find(x) is not None for x in ("flakyFailure", "flakyError", "rerunFailure", "rerunError")) else "passed"), ""
    kind, text = bad.get("type") or "", plain(f"{bad.get('message') or ''}\n{bad.text or ''}")
    if bad.tag == "failure":
        return junit_failure(kind, text), text if text.strip() else kind
    # Maven、PHPUnit 把找不到控件也写成 <error>
    return "failed:assertion" if NOT_FOUND.search(kind) else "failed:error", f"{kind} {text}"


def uncollected(case):
    """pytest 连测试文件都没读进来，记成一条没有编号的假测试。返回真正的原因：它标着 E 的那几行。"""
    error = case.find("error")
    if error is None or (error.get("message") or "").strip().lower() != "collection failure":
        return ""
    text = plain(error.text)
    why = [x[1:].strip() for x in text.splitlines() if re.match(r"E\s", x)] or [x.strip() for x in text.splitlines() if x.strip()][-3:]
    return f"测试文件 {case.get('name') or ''} 没能读进来：{'；'.join(why)[:600]}"


def read_junit(path):
    report = Report()
    for case in ET.parse(str(path)).iter("testcase"):
        if uncollected(case):
            report.problems.append(uncollected(case))
            continue
        status, message = junit_status(case)
        report.add(f"{case.get('classname') or ''} › {case.get('name') or ''}", status, message, speed=[p.get("value")[:300] for p in case.iter("property") if p.get("name") == "speed" and p.get("value")])
    return report


def read(kind, path, port=None):
    """读不出来时不抛错，写进 problems，让上面按“没通过”处理。"""
    path = Path(path)
    if not path.is_file() or path.stat().st_size == 0:
        report = Report()
        report.problems.append("没有写出报告")
        return report
    try:
        if kind == "vitest":
            return read_vitest(path)
        if kind == "playwright":
            return read_playwright(path, port)
        return read_junit(path)
    except (ValueError, ET.ParseError, AttributeError, TypeError, KeyError) as error:
        report = Report()
        report.problems.append(f"报告读不出来：{error}")
        return report


def without_shots(data):
    """存进 construction/runs 的那份报告不带截图：图另存到 construction/shots，不进 git。读不懂的原样留着。"""
    try:
        whole = json.loads(data)

        def strip(suite):
            for spec in suite.get("specs") or []:
                for result in [r for t in spec.get("tests") or [] for r in t.get("results") or []]:
                    if result.get("attachments"):
                        result["attachments"] = [a for a in result["attachments"] if not SHOT.fullmatch(str(a.get("name")))]
            for child in suite.get("suites") or []:
                strip(child)
        for top in whole.get("suites") or []:
            strip(top)
    except (ValueError, AttributeError, TypeError):
        return data
    return json.dumps(whole, ensure_ascii=False, indent=1).encode("utf-8")


# ---- axe ----

def route_regex(route):
    """/orders/[id]、/orders/:id、/docs/[...slug] 都认。"""
    parts = [p for p in route.split("?")[0].split("/") if p]
    out = ""
    for part in parts:
        if re.fullmatch(r"\[\[\.\.\..+\]\]", part):
            out += "(?:/.*)?"
        elif re.fullmatch(r"\[\.\.\..+\]", part):
            out += "/.+"
        elif re.fullmatch(r"\[.+\]|:.+|\{.+\}", part):
            out += "/[^/]+"
        else:
            out += "/" + re.escape(part)
    return re.compile(out + "/?")


def on_route(route, url):
    """这个网址是不是这一页。route 里带 # 的，# 前后都要对；直接打开的文件，前面是这台机器的路径，不比。"""
    whole = urlsplit(str(url))
    path = whole.path or "/"
    if "#" in route:
        route, _, after = route.partition("#")
        path = "/" if whole.scheme == "file" else re.sub(r"/index\.html$", "/", path)
        if not route_regex(after).fullmatch("/" + whole.fragment.split("?")[0].lstrip("/")):
            return False
    return route_regex(route).fullmatch(path) is not None


def attachment(item):
    return base64.b64decode(item["body"]) if item.get("body") else Path(item["path"]).read_bytes()


def attachment_json(item):
    return json.loads(attachment(item))


def one_line(text):
    return " ".join(text.split())[:200]


def exam_axe(report, names):
    """考项目自己的 axe 助手。names：{编号: 哪个助手}，每个助手两条测试：编号-1 没毛病的页，编号-2 有个没名字的按钮。返回 [(哪里不行, 怎么改)]。"""
    out = []
    for ident, name in names.items():
        good, bad = ([t for t in report.tests if f"{ident}-{n} " in t["title"]] for n in (1, 2))
        if not good or not bad:
            out.append((f"{name}：考它的两条测试没跑到", "看原始输出，先让这一层的测试跑得起来"))
            continue
        problem = axe_problem(good, ["没毛病"], "/ordexa-exam-1")[0]
        if good[0]["status"] != "passed" or problem:
            out.append((f"{name}：没毛病的一页也没过：{problem or one_line(good[0]['message'])}", "照 package/guide/0-setup.md 里的样子写助手：官方 @axe-core/playwright 扫当前页，附上 axe 和 page 两份，违规为 0 就过"))
            continue
        try:
            scans = {n: [attachment_json(a) for a in t["attachments"] if a.get("name") == n] for t in bad for n in ("axe", "ordexa-rules")}
            seen = {r.get("id") for s in scans["axe"] for r in s.get("violations") or []}
            ran = {r.get("id") for s in scans["axe"] for kind in ("violations", "passes", "incomplete", "inapplicable") for r in s.get(kind) or []}
            off = sorted(set(scans["ordexa-rules"][0]) - ran) if scans["ordexa-rules"] else []
        except (ValueError, OSError, KeyError, AttributeError, TypeError) as error:
            out.append((f"{name}：axe 附件读不出来：{error}", "把 axe 的完整结果原样附上，不要自己改写"))
            continue
        if not scans["axe"]:
            out.append((f"{name}：有毛病的那一页没有附上 axe 的原始结果", "先 testInfo.attach('axe', …) 再断言，违规时也要附上"))
        elif off:
            out.append((f"{name}：助手少查了 {len(off)} 条规则：{'、'.join(off[:5])}", "去掉 disableRules、withRules、withTags、options、exclude 这类写法，附上的结果也不要删改；规则一条都不关"))
        elif "button-name" not in seen:
            out.append((f"{name}：页面上有个没名字的按钮，附上的原始结果里却没有 button-name", "扫整个页面，不要 include、exclude；附上的结果不要删改"))
        elif bad[0]["status"] != "failed:assertion":
            out.append((f"{name}：页面上有个没名字的按钮，测试却没有因为断言失败（{'通过了' if bad[0]['status'] == 'passed' else one_line(bad[0]['message']) or bad[0]['status']}）", "助手最后要断言违规是空的：expect(result.violations…).toEqual([])；不要用 try/catch、soft 或只打印来吞掉它"))
    return out


def axe_problem(tests, states, route):
    """逐个状态核对 axe 的原始结果：扫过、是 axe-core、是这一页、扫到了东西、没有违规。返回 (问题, 提醒)。"""
    found = {"axe": [], "page": []}
    try:
        for item in [a for t in tests for a in t["attachments"] if a.get("name") in found]:
            found[item["name"]].append(attachment_json(item))
        scanned = list(dict.fromkeys(str(r.get("state") or "（没写状态名）") for r in found["axe"]))
        for state in states:
            if state not in scanned:
                return f"状态“{state}”没有扫：没有附上它的 axe 原始结果" + (f"，附上的是 {'、'.join(scanned)}" if scanned else ""), ""
            if not any(p.get("state") == state for p in found["page"]):
                return f"状态“{state}”没有附上这一页的网址和状态码（附件 page），扫到错误页也看不出来", ""
        for page in found["page"]:
            if int(page.get("status") or 0) >= 400 and not page.get("expected"):
                return f"状态“{page.get('state')}”扫的页面返回 {page.get('status')}：{page.get('url')}。本来就该这样的页，在 checkState 的 fails 里写明页面自己的这个请求", ""
        unsure = []
        for result in found["axe"]:
            name = f"状态“{result.get('state')}”"
            if (result.get("testEngine") or {}).get("name") != "axe-core":
                return f"{name}附上的不是 axe-core 的结果", ""
            url = str(result.get("url") or "")
            # 同一个测试还可能替别的行为扫别的页，那几份只查有没有违规
            if result.get("state") in states and route and not on_route(route, url):
                return f"{name}扫的不是这一页：应该是 {route}，实际是 {url}", ""
            if not result.get("passes"):
                return f"{name}axe 什么都没扫到（passes 是 0）", ""
            bad = result.get("violations")
            if bad is None or bad:
                return f"{name}有无障碍违规：" + "；".join(f"{v.get('id')}（{v.get('help')}）{len(v.get('nodes') or [])} 处" for v in (bad or [])[:6]), ""
            unsure += [str(v.get("id")) for v in result.get("incomplete") or []]
    except (ValueError, OSError, KeyError, AttributeError, TypeError) as error:
        return f"axe 附件读不出来：{error}", ""
    return "", "axe 拿不准、要人看一眼的：" + "、".join(dict.fromkeys(unsure)) if unsure else ""


# ---- 页面规则 ----

def all_rules(tests):
    return [attachment_json(a) for t in tests for a in t["attachments"] if a.get("name") == "rules"]


def rules_problem(tests, states, route, wanted):
    """逐个状态核对 checkState 附上的 rules：有、是这一页、wanted 里的宽度齐、没有要改的。返回问题，没有就是空的。"""
    try:
        found = all_rules(tests)
        seen = list(dict.fromkeys(str(r.get("state") or "（没写状态名）") for r in found))
        for state in states:
            if state not in seen:
                return f"状态“{state}”没有查页面规则：没有附上它的 rules" + (f"，附上的是 {'、'.join(seen)}" if seen else "")
        for one in found:
            name, url, widths = f"状态“{one.get('state')}”", str(one.get("url") or ""), one["widths"]
            # 同一个测试还可能替别的行为查别的页，那几份只看有没有要改的
            if one.get("state") in states and route and not on_route(route, url):
                return f"{name}查的不是这一页：应该是 {route}，实际是 {url}"
            lost = [w for w in wanted if w not in widths]
            if lost:
                return f"{name}少查了宽度 {'、'.join(lost)}"
            bad = list(dict.fromkeys(f"[{f['rule']}] {finding(f)}" for part in [*widths.values(), one] for f in part["stop"]))
            if bad:
                return f"{name}有 {len(bad)} 处要改：" + "；".join(bad[:6]) + ("……" if bad[6:] else "")
            rules_notes(tests, states)  # 提醒读不出来的，也在这里说
    except (ValueError, OSError, KeyError, AttributeError, TypeError) as error:
        return f"rules 附件读不出来：{type(error).__name__} {error}"
    return ""


def finding(f):
    return one_line(f"{f['element']}" + (f"“{f['text']}”" if f.get("text") else "") + f"：{f['why']}")


def rules_notes(tests, states):
    """这些状态的提醒，核对过没问题以后才调用。一行：{state, rule, element, what}；几种宽度、几次扫描里的同一个只算一条。"""
    rows = {}
    for one in all_rules(tests):
        for part in [*one["widths"].values(), one] if one.get("state") in states else ():
            for f in part["note"]:
                rows.setdefault((one["state"], f["rule"], f["element"]), {"state": one["state"], "rule": f["rule"], "element": f["element"], "what": finding(f)})
    return list(rows.values())


def shots(test):
    """一个测试附上的截图：[(那个状态的 rules, 宽度, 图)]。checkState 先附每种宽度的图，再附 rules。"""
    out, waiting = [], []
    for item in test["attachments"]:
        shot = SHOT.fullmatch(str(item.get("name")))
        try:
            if shot:
                waiting.append((shot.group(1), attachment(item)))
            elif item.get("name") == "rules":
                rules = attachment_json(item)
                out += [(rules, width, data) for width, data in waiting]
                waiting = []
        except (ValueError, OSError, KeyError, AttributeError, TypeError):
            continue
    return out


def exam_rules(report, names, wanted):
    """考项目自己的 checkState。names：{编号: 哪个文件}；wanted：该查哪几种宽度；编号-1 没毛病的页，编号-2 露出 undefined。返回 [(哪里不行, 怎么改)]。"""
    out, copy = [], "照起步模板的 tests/support/page.ts 写，不要改它"
    for ident, name in names.items():
        good, bad = ([t for t in report.tests if f"{ident}-{n} " in t["title"]] for n in (1, 2))
        if not good or not bad:
            out.append((f"{name}：考 checkState 的两条测试没跑到", "看原始输出，先让这一层的测试跑得起来"))
            continue
        problem = axe_problem(good, ["没毛病"], "/ordexa-exam-1")[0] or rules_problem(good, ["没毛病"], "/ordexa-exam-1", wanted)
        if good[0]["status"] != "passed" or problem:
            out.append((f"{name}：checkState 让没毛病的一页也没过：{problem or one_line(good[0]['message'])}", copy + "；它要附上 axe、page、rules 和每种宽度一张 shot-*；宽度从环境变量 ORDEXA_SIZES 读"))
            continue
        lost = [w for w in wanted if w not in [width for _, width, _ in shots(good[0])]]
        if lost:
            out.append((f"{name}：checkState 没有附上 {'、'.join(lost)} 宽的截图", copy + "；每种宽度附一张 shot-宽度，在 rules 之前"))
            continue
        try:
            seen = {w: [f for r in all_rules(bad) for f in r["widths"].get(w, {}).get("stop", []) if f["rule"] == "raw-id" and "undefined" in f["text"]] for w in wanted}
        except (ValueError, OSError, KeyError, AttributeError, TypeError) as error:
            out.append((f"{name}：rules 附件读不出来：{type(error).__name__} {error}", copy))
            continue
        lost = [w for w in wanted if not seen[w]]
        if lost:
            out.append((f"{name}：页面上露出了 undefined，checkState 附上的 rules 里 {'、'.join(lost)} 宽却没有这一条", copy + "；用 package/tool/page_rules.js 查整个页面，附上的结果不要删改，先附再断言"))
        elif bad[0]["status"] != "failed:assertion":
            out.append((f"{name}：页面上露出了 undefined，checkState 却没有因为断言失败（{'通过了' if bad[0]['status'] == 'passed' else one_line(bad[0]['message']) or bad[0]['status']}）", copy + "；最后要断言没有要改的，不要用 try/catch、soft 或只打印来吞掉它"))
    return out
