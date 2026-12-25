"""读测试工具的原始报告。每个测试读成一行：完整标题、结果、说明、axe 附件。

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
NOT_READY = re.compile(r"net::ERR_|NS_ERROR_|ECONNREFUSED|ECONNRESET|Cannot find (module|package)|SyntaxError", re.I)


class Report:
    def __init__(self):
        self.tests = []     # {title, status, message, attachments}
        self.problems = []  # 不属于任何一条测试的错误：找不到模块、网站起不来……

    def add(self, title, status, message="", attachments=()):
        self.tests.append({"title": title, "status": status, "message": message.strip()[:1500], "attachments": list(attachments)})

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
            report.add(title, status, message)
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
                report.add(" › ".join([*titles, spec.get("title") or ""]), status, message, attachments)
        for child in suite.get("suites") or []:
            walk(child, [*titles, child.get("title") or ""])

    for top in data.get("suites") or []:
        walk(top, [])
    return report


# ---- JUnit ----

def junit_status(case):
    if case.find("skipped") is not None:
        return "skipped", ""
    error, failure = case.find("error"), case.find("failure")
    if error is not None:
        return "failed:error", f"{error.get('type') or ''} {error.get('message') or ''} {error.text or ''}"
    if failure is None:
        return ("flaky" if case.find("flakyFailure") is not None or case.find("rerunFailure") is not None else "passed"), ""
    text = f"{failure.get('message') or ''}\n{failure.text or ''}"
    name = re.match(r"\s*([\w.]*(?:Error|Exception))\b", failure.get("type") or "") or re.match(r"\s*([\w.]*(?:Error|Exception))\b", text)
    is_assertion = not name or re.search(r"assert|expect|equal|compar", name.group(1), re.I)
    return ("failed:assertion" if is_assertion and not NOT_READY.search(text) else "failed:error"), text


def read_junit(path):
    report = Report()
    for case in ET.parse(str(path)).iter("testcase"):
        status, message = junit_status(case)
        report.add(f"{case.get('classname') or ''} › {case.get('name') or ''}", status, message)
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


def attachment_json(item):
    if item.get("body"):
        return json.loads(base64.b64decode(item["body"]))
    return json.loads(Path(item["path"]).read_text(encoding="utf-8"))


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
            if int(page.get("status") or 0) >= 400:
                return f"状态“{page.get('state')}”扫的页面返回 {page.get('status')}：{page.get('url')}", ""
        unsure = []
        for result in found["axe"]:
            name = f"状态“{result.get('state')}”"
            if (result.get("testEngine") or {}).get("name") != "axe-core":
                return f"{name}附上的不是 axe-core 的结果", ""
            url = str(result.get("url") or "")
            # 同一个测试还可能替别的行为扫别的页，那几份只查有没有违规
            if result.get("state") in states and route and not route_regex(route).fullmatch(urlsplit(url).path or "/"):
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
