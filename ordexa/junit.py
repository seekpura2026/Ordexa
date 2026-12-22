"""Strict JUnit XML report parser and hygiene checks (P3-3 stage A; docs/design/P3-adapters.md).

Standard library only, no global state, no runner wiring yet. A report is accepted only when it is text or bytes
within ``max_bytes``, decoded as UTF-8/UTF-16, carries no ``DOCTYPE`` or ``ENTITY`` declaration (scanned before any
XML parser sees it), parses as XML with a ``<testsuites>`` or ``<testsuite>`` root, and holds at least one named
``<testcase>``. Each testcase gets one status (passed | failed | error | skipped), with ``failure`` and ``error``
kept apart (an ``error`` is a collection/environment problem, never an assertion failure), and at most one
scenario token (default ``[SC-0012]`` -> ``SC_0012``).
"""
import math
import re
import xml.etree.ElementTree as ET

from ordexa import secrets

DEFAULT_MAX_BYTES = 16 * 1024 * 1024
DEFAULT_MAX_TEXT = 2000
DEFAULT_TOKEN_RE = r"\[\s*sc[-_](\d+)\s*\]"
_TOKEN = re.compile(DEFAULT_TOKEN_RE, re.IGNORECASE)
_FORBIDDEN = re.compile(r"<\s*!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)
_XML_DECL = re.compile(r"""^\s*<\?xml\b[^>]*?\bencoding\s*=\s*(['"])([^'"]+)\1""", re.IGNORECASE)
_UTF8 = {"utf-8", "utf8", "us-ascii", "ascii"}
_UTF16 = {"utf-16", "utf16", "utf-16le", "utf-16be", "utf-16-le", "utf-16-be"}
_RANK = {"skipped": 1, "failure": 2, "error": 3}


class JunitError(ValueError):
    """A JUnit report is refused (hygiene, encoding, format) or cannot be parsed."""


def _local(tag):
    return tag.rpartition("}")[2] if isinstance(tag, str) else None


def _positive(value, name):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise JunitError("{} must be a positive integer".format(name))


def _token_pattern(token_re):
    if token_re is None:
        return _TOKEN, True
    if isinstance(token_re, str):
        try:
            return re.compile(token_re), False
        except re.error as exc:
            raise JunitError("invalid token_re: {}".format(exc))
    if isinstance(token_re, re.Pattern):
        return token_re, False
    raise JunitError("token_re must be a regular expression string or a compiled pattern")


def _decode(data, max_bytes):
    """(text, source family) from str or bytes; rejects oversize, binary, unsupported encodings and NULs."""
    if isinstance(data, str):
        try:
            size = len(data.encode("utf-8"))
        except UnicodeEncodeError:
            raise JunitError("report text is not valid Unicode (unpaired surrogate)")
        if size > max_bytes:
            raise JunitError("report is {} bytes, over the {} byte limit".format(size, max_bytes))
        text, source = data, None
    elif isinstance(data, (bytes, bytearray, memoryview)):
        raw = bytes(data)
        if len(raw) > max_bytes:
            raise JunitError("report is {} bytes, over the {} byte limit".format(len(raw), max_bytes))
        if raw.startswith((b"\x00\x00\xfe\xff", b"\xff\xfe\x00\x00")):
            raise JunitError("UTF-32 JUnit reports are not supported; use UTF-8 or UTF-16")
        try:
            if raw.startswith(b"\xef\xbb\xbf"):
                text, source = raw.decode("utf-8-sig"), _UTF8
            elif raw.startswith((b"\xff\xfe", b"\xfe\xff")):
                text, source = raw.decode("utf-16"), _UTF16
            else:
                text, source = raw.decode("utf-8"), _UTF8
        except UnicodeDecodeError as exc:
            raise JunitError("report is not valid UTF-8/UTF-16 text: {}".format(exc))
    else:
        raise JunitError("report must be str or bytes, not {}".format(type(data).__name__))
    if "\x00" in text:
        raise JunitError("report contains NUL characters (not XML text)")
    if text.startswith("\ufeff"):
        text = text[1:]
    declared = _XML_DECL.match(text)
    if declared:
        name = declared.group(2).strip()
        low = name.lower()
        if low not in _UTF8 | _UTF16:
            raise JunitError("unsupported XML encoding {!r}: JUnit reports must be UTF-8 or UTF-16".format(name))
        if source is _UTF8 and low in _UTF16:
            raise JunitError("XML declaration says {} but the report is UTF-8".format(name))
        if source is _UTF16 and low in _UTF8:
            raise JunitError("XML declaration says {} but the report is UTF-16".format(name))
    return text


def _read(data, max_bytes):
    """The decoded report text after the pre-parse DOCTYPE/ENTITY scan."""
    text = _decode(data, max_bytes)
    found = _FORBIDDEN.search(text)
    if found:
        raise JunitError("{} declarations are not allowed in JUnit reports (rejected before XML parsing)".format(
            found.group(1).upper()))
    return text


def _tokens_of(name, pattern, default):
    """Distinct scenario tokens in a testcase name, normalized to Ordexa token form."""
    found = []
    for match in pattern.finditer(name):
        if default:
            token = "SC_" + match.group(1)
        else:
            raw = match.group(1) if pattern.groups else match.group(0)
            token = (raw or "").strip().replace("-", "_").upper()
            if not token:
                raise JunitError("token_re matched an empty token in testcase {!r}".format(name))
        if token not in found:
            found.append(token)
    return found


def _clean(value, limit):
    """Redact secret-shaped text (secrets.redact), then truncate; empty becomes None."""
    if value is None:
        return None
    value = secrets.redact(value)[:limit]
    return value or None


def _seconds(raw):
    if raw is None or not raw.strip():
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) and value >= 0 else None


