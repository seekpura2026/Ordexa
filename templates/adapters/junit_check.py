#!/usr/bin/env python3
"""Drive a build, smoke or p95 check through Ordexa's JUnit adapter (standard library, Python 3.9+).

Usage: python junit_check.py <build|smoke|p95> --token SC_0001 [--token ...] [--report <path>]
                             [options] [-- <command...>]

--report defaults to $ORDEXA_REPORT, which the JUnit runner always exports. One <testcase> is
written per token (classname "check", name "<kind> [<token>]"); every token gets the same result.
A check failure writes the report and exits 1 (a <failure type="AssertionError"> with bounded,
redacted output). Bad arguments or a report write failure write no report and exit 2.
"""
import http.client
import math
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

TOKEN_RE = re.compile(r"^SC_[0-9]+$")
EXPECT_RE = re.compile(r"^[1-5](?:[0-9]{2}|[xX]{2})$")
REDACTED = "[redacted]"
TAIL = 500
_OPTIONS = {
    "build": {"--timeout": "timeout"},
    "smoke": {"--url": "urls", "--expect-status": "expect", "--timeout": "timeout"},
    "p95": {"--max-ms": "max_ms", "--samples": "samples", "--timeout": "timeout"},
}
_MULTI = ("tokens", "urls")
_DEFAULTS = {"build": 1800.0, "smoke": 10.0, "p95": 300.0}
_REDACTIONS = (
    (re.compile(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+"), r"\1 " + REDACTED),
    (re.compile(r"(?i)\b(api[_-]?key|access[_-]?key|secret|token|password|passwd)\b(\s*[:=]\s*)"
                r"[\"']?[^\s\"',;]+[\"']?"), r"\1\2" + REDACTED),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), REDACTED),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), REDACTED),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"), REDACTED),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,}"), REDACTED),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"), REDACTED),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{35}"), REDACTED),
    (re.compile(r"\b[sr]k_live_[0-9A-Za-z]{24,}\b"), REDACTED),
    (re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"), REDACTED),
)
_LONG_TOKEN = re.compile(r"(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{32,}(?![A-Za-z0-9_-])")
_XML_BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_USAGE = """usage: junit_check.py <build|smoke|p95> --token SC_0001 [--token ...] [--report <path>]
                        [options] [-- <command...>]

build  --timeout SEC (default 1800) -- <build command argv...>
smoke  --url URL (repeatable) [--expect-status 200|2xx] [--timeout SEC (default 10)]
p95    --max-ms FLOAT --samples N (default 10) [--timeout SEC (default 300)] -- <command argv...>

--report defaults to $ORDEXA_REPORT. Exit codes: 0 passed, 1 check failed (report written),
2 bad arguments or report write failure (no report written)."""


class UsageError(Exception):
    """The command line is invalid; nothing is run and no report is written."""


def _redact(text):
    text = str(text)
    for pattern, replacement in _REDACTIONS:
        text = pattern.sub(replacement, text)

    def mask(match):
        value = match.group(0)
        return REDACTED if any(ch.isdigit() for ch in value) else value

    return _LONG_TOKEN.sub(mask, text)


def _tail(text, limit=TAIL):
    """Redacted, XML-safe tail of at most ``limit`` characters (redaction happens before truncation)."""
    text = _XML_BAD.sub("", _redact(text))
    if len(text) <= limit:
        return text
    return "..." + text[-(limit - 3):]


def _decode(data):
    if data is None:
        return ""
    if isinstance(data, bytes):
        return data.decode("utf-8", "replace")
    return str(data)


def _fmt(number):
    return "{:g}".format(float(number))


def _positive_float(value, name, default=None):
    if value is None:
        if default is None:
            raise UsageError("{} is required".format(name))
        return float(default)
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise UsageError("{} must be a positive number".format(name))
    if not math.isfinite(number) or number <= 0:
        raise UsageError("{} must be a positive number".format(name))
    return number


def _split_command(args):
    if "--" in args:
        at = args.index("--")
        return args[:at], args[at + 1:]
    return args, None


def _valid_url(url):
    if not url or any(ch.isspace() or ord(ch) < 32 for ch in url):
        raise UsageError("bad --url {!r}".format(url))
    try:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname
    except ValueError:
        raise UsageError("bad --url {!r}".format(url))
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc or not host:
        raise UsageError("bad --url {!r}: use an absolute http(s) URL".format(url))