def _elements(root):
    """Document-order ``<testcase>`` elements under testsuites/testsuite containers (iterative, no recursion)."""
    found, stack = [], [root]
    while stack:
        elem = stack.pop()
        tag = _local(elem.tag)
        if tag == "testcase":
            found.append(elem)
            continue
        if elem is not root and tag not in ("testsuite", "testsuites"):
            continue
        stack.extend(reversed(list(elem)))
    return found


def _outcome(elem, limit):
    """Status and the winning failure/error/skipped details (error > failure > skipped > passed)."""
    best = None
    for child in elem:
        tag = _local(child.tag)
        if tag in _RANK and (best is None or _RANK[tag] > best[0]):
            best = (_RANK[tag], tag, child)
    if best is None:
        return "passed", None, None, None
    status = {"failure": "failed", "error": "error", "skipped": "skipped"}[best[1]]
    child = best[2]
    message = _clean(child.get("message"), limit)
    text = _clean("".join(child.itertext()), limit)
    kind = _clean(child.get("type"), limit)
    return status, message, text, kind


def parse_report(data, *, token_re=None, max_bytes=DEFAULT_MAX_BYTES, max_text=DEFAULT_MAX_TEXT):
    """Parse one JUnit XML report (str or bytes) into:
    ``{"cases": [...], "by_token": {...}, "duplicates": {...}, "untracked": [...], "skipped_tokens": [...],
    "counts": {...}}``.

    Each case is ``{name, classname, time, token, status, message, text, type}``. ``by_token`` holds tokens
    carried by exactly one testcase; ``duplicates`` maps a token on two or more testcases to all its cases;
    ``untracked`` lists cases without a token; ``skipped_tokens`` names unique tokens whose testcase is skipped.
    Element names match by local name (XML namespaces ignored); attributes are unqualified ``name``, ``classname``,
    ``time``, ``message``, ``type``. A testcase carrying two different tokens is refused.
    """
    _positive(max_bytes, "max_bytes")
    _positive(max_text, "max_text")
    pattern, default = _token_pattern(token_re)
    try:
        root = ET.fromstring(_read(data, max_bytes))
    except ET.ParseError as exc:
        raise JunitError("invalid JUnit XML: {}".format(exc))
    except (ValueError, LookupError, RecursionError) as exc:
        raise JunitError("invalid JUnit XML: {}".format(exc))
    root_tag = _local(root.tag)
    if root_tag not in ("testsuites", "testsuite"):
        raise JunitError("not a JUnit report: root element is <{}>".format(root_tag or "?"))
    elements = _elements(root)
    if not elements:
        raise JunitError("JUnit report contains no testcases")
    cases, by_token, duplicates, untracked = [], {}, {}, []
    for elem in elements:
        name = elem.get("name")
        if name is None:
            raise JunitError("testcase without a name attribute")
        if not name.strip():
            raise JunitError("testcase has an empty name")
        tokens = _tokens_of(name, pattern, default)
        if len(tokens) > 1:
            raise JunitError("testcase {!r} carries more than one scenario token: {}".format(
                name, ", ".join(tokens)))
        token = tokens[0] if tokens else None
        status, message, text, kind = _outcome(elem, max_text)
        case = {"name": name, "classname": elem.get("classname") or "", "time": _seconds(elem.get("time")),
                "token": token, "status": status, "message": message, "text": text, "type": kind}
        cases.append(case)
        if token is None:
            untracked.append(case)
        elif token in by_token:
            duplicates.setdefault(token, [by_token.pop(token)]).append(case)
        elif token in duplicates:
            duplicates[token].append(case)
        else:
            by_token[token] = case
    counts = {status: sum(1 for c in cases if c["status"] == status)
              for status in ("passed", "failed", "error", "skipped")}
    counts.update(total=len(cases), tokens=len(by_token) + len(duplicates), untracked=len(untracked),
                  duplicates=len(duplicates))
    return {"cases": cases, "by_token": by_token, "duplicates": duplicates, "untracked": untracked,
            "skipped_tokens": sorted(t for t, c in by_token.items() if c["status"] == "skipped"),
            "counts": counts}


def validate(report, expected=None):
    """Reasons a parsed report is not acceptable for a run (empty list when it is): duplicate tokens, token
    testcases that were skipped, and when ``expected`` is given, expected tokens with no testcase."""
    problems = []
    for token, cases in sorted(report.get("duplicates", {}).items()):
        names = ", ".join("{}{}".format(c["classname"] + "::" if c["classname"] else "", c["name"]) for c in cases)
        problems.append("token {} is on {} testcases: {}".format(token, len(cases), names))
    for token in report.get("skipped_tokens", []):
        case = report["by_token"][token]
        label = "{}{}".format(case["classname"] + "::" if case["classname"] else "", case["name"])
        problems.append("token {} is on a skipped testcase: {}".format(token, label))
    if expected is not None:
        for token in sorted(set(expected)):
            if token not in report.get("by_token", {}) and token not in report.get("duplicates", {}):
                problems.append("no testcase carries token {}".format(token))
    return problems


def acceptable(report, expected=None):
    """True when ``validate(report, expected)`` finds nothing."""
    return not validate(report, expected)


def check_report(data, *, expected=None, token_re=None, max_bytes=DEFAULT_MAX_BYTES, max_text=DEFAULT_MAX_TEXT):
    """Parse and validate in one call: every reason the report is unacceptable (hygiene/format errors included)."""
    try:
        report = parse_report(data, token_re=token_re, max_bytes=max_bytes, max_text=max_text)
    except JunitError as exc:
        return [str(exc)]
    return validate(report, expected)