def parse_args(argv):
    """Validated options for one check kind; raises UsageError on anything invalid."""
    if not argv:
        raise UsageError("missing check kind (build, smoke or p95)")
    kind = argv[0]
    if kind not in _OPTIONS:
        raise UsageError("unknown check kind {!r}; expected build, smoke or p95".format(kind))
    head, command = _split_command(argv[1:])
    opts = {"kind": kind, "tokens": [], "urls": [], "report": None, "timeout": None,
            "expect": None, "max_ms": None, "samples": None, "command": command}
    table = _OPTIONS[kind]
    index = 0
    while index < len(head):
        item = head[index]
        if not item.startswith("--"):
            raise UsageError("unexpected argument {!r} (put a command after --)".format(item))
        name, eq, value = item.partition("=")
        if name == "--token":
            key = "tokens"
        elif name == "--report":
            key = "report"
        elif name in table:
            key = table[name]
        else:
            raise UsageError("unknown option {} for {}".format(name, kind))
        if not eq:
            index += 1
            if index >= len(head):
                raise UsageError("{} needs a value".format(name))
            value = head[index]
        if key in _MULTI:
            opts[key].append(value)
        else:
            if opts[key] is not None:
                raise UsageError("{} given more than once".format(name))
            opts[key] = value
        index += 1
    return _validate(opts)


def _validate(opts):
    kind = opts["kind"]
    if not opts["tokens"]:
        raise UsageError("at least one --token is required")
    seen = set()
    for token in opts["tokens"]:
        if not TOKEN_RE.match(token):
            raise UsageError("bad token {!r}: expected SC_<digits>".format(token))
        if token in seen:
            raise UsageError("duplicate token {}".format(token))
        seen.add(token)
    report = opts["report"] if opts["report"] is not None else os.environ.get("ORDEXA_REPORT")
    if not report:
        raise UsageError("a report path is required: --report <path> or ORDEXA_REPORT")
    opts["report"] = report
    if kind == "build":
        if not opts["command"]:
            raise UsageError("build needs a command after --")
        opts["timeout"] = _positive_float(opts["timeout"], "--timeout", _DEFAULTS[kind])
    elif kind == "smoke":
        if opts["command"] is not None:
            raise UsageError("smoke takes no -- command")
        if not opts["urls"]:
            raise UsageError("smoke needs at least one --url")
        for url in opts["urls"]:
            _valid_url(url)
        expect = opts["expect"] if opts["expect"] is not None else "200"
        if not EXPECT_RE.match(expect):
            raise UsageError("bad --expect-status {!r}: use 200 or 2xx".format(expect))
        opts["expect"] = expect.lower()
        opts["timeout"] = _positive_float(opts["timeout"], "--timeout", _DEFAULTS[kind])
    else:
        if not opts["command"]:
            raise UsageError("p95 needs a command after --")
        opts["max_ms"] = _positive_float(opts["max_ms"], "--max-ms")
        samples = opts["samples"] if opts["samples"] is not None else "10"
        if not re.match(r"^[0-9]+$", samples) or int(samples) < 1:
            raise UsageError("--samples must be an integer >= 1")
        opts["samples"] = int(samples)
        opts["timeout"] = _positive_float(opts["timeout"], "--timeout", _DEFAULTS[kind])
    return opts


def run_command(argv, timeout):
    """Run argv without a shell; return elapsed seconds, returncode, timeout/error flags and merged output."""
    started = time.monotonic()
    try:
        done = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        return {"elapsed": time.monotonic() - started, "returncode": None, "timeout": True,
                "error": None, "output": _decode(exc.stdout) + _decode(exc.stderr)}
    except OSError as exc:
        return {"elapsed": time.monotonic() - started, "returncode": None, "timeout": False,
                "error": str(exc), "output": ""}
    return {"elapsed": time.monotonic() - started, "returncode": done.returncode, "timeout": False,
            "error": None, "output": _decode(done.stdout)}


def check_build(command, timeout):
    result = run_command(command, timeout)
    if result["timeout"]:
        return False, "build command timed out after {}s".format(_fmt(timeout)), _tail(result["output"])
    if result["error"]:
        return False, "build command could not start: " + _redact(result["error"]), _tail(result["output"])
    if result["returncode"] != 0:
        return (False, "build command failed with exit code {}".format(result["returncode"]),
                _tail(result["output"]))
    return True, "build command passed", ""


def _status_matches(status, expect):
    if expect.endswith("xx"):
        return 100 <= status <= 999 and str(status)[0] == expect[0]
    return status == int(expect)


def check_smoke(urls, expect, timeout):
    problems = []
    for url in urls:
        try:
            request = urllib.request.Request(url, method="GET", headers={"User-Agent": "ordexa-junit-check/1"})
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    status = int(response.status)
            except urllib.error.HTTPError as exc:
                status = int(exc.code)
                exc.close()
            if not _status_matches(status, expect):
                problems.append("{}: status {} (expected {})".format(_redact(url), status, expect))
        except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as exc:
            reason = getattr(exc, "reason", exc)
            problems.append("{}: {}".format(_redact(url), _redact(str(reason))))
    if problems:
        message = "smoke check failed: {} of {} URLs did not match {}".format(len(problems), len(urls), expect)
        return False, message, _tail("\n".join(problems))
    return True, "smoke check passed: {} URL(s) matched {}".format(len(urls), expect), ""


def p95_ms(times):
    """Nearest-rank p95: sort ascending and take index ceil(0.95 * N) - 1."""
    if not times:
        raise ValueError("p95 needs at least one sample")
    ordered = sorted(times)
    rank = (95 * len(ordered) + 99) // 100
    return ordered[rank - 1]


def check_p95(command, max_ms, samples, timeout):
    times = []
    for index in range(1, samples + 1):
        result = run_command(command, timeout)
        if result["timeout"]:
            return (False, "p95 sample {} timed out after {}s".format(index, _fmt(timeout)),
                    _tail(result["output"]))
        if result["error"]:
            return (False, "p95 sample {} could not start: {}".format(index, _redact(result["error"])),
                    _tail(result["output"]))
        if result["returncode"] != 0:
            return (False, "p95 sample {} failed with exit code {}".format(index, result["returncode"]),
                    _tail(result["output"]))
        times.append(result["elapsed"] * 1000.0)
    value = p95_ms(times)
    listed = ", ".join("{:.2f}".format(ms) for ms in times)
    summary = "samples={} p95={:.2f} ms max_ms={:.2f} ms rank=ceil(0.95*{})".format(
        len(times), value, max_ms, len(times))
    details = _tail("times_ms=[{}]\n{}".format(listed, summary))
    if value <= max_ms:
        return True, "p95 {:.2f} ms <= max {:.2f} ms over {} sample(s)".format(value, max_ms, len(times)), ""
    return False, "p95 {:.2f} ms exceeds max {:.2f} ms over {} sample(s)".format(value, max_ms, len(times)), details


def make_report(kind, tokens, passed, message, details, elapsed):
    """JUnit XML bytes: one <testcase classname="check"> per token, same outcome for all tokens."""
    suite = ET.Element("testsuite", {
        "name": "ordexa junit_check {}".format(kind),
        "tests": str(len(tokens)),
        "failures": "0" if passed else str(len(tokens)),
        "errors": "0",
        "skipped": "0",
        "time": "{:.3f}".format(elapsed),
    })
    for token in tokens:
        case = ET.SubElement(suite, "testcase", {
            "classname": "check",
            "name": "{} [{}]".format(kind, token),
            "time": "{:.3f}".format(elapsed),
        })
        if not passed:
            failure = ET.SubElement(case, "failure", {
                "message": _tail(message, 300),
                "type": "AssertionError",
            })
            failure.text = _tail(details)
    return ET.tostring(suite, encoding="utf-8", xml_declaration=True)


def write_report(path, data):
    try:
        with open(path, "wb") as handle:
            handle.write(data)
    except OSError:
        try:
            if os.path.isfile(path):
                os.unlink(path)
        except OSError:
            pass
        raise


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-h", "--help"):
        print(_USAGE)
        return 0
    try:
        opts = parse_args(args)
    except UsageError as exc:
        print("junit_check: " + str(exc), file=sys.stderr)
        return 2
    started = time.monotonic()
    kind = opts["kind"]
    if kind == "build":
        passed, message, details = check_build(opts["command"], opts["timeout"])
    elif kind == "smoke":
        passed, message, details = check_smoke(opts["urls"], opts["expect"], opts["timeout"])
    else:
        passed, message, details = check_p95(opts["command"], opts["max_ms"], opts["samples"], opts["timeout"])
    elapsed = time.monotonic() - started
    data = make_report(kind, opts["tokens"], passed, message, details, elapsed)
    try:
        write_report(opts["report"], data)
    except OSError as exc:
        print("junit_check: cannot write report {}: {}".format(opts["report"], exc), file=sys.stderr)
        return 2
    outcome = "passed" if passed else "failed"
    line = " ".join(message.split())
    print("junit_check {}: {} - {} (tokens={}, report={})".format(
        kind, outcome, line, len(opts["tokens"]), opts["report"]))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
