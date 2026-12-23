#!/usr/bin/env python3
"""Validate that a required evidence artifact contains a usable result.

The execution gate already proves that a command exited 0 and that a file with
the expected name exists. This module adds the next positive check: a file
named `junit` must parse as a test report (or as a structured host-run
payload), a `business_oracle` must carry object/postcondition/readback fields,
and a report artifact must not be a pre-written placeholder. It is a format
and provenance check, not a proof that arbitrary business assertions are
semantically complete.
"""
from __future__ import annotations

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

PLACEHOLDER = {
    "ordinary text", "not executed", "not run", "todo", "tbd", "placeholder",
    "fake", "none", "n/a", "na", "ok", "pass", "passed", "success",
}

JUNIT_XML_SUFFIXES = {".xml", ".junit"}
ARTIFACT_KINDS = {
    "junit", "business_oracle", "contract_report", "migration_log",
    "security_report", "trace", "perf_report", "ai_eval_report",
    "recovery_trace", "concurrency_trace", "event_trace", "install_log",
    "axe_report", "keyboard_trace", "layout_metrics", "visual_review",
    "db_snapshot", "readback", "request_response", "screenshot",
}
BUSINESS_KEYS = ("object_id", "postcondition", "readback")
STATUS_KEYS = ("status", "result", "verdict")
PASS_VALUES = {"pass", "passed", "success", "succeeded", "verified", "live_verified", "ok"}


def _norm(value) -> str:
    return "" if value is None else str(value).strip()


def _inside(root: Path, path: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _placeholder(text: str) -> bool:
    low = text.strip().lower()
    return low in PLACEHOLDER or "ordinary text" in low or low.startswith("not executed")


def _status_pass(doc: dict) -> bool:
    for key in STATUS_KEYS:
        value = _norm(doc.get(key)).lower()
        if value:
            return value in PASS_VALUES
    return False


PROBE_REQUIRED = ("provider_id", "configuration_status", "result", "live",
                  "checked_at", "credential_source", "probe_command", "evidence")


ISO_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$")


def _valid_timestamp(value) -> bool:
    text = "" if value is None else str(value).strip()
    if not ISO_TIMESTAMP.fullmatch(text):
        return False
    try:
        from datetime import datetime
        datetime.fromisoformat(text.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def _provider_probe(doc, expected_provider: str) -> list[str]:
    """Validate a provider probe receipt against its factual configuration."""
    if not isinstance(doc, dict):
        return ["provider_probe must be a JSON object"]
    missing = [k for k in PROBE_REQUIRED if not _norm(doc.get(k))]
    if missing:
        return [f"provider_probe missing {missing}"]
    errors: list[str] = []
    for key in ("provider_id", "configuration_status", "result", "live",
                "checked_at", "credential_source", "probe_command"):
        if not isinstance(doc.get(key), str) or not doc.get(key).strip():
            errors.append(f"{key} must be a non-empty string")
    provider = _norm(doc.get("provider_id"))
    if expected_provider and provider != expected_provider:
        errors.append(f"provider_id {provider!r} does not match receipt {expected_provider!r}")
    configuration = _norm(doc.get("configuration_status")).upper()
    result = _norm(doc.get("result")).upper()
    live = _norm(doc.get("live")).upper()
    if not _valid_timestamp(doc.get("checked_at")):
        errors.append("checked_at is not a valid ISO-8601 timestamp")
    expected_command = (f"pytest tests/providers/{expected_provider}_contract_test.py::test_probe"
                        if expected_provider else "")
    if expected_command and _norm(doc.get("probe_command")) != expected_command:
        errors.append(f"probe_command must be {expected_command!r}")
    evidence = doc.get("evidence")
    if not isinstance(evidence, dict):
        errors.append("provider_probe evidence must be an object")
        evidence = {}
    if configuration == "NOT_CONFIGURED":
        if result != "CONFIGURATION_REQUIRED":
            errors.append(f"NOT_CONFIGURED probe must report CONFIGURATION_REQUIRED, got {result!r}")
        if live != "NOT_RUN":
            errors.append(f"NOT_CONFIGURED probe must report live=NOT_RUN, got {live!r}")
        live_keys = [k for k in ("request_id", "response_digest", "latency_ms", "observed_at")
                     if k in evidence]
        if live_keys:
            errors.append(f"NOT_CONFIGURED probe carries live evidence fields {live_keys}")
        if any(_norm(doc.get(k)).lower() in PASS_VALUES for k in STATUS_KEYS):
            errors.append("NOT_CONFIGURED probe claims a PASS")
    elif configuration == "CONFIGURED":
        if result != "LIVE_VERIFIED":
            errors.append(f"CONFIGURED probe must report LIVE_VERIFIED, got {result!r}")
        if live != "LIVE":
            errors.append(f"CONFIGURED probe must report live=LIVE, got {live!r}")
        request_id = evidence.get("request_id")
        if not isinstance(request_id, str) or not request_id.strip():
            errors.append("LIVE probe request_id must be a non-empty string")
        latency = evidence.get("latency_ms")
        if isinstance(latency, bool) or not isinstance(latency, int) or latency < 0:
            errors.append("LIVE probe latency_ms must be a non-negative integer")
        if not _valid_timestamp(evidence.get("observed_at")):
            errors.append("LIVE probe observed_at is not a valid ISO-8601 timestamp")
        digest = _norm(evidence.get("response_digest")).lower()
        if not digest or not re.fullmatch(r"(sha256:)?[0-9a-f]{32,128}", digest):
            errors.append("LIVE probe response_digest is not a hex digest")
    else:
        errors.append(f"provider_probe configuration_status {configuration!r} is not NOT_CONFIGURED/CONFIGURED")
    return errors


def _junit_json(doc, command: str) -> list[str]:
    if not isinstance(doc, dict):
        return ["junit artifact JSON is not an object"]
    errors: list[str] = []
    if "exit_code" in doc:
        try:
            code = int(doc.get("exit_code"))
        except Exception:
            return [f"junit run payload has non-integer exit_code={doc.get('exit_code')!r}"]
        if code != 0:
            errors.append(f"junit run payload exit_code={code}")
        declared = _norm(doc.get("command"))
        if not declared:
            errors.append("junit run payload has no command")
        elif command and declared != command:
            errors.append("junit run payload command does not match acceptance")
        if not ("stdout" in doc or "stderr" in doc):
            errors.append("junit run payload has no stdout/stderr")
        return errors
    if "tests" in doc:
        try:
            tests = int(doc.get("tests"))
            failures = int(doc.get("failures") or 0)
            errs = int(doc.get("errors") or 0)
            skipped = int(doc.get("skipped") or 0)
        except Exception:
            return ["junit JSON has non-integer test counts"]
        if tests <= 0:
            errors.append("junit reports zero tests")
        if failures or errs:
            errors.append(f"junit reports failures={failures} errors={errs}")
        if skipped >= tests:
            errors.append("junit reports every test skipped")
        return errors
    return ["junit artifact is neither JUnit XML nor a structured run/test payload"]


def _junit_xml(text: str) -> list[str]:
    try:
        root = ET.fromstring(text)
    except Exception as exc:
        return [f"junit XML does not parse: {type(exc).__name__}"]
    if root.tag not in {"testsuite", "testsuites"}:
        return [f"junit XML root is {root.tag!r}, not testsuite"]
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    cases = []
    for suite in suites:
        cases.extend(suite.findall("testcase"))
    tests = len(cases)
    failures = 0
    errors = 0
    skipped = 0
    declared_tests = 0
    for suite in suites:
        declared_tests += _int(suite.get("tests"))
        failures += _int(suite.get("failures"))
        errors += _int(suite.get("errors"))
        skipped += _int(suite.get("skipped"))
    failures += len(root.findall(".//failure"))
    errors += len(root.findall(".//error"))
    skipped += len(root.findall(".//skipped"))
    out: list[str] = []
    if tests <= 0:
        out.append("junit XML has no testcase element")
    elif declared_tests and declared_tests < tests:
        out.append("junit XML testcase count exceeds declared tests")
    if declared_tests and not tests:
        out.append("junit XML declares tests but contains no testcase")
    if failures or errors:
        out.append(f"junit XML reports failures={failures} errors={errors}")
    if tests and skipped >= tests:
        out.append("junit XML reports every test skipped")
    return out


def _int(value) -> int:
    try:
        return int(value or 0)
    except Exception:
        return 0


def _json_artifact(text: str) -> dict | list | None:
    try:
        return json.loads(text)
    except Exception:
        return None


COUNT_NOUNS = (r"successor|duplicate|record|row|capture|payment|extra|occurrence|"
               r"entry|plan|grant|package|freeze|charge|error")
STRONG_ZERO = re.compile(
    r"(?:\bzero\s+(?:" + COUNT_NOUNS + r")s?\b|\bnone\b|零个|0\s*个|为零|"
    r"不生成|不产生|没有任何|无任何)", re.I)
DUPLICATE_ZERO = re.compile(
    r"(?:不重复|不得重复|禁止重复|不得再|禁止再|不再重复|"
    r"\bno\s+(?:duplicate|duplicated|repeat|repeated|extra)\b)", re.I)
NEG_ZERO = re.compile(
    r"(?:不得|禁止).{0,16}(?:部分|负|空|重复|超额|超扣|缺失)", re.I)
ONE_POST = re.compile(
    r"(?:\bexactly\s+one\b|\bsingle\b|\bone\s+(?:" + COUNT_NOUNS + r")s?\b|"
    r"恰好一|唯一)", re.I)


def _same_value(observed, expected) -> bool:
    """Compare JSON values without letting truthiness or numeric coercion pass.

    ``true`` is not ``1``, and two adjacent 64-bit integers remain distinct:
    JSON values are compared by type and exact value, recursively for objects
    and arrays.
    """
    if observed is None or expected is None:
        return observed is None and expected is None
    if isinstance(observed, bool) or isinstance(expected, bool):
        return isinstance(observed, bool) and isinstance(expected, bool) \
            and observed == expected
    if isinstance(observed, int) and isinstance(expected, int):
        return observed == expected
    if isinstance(observed, float) and isinstance(expected, float):
        return observed == expected
    if isinstance(observed, (int, float)) and isinstance(expected, (int, float)):
        return False
    if isinstance(observed, str) and isinstance(expected, str):
        return observed.strip() == expected.strip()
    if isinstance(observed, dict) and isinstance(expected, dict):
        return set(observed) == set(expected) and all(
            _same_value(observed[key], expected[key]) for key in observed)
    if isinstance(observed, list) and isinstance(expected, list):
        return len(observed) == len(expected) and all(
            _same_value(a, b) for a, b in zip(observed, expected))
    return False


# A journey's expected outcome may name the query and restate its postcondition.
# Those strings describe how to read the result, not fields the response must
# contain; only the remaining keys are business values to compare.
EXPECTED_METADATA_KEYS = {"readback", "postcondition", "query", "description"}


def _business_expected(expected: dict) -> dict:
    """Drop query/postcondition descriptions from an expected-value object."""
    return {key: value for key, value in expected.items()
            if not (key in EXPECTED_METADATA_KEYS and isinstance(value, str))}


# A postcondition is prose, but a comparison inside it is a business
# obligation. The extractor below recognizes the documented forms
# (`must be STORED`, `reads PAID`, `状态必须是 STORED`) and close variants,
# keeps quoted multi-word values intact, parses typed literals, and checks
# every assertion in the sentence. Narrative prose without a comparable value
# (`The order must be paid`) stays prose.
_EN_MODAL = r"(?:must|shall|should|may|can|cannot|can't|will|would)"
_EN_NEG = r"(?:not|never)"
_EN_VERB = (
    r"be\s+set\s+to|be\s+updated\s+to|be\s+changed\s+to|be\s+transitioned\s+to|"
    r"is\s+set\s+to|is\s+updated\s+to|is\s+changed\s+to|was\s+set\s+to|"
    r"be\s+equal(?:\s+to)?|equal(?:\s+to)?|=="
    r"|becomes?|reads?|returns?|shows?|displays?|reports?|contains?|has|have"
    r"|transitions?\s+to|moves?\s+to|changes?\s+to|sets?\s+to|updates?\s+to"
    r"|is|are|be|!="
)
_VALUE = (
    r'"(?:\\.|[^"\\])*"'
    r"|'(?:\\.|[^'\\])*'"
    r"|`[^`]+`|“[^”]+”|‘[^’]+’|「[^」]+」"
    r"|[A-Za-z0-9_][\w.:-]*|[一-鿿][一-鿿\w.:-]*"
)
# The verb may be followed by an object before the comparable value
# ("the page shows the order as PAID", "the API returns the order with
# status PAID"). The object is not the field; the trailing status word is.
_EN_TAIL = (
    r"(?:\s+(?:the|a|an)\s+[A-Za-z_][\w.-]*(?:\s+[A-Za-z_][\w.-]*){0,2}\s+"
    r"(?:as|to\s+be|with\s+(?P<objfield>status|state|code|result|value|outcome)))"
)
_EN_ASSERT = re.compile(
    r"(?:(?P<field>[A-Za-z_][\w.-]*)\s+)?"
    r"(?:" + _EN_MODAL + r"\s+)?"
    r"(?:(?P<neg>" + _EN_NEG + r")\s+)?"
    r"(?P<verb>" + _EN_VERB + r")(?![A-Za-z0-9_])"
    r"(?:" + _EN_TAIL + r")?\s*(?P<value>" + _VALUE + r")",
    re.I)
_ZH_MODAL = r"(?:必须|应当|应该|需要|(?<!必)须|需|应)"
_ZH_VERB_MODAL = (
    r"不得为|不能为|不可为|不应为|不能是|不得是|不应是|禁止为|不是|不为|"
    r"设置为|设为|置为|更新为|标记为|变更为|改为|转为|变为|变成|"
    r"显示为|显示|返回为|返回|读到|读回|是|为|等于|==|!="
)
_ZH_ASSERT_MODAL = re.compile(
    r"(?:(?P<field>[一-鿿]{1,12}?)\s*)?"
    r"(?P<modal>" + _ZH_MODAL + r")\s*"
    r"(?P<verb>" + _ZH_VERB_MODAL + r")\s*"
    r"(?P<value>" + _VALUE + r")")
_ZH_VERB_BARE = (
    r"不得为|不能为|不可为|不应为|不能是|不得是|不应是|禁止为|不是|不为|"
    r"读到|读回|返回|显示|展示|变成|变为|转为|变更为|更新为|设置为|置为|标记为|"
    r"是|为|等于|==|!="
)
_ZH_ASSERT_BARE = re.compile(
    r"(?:(?P<field>[一-鿿]{2,12}?)\s*)?"
    r"(?P<verb>" + _ZH_VERB_BARE + r")\s*"
    r"(?P<value>" + _VALUE + r")")

_FIELD_STOPWORDS = {
    "must", "shall", "should", "the", "a", "an", "and", "or", "nor", "but",
    "if", "then", "when", "while", "after", "before", "once", "with",
    "without", "to", "of", "for", "from", "by", "in", "on", "at", "as", "it",
    "its", "this", "that", "these", "those", "there", "here", "we", "they",
    "he", "she", "you", "i", "is", "are", "was", "were", "be", "been", "has",
    "have", "had", "not", "no", "yes", "all", "any", "each", "every", "same",
    "such", "only", "also", "still", "again",
    "page", "api", "endpoint", "service", "system", "ui", "app", "screen",
    "view", "response", "browser", "client", "server", "database", "db",
    "document", "receipt", "order", "record", "row", "item", "object",
}
_ZH_FIELD_SKIP = {
    "原因", "因为", "由于", "但是", "如果", "虽然", "所以", "并且", "而且",
    "然后", "同时", "目前", "以为", "于是",
}
_QUOTE_PAIRS = {'"': '"', "'": "'", "`": "`", "“": "”", "‘": "’", "「": "」"}
_NUMBER_LITERAL = re.compile(r"^-?(?:0|[1-9]\d*)(?:\.\d+)?$")


def _value_literal(raw: str):
    """Turn the token after a comparison into a typed JSON value."""
    text = raw.strip()
    if len(text) >= 2 and _QUOTE_PAIRS.get(text[0]) == text[-1]:
        text = text[1:-1]
        text = text.replace('\\"', '"').replace("\\'", "'")
    else:
        text = text.rstrip(".,;:!?")
    if text.lower() in {"true", "false"}:
        return text.lower() == "true"
    if _NUMBER_LITERAL.match(text):
        return int(text) if "." not in text else float(text)
    return text


def _value_is_strong(raw: str) -> bool:
    """True when the token looks like a value, not a lowercase prose word."""
    text = raw.strip()
    if len(text) >= 2 and _QUOTE_PAIRS.get(text[0]) == text[-1]:
        return True
    text = text.rstrip(".,;:!?")
    if re.search(r"[一-鿿]", text):
        return True
    if re.search(r"[A-Z0-9]", text):
        return True
    return any(char in text for char in "_:-.")


def _flatten_readback(obj, prefix="") -> list[tuple[str, object, str]]:
    leaves: list[tuple[str, object, str]] = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            if isinstance(value, dict) and value:
                leaves.extend(_flatten_readback(value, path))
            else:
                leaves.append((path, value, str(key)))
    return leaves


def _postcondition_assertions(post: str) -> list[dict]:
    """Extract every comparable assertion from a postcondition sentence."""
    text = _norm(post)
    if not text:
        return []
    assertions: list[dict] = []
    seen: list[tuple[int, int]] = []
    for regex in (_ZH_ASSERT_MODAL, _ZH_ASSERT_BARE, _EN_ASSERT):
        for match in regex.finditer(text):
            span = match.span()
            if any(not (span[1] <= start or span[0] >= end) for start, end in seen):
                continue
            seen.append(span)
            field = (match.group("field") or "").strip()
            objfield = (match.groupdict().get("objfield") or "").strip()
            if objfield:
                # "returns the order with status PAID" names the observed field.
                field = objfield
            if field in _ZH_FIELD_SKIP:
                continue
            if field and field.lower() in _FIELD_STOPWORDS:
                field = ""
            raw = match.group("value")
            verb = match.group("verb").lower()
            neg = (match.groupdict().get("neg") or "").strip().lower()
            modal = (match.groupdict().get("modal") or "").strip().lower()
            literal = _value_literal(raw)
            negative = bool(neg) or modal in {"cannot", "can't"}
            negative = negative or any(token in verb for token in
                                       ("不得", "禁止", "不能", "不可", "不应")) \
                or verb.startswith(("不", "非", "未")) or verb == "!="
            op = "ne" if negative else "eq"
            values = [literal]
            weak = not _value_is_strong(raw)
            if str(literal).lower() == "one":
                rest = text[match.end():]
                if re.match(r"\s+of\b", rest, re.I):
                    tail = re.split(r"[.;。；]", rest, maxsplit=1)[0]
                    tail = re.sub(r"^\s+of\s+", "", tail, flags=re.I)
                    options = [part.strip(" \t`\"'“”‘’")
                               for part in re.split(r"\s*(?:\||,|/|\bor\b)\s*", tail)
                               if part.strip()]
                    if len(options) >= 2:
                        values = [_value_literal(option) for option in options]
                        op = "nin" if negative else "in"
                        weak = False
            assertions.append({
                "field": field,
                "field_kind": "zh" if (re.match(r"[一-鿿]", field)
                                       or (not field and re.search(r"[一-鿿]", verb))) else "en",
                "verb": verb,
                "op": op,
                "values": values,
                "weak": weak,
            })
    return assertions


def _bind_readback(field: str, field_kind: str, readback: dict,
                   weak: bool, explicit: dict | None = None,
                   value=None) -> tuple[str, object, bool, str]:
    """Find the observed value an assertion names; a skip is not an error."""
    leaves = _flatten_readback(readback)
    if not leaves:
        return "", None, False, "postcondition states a value but readback has no observable field"
    explicit = explicit or {}

    def explicit_literal(raw):
        parts = [part for part in str(raw).split(".") if part]
        cursor = readback
        for part in parts:
            if not isinstance(cursor, dict):
                return None
            hits = [key for key in cursor if str(key).lower() == part.lower()]
            if len(hits) != 1:
                return None
            cursor = cursor[hits[0]]
        return cursor if not isinstance(cursor, dict) else None

    if field:
        # An explicit expected field is the author's binding of a localized or
        # subject-field sentence; use it when the readback carries that path.
        for key in explicit:
            if str(key).lower() == field.lower():
                observed = explicit_literal(key)
                if observed is not None:
                    return ".".join(str(key).split(".")), observed, False, ""
    if not field:
        if len(leaves) == 1:
            return leaves[0][0], leaves[0][1], False, ""
        if value is not None:
            matches = [leaf for leaf in leaves if _same_value(leaf[1], value)]
            if len(matches) == 1:
                return matches[0][0], matches[0][1], False, ""
        if explicit and value is not None:
            hits = [(key, readback[key]) for key, want in explicit.items()
                    if isinstance(readback, dict) and key in readback
                    and _same_value(want, value) and _same_value(readback[key], value)]
            if len(hits) == 1:
                return str(hits[0][0]), hits[0][1], False, ""
        return "", None, False, (
            "postcondition states a value but the readback has several fields; "
            "name the field or add explicit expected values")
    parts = [part for part in field.split(".") if part]
    cursor = readback
    walked: list[str] = []
    for part in parts:
        if not isinstance(cursor, dict):
            break
        hits = [key for key in cursor if str(key).lower() == part.lower()]
        if len(hits) != 1:
            break
        cursor = cursor[hits[0]]
        walked.append(str(hits[0]))
    if len(walked) == len(parts) and not isinstance(cursor, dict):
        return ".".join(walked), cursor, False, ""
    hits = [leaf for leaf in leaves if leaf[2].lower() == field.lower()]
    if len(hits) == 1:
        return hits[0][0], hits[0][1], False, ""
    if explicit and value is not None:
        # A localized/qualified subject (页面/状态/order.status) may still bind
        # through the author's explicit expected value.
        hits = [(key, readback[key]) for key, want in explicit.items()
                if key in readback and _same_value(want, value)
                and _same_value(readback[key], value)]
        if len(hits) == 1:
            return str(hits[0][0]), hits[0][1], False, ""
    if field_kind == "zh" and len(leaves) == 1:
        # Localized postcondition (状态) over an English readback key.
        return leaves[0][0], leaves[0][1], False, ""
    if weak:
        # "The order must be paid" is prose unless the readback actually has
        # the named field; do not invent a comparison against another field.
        return "", None, True, ""
    return "", None, False, (
        f"postcondition names field {field!r} but readback has "
        f"{sorted({leaf[2] for leaf in leaves})[:6]}")


def _assertion_errors(assertions: list[dict], readback,
                      explicit: dict) -> tuple[list[str], int]:
    """Compare every assertion with the observation; explicit values must agree.

    The count is the number of assertions that were actually machine-checked
    (or failed closed). It lets descriptive prose fall back to the older
    non-empty/zero rules instead of suppressing them.
    """
    errors: list[str] = []
    enforced = 0
    if isinstance(readback, str):
        observed = readback.strip()
        for assertion in assertions:
            if assertion["weak"]:
                continue
            enforced += 1
            if assertion["op"] in {"in", "nin"}:
                member = observed in {str(value) for value in assertion["values"]}
                if assertion["op"] == "in" and not member:
                    errors.append(
                        f"business_oracle readback {readback!r} is not one of "
                        f"{assertion['values']!r}")
                elif assertion["op"] == "nin" and member:
                    errors.append(
                        f"business_oracle readback {readback!r} must not be one of "
                        f"{assertion['values']!r}")
            elif assertion["op"] == "ne":
                if observed == str(assertion["values"][0]):
                    errors.append(
                        f"business_oracle readback {readback!r} must not be "
                        f"{assertion['values'][0]!r}")
            elif observed != str(assertion["values"][0]):
                errors.append(
                    f"business_oracle readback {readback!r} != expected "
                    f"{assertion['values'][0]!r}")
        return errors, enforced
    if not isinstance(readback, dict):
        return ["postcondition states a value but the artifact has no readback object"], 1
    for assertion in assertions:
        if assertion["weak"]:
            # Unquoted lowercase prose ("the owner must be happy") is a
            # narrative clause, not a machine-comparable value.
            continue
        path, observed, skip, error = _bind_readback(
            assertion["field"], assertion["field_kind"], readback,
            assertion["weak"], explicit, assertion["values"][0])
        if error:
            errors.append(error)
            enforced += 1
            continue
        if skip:
            continue
        enforced += 1
        key = path.split(".")[-1]
        for expected_key, expected_value in explicit.items():
            if str(expected_key).lower() in {key.lower(), path.lower()} \
                    and assertion["op"] == "eq" \
                    and not _same_value(expected_value, assertion["values"][0]):
                errors.append(
                    f"expected {expected_key}={expected_value!r} contradicts "
                    f"postcondition value {assertion['values'][0]!r}")
        if assertion["op"] in {"in", "nin"}:
            member = any(_same_value(observed, value) for value in assertion["values"])
            if assertion["op"] == "in" and not member:
                errors.append(
                    f"business_oracle readback {path}={observed!r} is not one of "
                    f"{assertion['values']!r}")
            elif assertion["op"] == "nin" and member:
                errors.append(
                    f"business_oracle readback {path}={observed!r} must not be one of "
                    f"{assertion['values']!r}")
        elif assertion["op"] == "ne":
            if _same_value(observed, assertion["values"][0]):
                errors.append(
                    f"business_oracle readback {path}={observed!r} must not be "
                    f"{assertion['values'][0]!r}")
        elif not _same_value(observed, assertion["values"][0]):
            errors.append(
                f"business_oracle readback {path}={observed!r} != expected "
                f"{assertion['values'][0]!r}")
    return errors, enforced


def _expected_values(doc: dict, override=None) -> tuple[dict | None, str, list[str]]:
    """Return explicit business values, the postcondition text, and errors."""
    expected = override if override is not None else doc.get("expected")
    explicit = None
    post = ""
    if expected is not None:
        if not isinstance(expected, dict) or not expected:
            return None, "", ["expected must be a non-empty object"]
        explicit = _business_expected(expected) or None
        post = _norm(expected.get("postcondition"))
    if not post:
        post = _norm(doc.get("postcondition"))
    return explicit, post, []


def _zero_one_intent(text: str) -> tuple[str, str] | None:
    if DUPLICATE_ZERO.search(text):
        return "max_one", "duplicate"
    if NEG_ZERO.search(text):
        return "zero", "negative"
    if STRONG_ZERO.search(text):
        return "zero", "strong"
    if ONE_POST.search(text):
        return "one", "strong"
    return None


NOUN_MAP = {
    "后继": "successor", "重复": "duplicate", "支付": "payment",
    "记录": "record", "条目": "entry", "计划": "plan", "包": "package",
    "冻结": "freeze", "扣费": "charge", "收费": "charge",
    "部分": "partial", "空": "empty",
}


def _required_tokens(text: str) -> list[str]:
    tokens = [noun for noun in COUNT_NOUNS.split("|") if re.search(rf"\b{noun}s?\b", text, re.I)]
    tokens += [english for chinese, english in NOUN_MAP.items() if chinese in text]
    return sorted(set(tokens))


def _target_count_key(text: str, readback: dict, mode: str = "strong") -> str | None:
    keys = [str(key) for key in readback]
    if mode == "duplicate":
        hits = [key for key in keys if re.search(r"duplicate|repeat|重复", key, re.I)]
        return hits[0] if len(hits) == 1 else None
    if mode == "negative":
        hits = [key for key in keys
                if re.search(r"partial|negative|empty|duplicate|freeze|负|空|部分|重复|"
                             r"overcharge|overdraw|超扣|超额", key, re.I)]
        return hits[0] if len(hits) == 1 else None
    required = _required_tokens(text)
    if required:
        matches = [key for key in keys
                   if any(token in key.lower() for token in required)]
        return matches[0] if len(matches) == 1 else None
    counts = [key for key in keys
              if re.search(r"(count|total|num|数量|次数)", key, re.I)]
    if len(counts) == 1:
        return counts[0]
    return None


def _business_readback_errors(doc: dict, expected_override=None) -> list[str]:
    """Compare the observed readback with the obligation's expected value.

    A specified zero is a result, not a missing result. The check must accept
    ``{"successor_count": 0}`` when the obligation forbids successors, accept
    ``1`` when it requires exactly one, and reject either value when it is the
    opposite of the stated expectation. Prose inference is limited to a named
    count field; otherwise the evidence must say `expected` explicitly.
    """
    errors: list[str] = []
    readback = doc.get("readback")
    explicit, post, expected_errors = _expected_values(doc, expected_override)
    errors.extend(expected_errors)
    if explicit is not None:
        if not isinstance(readback, dict):
            return errors + ["business_oracle readback must be an object for explicit expected values"]
        for key, want in explicit.items():
            if key not in readback:
                errors.append(f"business_oracle readback is missing expected field {key!r}")
            elif not _same_value(readback[key], want):
                errors.append(
                    f"business_oracle readback {key}={readback[key]!r} != expected {want!r}")
    assertions = _postcondition_assertions(post)
    if assertions:
        assertion_errors, enforced = _assertion_errors(
            assertions, readback, explicit or {})
        errors.extend(assertion_errors)
        if enforced:
            return errors
    if explicit is not None:
        return errors
    text = (post + " " + _norm(doc.get("expected"))).strip()
    intent = _zero_one_intent(text)
    if isinstance(readback, dict):
        values = list(readback.values())
        if not values:
            return errors + ["business_oracle readback is empty"]
        if intent is not None:
            kind, mode = intent
            if kind == "max_one":
                key = _target_count_key(text, readback, "duplicate")
                limit = 0
                if key is None:
                    pay_keys = [str(key) for key in readback
                                if re.search(r"payment|charge|收费|扣款", str(key), re.I)]
                    if len(pay_keys) == 1:
                        key = pay_keys[0]
                        limit = 1
                if key is not None:
                    if key not in readback:
                        return errors + [f"business_oracle readback is missing observed count {key!r}"]
                    observed = readback[key]
                    if isinstance(observed, bool) or not isinstance(observed, (int, float)):
                        return errors + [
                            f"business_oracle readback {key}={observed!r} is not a numeric count"]
                    if float(observed) > float(limit):
                        errors.append(
                            f"business_oracle readback {key}={observed!r} exceeds {limit}")
                    return errors
            key = _target_count_key(text, readback, mode)
            if key is None:
                if mode in {"duplicate", "negative"}:
                    # A prohibition may not name a count at all; fall through
                    # to the positive-reading rule rather than inventing one.
                    pass
                else:
                    return errors + [
                        "business_oracle readback has no named count for the stated zero/one outcome"]
            else:
                if key not in readback:
                    return errors + [f"business_oracle readback is missing observed count {key!r}"]
                observed = readback[key]
                want = 0 if kind == "zero" else 1
                if isinstance(observed, bool) or not isinstance(observed, (int, float)):
                    return errors + [
                        f"business_oracle readback {key}={observed!r} is not a numeric count"]
                if float(observed) != float(want):
                    errors.append(
                        f"business_oracle readback {key}={observed!r} != expected {want}")
                return errors
        if all(v is False or v is None or v == "" or v == 0 for v in values):
            errors.append("business_oracle readback has no visible/positive result")
        return errors
    if isinstance(readback, str):
        value = readback.strip().lower()
        if value in {"false", "failed", "denied", "missing", "none", "empty"}:
            errors.append("business_oracle readback is negative")
        elif intent is not None and intent[0] == "zero" and value not in {"0", "zero", "none", "no"}:
            errors.append(f"business_oracle readback {readback!r} is not the stated zero outcome")
        elif intent is not None and intent[0] == "one" and value not in {"1", "one"}:
            errors.append(f"business_oracle readback {readback!r} is not the stated single result")
    return errors


def _timestamp(value) -> float | None:
    text = _norm(value)
    if not text:
        return None
    try:
        from datetime import datetime
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _trace_body(doc: dict) -> dict:
    """Flatten the common ``trace`` envelope; the inner trace wins conflicts."""
    trace = doc.get("trace")
    if isinstance(trace, dict):
        merged = {key: value for key, value in doc.items() if key != "trace"}
        merged.update(trace)
        return merged
    return doc


def _concurrency_errors(doc: dict) -> list[str]:
    """A concurrency claim must carry at least two observed attempts.

    Two sequential requests prove replay/idempotency, not concurrency. This
    check does not require the run to *win* a race; it requires the report to
    expose the attempts (start/end, actor or worker) so a reader can see that
    more than one request was in flight or contended.
    """
    body = _trace_body(doc)
    rows = body.get("observations") or body.get("attempts") or body.get("events")
    if not isinstance(rows, list) or len(rows) < 2:
        return ["concurrency_trace has no at least two observed attempts"]
    spans = []
    for row in rows:
        if not isinstance(row, dict):
            return ["concurrency_trace attempt is not an object"]
        start = _timestamp(row.get("started_at") or row.get("start") or row.get("at"))
        end = _timestamp(row.get("finished_at") or row.get("end") or row.get("completed_at"))
        if start is not None and end is not None and end >= start:
            spans.append((start, end))
        else:
            at = _timestamp(row.get("observed_at") or row.get("timestamp"))
            if at is not None:
                spans.append((at, at))
    conflict_row = any(
        row.get("conflict") or row.get("contended") or row.get("blocked")
        for row in rows if isinstance(row, dict))
    if not spans:
        return ["concurrency_trace has no observed attempts with timestamps"]
    if len(spans) < len(rows):
        return ["concurrency_trace every observed attempt needs a timestamp"]
    else:
        # A concurrency claim needs at least one pair of attempts whose
        # intervals overlap. A later retry after a genuinely concurrent pair
        # must not erase that pair's overlap by intersecting every interval.
        overlapping = any(
            a_start < b_end and b_start < a_end
            for index, (a_start, a_end) in enumerate(spans)
            for b_start, b_end in spans[index + 1:])
        if not overlapping and not conflict_row:
            return ["concurrency_trace attempts do not overlap and report no contention"]
    results = [str(row.get("result") or row.get("status") or "").upper()
               for row in rows if isinstance(row, dict)]
    if results and not any(value == "PASS" for value in results):
        return ["concurrency_trace has no passing observed attempt"]
    return []


def _recovery_errors(doc: dict) -> list[str]:
    """A recovery claim must show the failure and the recovery event."""
    body = _trace_body(doc)
    attempts = body.get("attempts") or body.get("observations") or body.get("events")
    has_failure = False
    has_recovery = False
    failure_index = -1
    if isinstance(body.get("failure"), dict):
        result = str(body["failure"].get("result") or body["failure"].get("status") or "").upper()
        has_failure = result in {"FAIL", "FAILED", "ERROR", "CRASH"}
    if isinstance(body.get("recovery"), dict):
        result = str(body["recovery"].get("result") or body["recovery"].get("status") or "").upper()
        has_recovery = result in {"PASS", "PASSED", "RECOVERED", "OK"} \
            or body["recovery"].get("recovered") is True
    if isinstance(attempts, list):
        for index, row in enumerate(attempts):
            if not isinstance(row, dict):
                continue
            result = str(row.get("result") or row.get("status") or "").upper()
            if result in {"FAIL", "FAILED", "ERROR", "CRASH"}:
                has_failure = True
                failure_index = index
            if (result in {"PASS", "PASSED", "RECOVERED", "OK"}
                    or row.get("recovered") is True) and index > failure_index >= 0:
                has_recovery = True
    if not has_failure:
        return ["recovery_trace has no observed failure/injection"]
    if not has_recovery:
        return ["recovery_trace has no observed recovery/restart after the failure"]
    if body.get("rollback") or body.get("rolled_back"):
        if body.get("rollback_observed") is not True and not body.get("rollback_events"):
            return ["recovery_trace claims rollback without a rollback observation"]
    return []


def _report_semantics(kind: str, doc: dict, strict: bool = False) -> list[str]:
    """Reject a report whose own payload says it failed."""
    if kind in {"concurrency_trace", "recovery_trace", "event_trace"}:
        body = _trace_body(doc)
        for key in STATUS_KEYS:
            value = _norm(body.get(key)).lower()
            if value and value not in PASS_VALUES:
                return [f"{kind} {key}={value!r} is not PASS"]
    if kind == "concurrency_trace":
        return _concurrency_errors(doc)
    if kind == "recovery_trace":
        return _recovery_errors(doc)
    if kind == "event_trace":
        events = doc.get("events")
        if not isinstance(events, list) or not events:
            return ["event_trace has no events"]
        return []
    if kind == "security_report":
        findings = doc.get("findings")
        if not isinstance(findings, list):
            return ["security_report findings is not a list"]
        unresolved = []
        for finding in findings:
            if not isinstance(finding, dict):
                continue
            severity = _norm(finding.get("severity")).upper()
            status = _norm(finding.get("status") or finding.get("resolution")).upper()
            if severity in {"CRITICAL", "HIGH", "BLOCKER", "P0", "P1"} \
                    and status not in {"CLOSED", "MITIGATED", "ACCEPTED",
                                       "FALSE_POSITIVE", "RESOLVED"} \
                    and finding.get("resolved") is not True:
                unresolved.append(severity)
        if unresolved:
            return [f"security_report has unresolved high findings: {unresolved[:4]}"]
    if kind == "axe_report":
        if strict:
            if "axe" not in str(doc.get("tool") or "").lower():
                return ["axe_report has no axe tool provenance (tool)"]
            if not (doc.get("url") or doc.get("page")):
                return ["axe_report has no scanned url/page"]
            if not doc.get("viewport"):
                return ["axe_report has no viewport"]
            if not doc.get("ruleset"):
                return ["axe_report has no ruleset"]
        violations = doc.get("violations")
        if not isinstance(violations, list):
            return ["axe_report violations is not a list"]
        unresolved = []
        for violation in violations:
            if not isinstance(violation, dict):
                unresolved.append("UNKNOWN")
                continue
            impact = _norm(violation.get("impact") or violation.get("severity")).upper()
            status = _norm(violation.get("status") or violation.get("resolution")).upper()
            if impact in {"CRITICAL", "SERIOUS", "HIGH", "BLOCKER"} \
                    and status not in {"CLOSED", "MITIGATED", "ACCEPTED",
                                       "FALSE_POSITIVE", "RESOLVED"} \
                    and violation.get("resolved") is not True:
                unresolved.append(impact)
        if unresolved:
            return [f"axe_report has unresolved violations: {unresolved[:4]}"]
    return []


def _db_snapshot(doc, expected=None, context: dict | None = None) -> list[str]:
    if not isinstance(doc, dict):
        return ["db_snapshot must be a JSON object"]
    rows = doc.get("rows")
    assertions = doc.get("assertions")
    if not isinstance(rows, list) and not isinstance(assertions, list):
        return ["db_snapshot needs rows[] or assertions[]"]
    if not rows and not assertions:
        return ["db_snapshot has no rows/assertions"]
    explicit = None
    if isinstance(expected, dict):
        explicit = _business_expected(expected) or None
    if explicit:
        candidates = [row for row in (rows or []) if isinstance(row, dict)]
        if not candidates:
            return [f"db_snapshot has no row objects to compare expected {explicit!r}"]
        if not any(all(key in row and _same_value(row[key], want)
                       for key, want in explicit.items()) for row in candidates):
            return [f"db_snapshot rows do not match expected {explicit!r}"]
    declared = [str(x) for x in ((context or {}).get("db_assertions") or []) if str(x)]
    if declared:
        reported = assertions if isinstance(assertions, list) else []
        if not reported:
            return [f"db_snapshot has no assertions[] for declared db_assertions {declared[:4]}"]
        parsed: list[tuple[str, bool]] = []
        for item in reported:
            if isinstance(item, str):
                # A bare string cannot report a status; counting it as PASS
                # lets the producer assert anything, including its negation.
                return ["db_snapshot assertions[] entries must be objects with "
                        "assertion/status (bare strings are not proof)"]
            if isinstance(item, dict):
                text = (item.get("assertion") or item.get("name")
                        or item.get("description") or item.get("text") or "")
                status = item.get("status", item.get("result", item.get("passed")))
                if isinstance(status, bool):
                    ok = status
                elif status is None:
                    ok = False
                else:
                    ok = str(status).strip().lower() in PASS_VALUES
                parsed.append((" ".join(str(text).split()).lower(), ok))
        failed = [text or "<unnamed>" for text, ok in parsed if not ok]
        if failed:
            return [f"db_snapshot reports failing assertion(s): {failed[:4]}"]
        for want in declared:
            needle = " ".join(want.split()).lower()
            hits = [ok for text, ok in parsed
                    if text and (text == needle or needle in text or text in needle)]
            if not hits:
                return [f"db_snapshot is missing declared assertion {want!r}"]
            if not all(hits):
                return [f"db_snapshot declared assertion {want!r} is not PASS"]
    for key in ("status", "result"):
        value = _norm(doc.get(key)).lower()
        if value and value not in PASS_VALUES:
            return [f"db_snapshot {key}={value!r} is not PASS"]
    return []


def _readback(doc, expected=None) -> list[str]:
    if not isinstance(doc, (dict, list)) or not doc:
        return ["readback must be a non-empty JSON object/list"]
    post = _norm(doc.get("postcondition")) if isinstance(doc, dict) else ""
    source = expected
    if source is None and isinstance(doc, dict):
        source = doc.get("expected")
    explicit = None
    if source is not None:
        if not isinstance(source, dict) or not source:
            return ["expected must be a non-empty object"]
        explicit = _business_expected(source) or None
        post = _norm(source.get("postcondition")) or post
    if explicit is not None and not isinstance(doc, dict):
        return ["readback must be an object for explicit expected values"]
    if isinstance(doc, dict):
        if explicit:
            errors = []
            for key, want in explicit.items():
                if key not in doc:
                    errors.append(f"readback is missing expected field {key!r}")
                elif not _same_value(doc[key], want):
                    errors.append(f"readback {key}={doc[key]!r} != expected {want!r}")
            if errors:
                return errors
        assertions = _postcondition_assertions(post)
        if assertions:
            assertion_errors, enforced = _assertion_errors(
                assertions, doc, explicit or {})
            if enforced:
                return assertion_errors
    elif _postcondition_assertions(post) \
            and any(not item["weak"] for item in _postcondition_assertions(post)):
        return ["readback must be an object for a comparable postcondition"]
    # A numeric zero is a valid observation. Without an explicit expectation,
    # an all-empty structure, or only boolean false/null flags, is not.
    values = list(doc.values()) if isinstance(doc, dict) else list(doc)
    if not any(v not in (None, "", [], {}) for v in values):
        return ["readback is empty"]
    if all(v is False or v is None or v == "" or v == [] or v == {} for v in values):
        return ["readback has only negative/empty flags"]
    return []


def _request_response(doc) -> list[str]:
    if not isinstance(doc, dict):
        return ["request_response must be a JSON object"]
    status = doc.get("status", doc.get("http_status", doc.get("status_code")))
    try:
        code = int(status)
    except Exception:
        return ["request_response has no integer status/http_status"]
    if not 200 <= code < 300:
        return [f"request_response status={code} is not 2xx"]
    if not any(k in doc for k in ("body", "response", "json", "data")):
        return ["request_response has no body/response"]
    return []


def _png_size(data: bytes) -> tuple[int, int]:
    if len(data) < 24 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return 0, 0
    width = int.from_bytes(data[16:20], "big")
    height = int.from_bytes(data[20:24], "big")
    return width, height


AXE_NATIVE_LISTS = ("violations", "passes", "incomplete", "inapplicable")


def _url_matches(actual: str, expected: str, root: Path | None = None) -> bool:
    """Match a scanned URL to the plan's page target, exactly.

    A local page is resolved against the package root and compared as a real
    path; a suffix under another directory, a path outside the package, and a
    remote URL that merely repeats the path are different pages. A route is
    compared as a whole segment: /admin/checkout is not /checkout.
    """
    actual = str(actual or "").strip()
    expected = str(expected or "").strip()
    if not actual or not expected:
        return False
    if actual == expected:
        return True
    from urllib.parse import unquote, urlparse
    if expected.startswith(("http://", "https://", "file://")):
        return actual.rstrip("/") == expected.rstrip("/")
    wanted = expected.replace("\\", "/")
    while wanted.startswith("./"):
        wanted = wanted[2:]
    path = unquote(urlparse(actual).path or actual).replace("\\", "/")
    if wanted.startswith("/"):
        # A route is matched whole; /admin/checkout is not /checkout.
        return path.rstrip("/") == wanted.rstrip("/")
    parsed = urlparse(actual)
    if parsed.scheme in {"http", "https"}:
        # A relative plan target is a package file; a remote page is not it.
        return False
    if root is None:
        return False
    actual_path = Path(path or actual).resolve()
    expected_path = (Path(root) / wanted).resolve()
    try:
        expected_path.relative_to(Path(root).resolve())
    except ValueError:
        return False
    return actual_path == expected_path


_SCRIPT_SUFFIXES = {".py", ".js", ".mjs", ".cjs", ".ts", ".mts", ".tsx"}
_INTERPRETERS = {"python", "python3", "node", "nodejs", "deno", "bun", "tsx", "ts-node"}
_RUNNERS = {"playwright", "jest", "vitest", "mocha", "pytest", "pytest3"}


def _invoked_scripts(command: str) -> list[str]:
    """Scripts the command executes, not files merely passed as arguments.

    ``python3 tests/run_case.py scripts/a11y_scan.py`` runs the wrapper and
    hands the adapter path to it as data; that is not an adapter run.
    """
    import shlex
    try:
        argv = shlex.split(command)
    except ValueError:
        argv = command.split()
    scripts: list[str] = []
    for index, token in enumerate(argv):
        stem = Path(token).name.rsplit(".", 1)[0].lower()
        if stem in _INTERPRETERS or re.fullmatch(r"python\d+(?:\.\d+)?", stem):
            cursor = index + 1
            if cursor < len(argv) and argv[cursor] == "-m":
                continue
            while cursor < len(argv) and argv[cursor].startswith("-"):
                cursor += 1
            if cursor < len(argv):
                scripts.append(argv[cursor])
        elif stem in _RUNNERS:
            for later in argv[index + 1:]:
                if not later.startswith("-") \
                        and Path(later).suffix.lower() in _SCRIPT_SUFFIXES:
                    scripts.append(later)
                    break
    if argv and Path(argv[0]).suffix.lower() in _SCRIPT_SUFFIXES:
        scripts.append(argv[0])
    return list(dict.fromkeys(scripts))


def _same_script(left: str, right: str, root: Path | None = None) -> bool:
    """Compare executed and declared adapter paths as files, not suffixes."""
    left = _norm(left).replace("\\", "/")
    right = _norm(right).replace("\\", "/")
    while left.startswith("./"):
        left = left[2:]
    while right.startswith("./"):
        right = right[2:]
    if not left or not right:
        return False
    if root is None:
        return left == right
    base = Path(root).resolve()
    lp = (base / left).resolve()
    rp = (base / right).resolve()
    for candidate in (lp, rp):
        try:
            candidate.relative_to(base)
        except ValueError:
            return False
    return lp == rp


def _wrapper_runs_adapter(root: Path, wrapper_rel: str, adapter: str) -> bool:
    """True when a live branch of an executed wrapper spawns the adapter.

    Static inspection cannot prove every runtime branch, but it can reject a
    call placed under ``if False:`` (the documented dead-spawn bypass) and a
    branch that never mentions the adapter as a program argument.
    """
    import ast
    path = (Path(root) / wrapper_rel).resolve()
    try:
        path.relative_to(Path(root).resolve())
    except ValueError:
        return False
    if not path.is_file():
        return False
    body = path.read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(body)
    except SyntaxError:
        return False
    adapter_name = Path(adapter).name
    found = {"live": False}

    def _dead(test) -> bool:
        if isinstance(test, ast.Constant):
            return not bool(test.value)
        if isinstance(test, ast.Num):  # pragma: no cover - Python < 3.8 shape
            return not bool(test.n)
        return False

    def _element_text(node) -> str:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name):
            return node.id
        try:
            return ast.unparse(node)
        except Exception:
            return ""

    def _executes_adapter(call: ast.Call, names: set[str]) -> bool:
        """True only when the adapter (or its argv slot) is the program run."""
        argv = call.args[0] if call.args else None
        if isinstance(argv, (ast.List, ast.Tuple)) and argv.elts:
            parts = [_element_text(x) for x in argv.elts]
            first = Path(parts[0]).name.lower() if parts else ""
            second = parts[1] if len(parts) > 1 else ""
            if first in {"python", "python3", "node", "nodejs", "deno", "bun",
                         "sys.executable"} \
                    or re.fullmatch(r"python\d+(?:\.\d+)?", first):
                return bool(second and (adapter_name in second
                                        or Path(second).name in names
                                        or second in names or "adapter" in second
                                        or "argv" in second))
            return bool(parts and (adapter_name in parts[0]
                                   or Path(parts[0]).name in names
                                   or parts[0] in names))
        if isinstance(argv, ast.Constant) and isinstance(argv.value, str):
            import shlex
            try:
                tokens = shlex.split(argv.value)
            except ValueError:
                tokens = argv.value.split()
            if not tokens:
                return False
            first = Path(tokens[0]).name.lower()
            if first in {"python", "python3", "node", "nodejs", "deno", "bun",
                         "sys.executable"} \
                    or re.fullmatch(r"python\d+(?:\.\d+)?", first):
                return len(tokens) > 1 and adapter_name in tokens[1]
            return adapter_name in Path(tokens[0]).name
        if isinstance(argv, ast.Name) and (argv.id in names or argv.id == "adapter"):
            return True
        try:
            text = ast.unparse(argv)
        except Exception:
            return False
        return adapter_name in text or "adapter" in text or "argv" in text

    def walk(node, live: bool, names: set[str]) -> None:
        if isinstance(node, (ast.If, ast.While)):
            walk(node.test, live, names)
            body_live = live and not _dead(node.test)
            for child in node.body:
                walk(child, body_live, names)
            for child in node.orelse:
                walk(child, live, names)
            return
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            inner = set(names)
            for arg in node.args.args + node.args.kwonlyargs:
                inner.add(arg.arg)
            for child in node.body if isinstance(node.body, list) else [node.body]:
                walk(child, live, inner)
            return
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if not isinstance(target, ast.Name):
                    continue
                keep = False
                if isinstance(node.value, ast.Call):
                    keep = _executes_adapter(node.value, names | {"adapter"})
                elif isinstance(node.value, (ast.List, ast.Tuple)):
                    parts = [_element_text(x) for x in node.value.elts]
                    keep = any(adapter_name in part or part in names
                               or "adapter" in part or "argv" in part
                               for part in parts)
                elif isinstance(node.value, ast.Name):
                    keep = node.value.id in names or node.value.id == "adapter"
                if keep:
                    names.add(target.id)
            walk(node.value, live, names)
            return
        if isinstance(node, ast.Call):
            func = node.func
            label_parts = []
            while isinstance(func, ast.Attribute):
                label_parts.append(func.attr)
                func = func.value
            if isinstance(func, ast.Name):
                label_parts.append(func.id)
            label = ".".join(reversed(label_parts))
            if live and (label.startswith(("subprocess.", "os.exec", "os.spawn",
                                           "exec", "spawn"))
                         or label.split(".")[-1] in {"run", "call", "check_call",
                                                     "check_output", "Popen", "spawn",
                                                     "execFile"}):
                if _executes_adapter(node, names | {"adapter"}):
                    found["live"] = True
        for child in ast.iter_child_nodes(node):
            walk(child, live, names)

    walk(tree, True, set())
    return found["live"]


_VIEWPORT_PX = re.compile(r"^(\d{2,5})\s*[xX]\s*(\d{2,5})$")


def _viewport_px(value) -> str:
    if isinstance(value, dict):
        width, height = value.get("width"), value.get("height")
        if str(width or "").isdigit() and str(height or "").isdigit():
            return f"{int(width)}x{int(height)}"
        value = value.get("viewport") or value.get("px") or ""
    match = _VIEWPORT_PX.match(str(value or "").strip())
    return f"{match.group(1)}x{match.group(2)}" if match else ""


def _package_file_digest(root: Path, rel: str) -> str:
    path = (Path(root) / rel).resolve()
    try:
        path.relative_to(Path(root).resolve())
    except ValueError:
        return ""
    if not path.is_file():
        return ""
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


_GENERIC_STATE_SELECTORS = {
    "body", "html", ":root", "*", "#root", "#app", "document.body",
    "document.documentelement", "main",
}
_GENERIC_STATE_PROBES = {
    "true", "false", "1", "0", "null", "undefined", "document.body",
    "document.documentelement", "body", "html", "window", "document",
    "() => true", "()=>true", "() => 1", "()=>1", "function(){return true}",
}


def _generic_state_selector(value: str) -> bool:
    return _norm(value).lower().replace(" ", "") in {
        item.replace(" ", "") for item in _GENERIC_STATE_SELECTORS}


def _generic_state_probe(value: str) -> bool:
    text = _norm(value).strip().lower().rstrip(";")
    if not text:
        return True
    compact = re.sub(r"\s+", "", text)
    if compact in {item.replace(" ", "") for item in _GENERIC_STATE_PROBES}:
        return True
    if re.fullmatch(r"[\d+\-*/().]+", compact):
        # A constant expression (1+1, 2*3) observes nothing.
        return True
    if re.fullmatch(r"(?:\(\s*\)\s*=>|function\s*\(\s*\)\s*\{?\s*return\s+)"
                    r"(?:true|false|1|0|null|undefined)\s*;?\s*\}?", compact):
        return True
    if not re.search(r"document\.|window\.|querySelector|getElement|getByRole|"
                     r"locator\(|\\$\(|=>", text):
        return True
    return False


def _axe_rule_impacts(root: Path | None) -> dict[str, str]:
    """Read rule id -> impact from the vendored engine itself.

    Native axe results carry the engine's impact. Comparing the report's impact
    with the engine's own table stops an artifact from re-labelling a critical
    violation as minor.
    """
    if root is None:
        return {}
    engine = Path(root) / "vendor/axe-core/axe.min.js"
    if not engine.is_file():
        return {}
    try:
        text = engine.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    impacts: dict[str, str] = {}
    for match in re.finditer(
            r'"([a-z0-9][a-z0-9-]{2,})":\{impact:"(minor|moderate|serious|critical)"',
            text):
        impacts.setdefault(match.group(1), match.group(2))
    return impacts


def _axe_errors(doc, context: dict | None = None,
                root: Path | None = None) -> list[str]:
    """Judge a native axe result, never a self-written PASS summary.

    A2 acceptance requires the execution gate to read the engine's own
    ``violations/passes/incomplete/inapplicable`` result and to bind it to this
    run, candidate, case, page and rule scope. A summary without ``testEngine``
    is readable JSON but insufficient evidence, so it fails at every TDD mode.
    """
    ctx = context or {}
    errors: list[str] = []
    if not isinstance(doc, dict):
        return ["axe_report must be a native axe result object, not a list or scalar"]
    actor = str(ctx.get("actor") or "").strip()
    if actor and str(doc.get("actor") or "").strip() != actor:
        errors.append(f"A11Y_ACTOR_MISMATCH: report={doc.get('actor')!r} page={actor!r}")
    browsers = [str(x).lower() for x in (ctx.get("browsers") or []) if str(x)]
    if browsers:
        report_browser = str(doc.get("browser") or "").lower()
        if not report_browser or report_browser not in browsers:
            errors.append(f"E2E_MATRIX_UNCOVERED: browser={report_browser or 'MISSING'} "
                          f"not in {sorted(browsers)}")
    surface = str(ctx.get("surface") or ctx.get("platform") or "").strip().lower()
    if surface in {"miniapp", "mini-program", "wechat_mini_program", "ios", "android", "native"}:
        errors.append(f"A11Y_NATIVE_AXE_FORBIDDEN: surface={surface!r} requires native accessibility evidence")
    allowed_viewports = set()
    viewport_px = ctx.get("viewport_px")
    if isinstance(viewport_px, dict):
        allowed_viewports = {str(value) for value in viewport_px.values() if str(value)}
    elif isinstance(viewport_px, list):
        allowed_viewports = {str(value) for value in viewport_px if str(value)}
    if allowed_viewports and str(doc.get("viewport") or "") not in allowed_viewports:
        errors.append(f"E2E_MATRIX_UNCOVERED: viewport={doc.get('viewport')!r} "
                      f"not in {sorted(allowed_viewports)}")
    reviews = doc.get("manual_reviews") or doc.get("manualReviews") or []
    reviews = [row for row in reviews if isinstance(row, dict)] if isinstance(reviews, list) else []
    for item in (doc.get("incomplete") or []) if isinstance(doc.get("incomplete"), list) else []:
        if not isinstance(item, dict):
            continue
        rule = str(item.get("id") or item.get("rule") or "")
        nodes = [node for node in (item.get("nodes") or []) if isinstance(node, dict)]
        if not nodes:
            continue
        targets = [node.get("target") for node in nodes]
        for target in targets:
            target_text = target[0] if isinstance(target, list) and target else str(target or "")
            reviewed = any(
                str(row.get("rule") or "") == rule
                and str(row.get("target") or "") == str(target_text or "")
                and str(row.get("decision") or "").upper() in {"PASS", "ACCEPTED", "REVIEWED", "MANUAL_PASS"}
                and str(row.get("reviewer") or "").strip()
                and str(row.get("finding") or "").strip()
                for row in reviews)
            if not reviewed:
                errors.append(f"A11Y_INCOMPLETE_UNREVIEWED: {rule}:{target_text or '-'}")
    for key in ("applicable", "required"):
        if key not in doc:
            continue
        value = doc.get(key)
        false_like = (value is False or value is None or value == 0 or value == ""
                      or value == [] or value == {}
                      or (isinstance(value, str) and value.strip().lower() in
                          {"false", "no", "0", "n", "off", "none", "not_applicable"}))
        if false_like:
            errors.append("axe_report marks the required scan as not applicable")
            break
    for key in ("status", "result"):
        if key in doc:
            values = doc[key] if isinstance(doc[key], list) else [doc[key]]
            if any(_norm(value).lower() not in PASS_VALUES for value in values):
                errors.append(f"axe_report {key}={doc.get(key)!r} conflicts with a passing scan")
    engine = doc.get("testEngine")
    if not isinstance(engine, dict) or not _norm(engine.get("name")) or not _norm(engine.get("version")):
        errors.append(
            "axe_report is not a native engine result (no testEngine name/version); "
            "a self-written summary is not scan evidence")
    else:
        name = _norm(engine.get("name"))
        version = _norm(engine.get("version"))
        approved = _norm(ctx.get("engine")) or "axe-core"
        equivalent = _norm(ctx.get("equivalent_scope"))
        declared_sha = _norm(ctx.get("engine_sha256"))
        if name != approved:
            if not equivalent:
                errors.append(
                    f"axe_report engine {name!r} != approved {approved!r} and no "
                    "equivalent scope is declared")
            elif not declared_sha:
                errors.append(
                    f"axe_report engine {name!r} != approved {approved!r}; an equivalent "
                    "engine needs a declared axe_engine_sha256, not free-text scope")
        if ctx.get("engine_version") and version != _norm(ctx.get("engine_version")):
            errors.append(
                f"axe_report engine version {version!r} != approved {ctx.get('engine_version')!r}")
        provenance = doc.get("engine") if isinstance(doc.get("engine"), dict) else {}
        proven_version = _norm(provenance.get("version"))
        if proven_version and proven_version != version:
            errors.append(
                f"axe_report engine provenance version {proven_version!r} != "
                f"testEngine version {version!r}")
        if not ctx.get("engine_version") and name.lower() == "axe-core" and root is not None:
            pinned = Path(root) / "vendor/axe-core/VERSION"
            if pinned.is_file():
                match = re.search(
                    r"\b(\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.\-]+)?)\b",
                    pinned.read_text(encoding="utf-8"))
                pinned_version = match.group(1) if match else ""
                if pinned_version and version != pinned_version:
                    errors.append(
                        f"axe_report engine version {version!r} != packaged "
                        f"axe-core {pinned_version!r}")
        expected_sha = _norm(ctx.get("engine_sha256"))
        if expected_sha and _norm(provenance.get("sha256")) != expected_sha:
            errors.append(
                f"axe_report engine sha256 {provenance.get('sha256')!r} != approved {expected_sha!r}")
    for key in AXE_NATIVE_LISTS:
        if not isinstance(doc.get(key), list):
            errors.append(f"axe_report has no native {key} list")
    url = _norm(doc.get("url"))
    if not url:
        errors.append("axe_report has no scanned url")
    elif ctx.get("url") and not _url_matches(url, str(ctx["url"]), root):
        errors.append(f"axe_report url {url!r} != planned page {ctx['url']!r}")
    if ctx.get("state"):
        state = _norm(ctx.get("state")).lower()
        if _norm(doc.get("state")).lower() != state:
            errors.append(
                f"axe_report state {doc.get('state')!r} != planned state {ctx.get('state')!r}")
        elif state != "default":
            evidence = _norm(doc.get("stateEvidence"))
            selector = _norm(ctx.get("state_selector"))
            probe = _norm(ctx.get("state_probe"))
            if doc.get("stateObserved") is not True:
                errors.append(
                    f"axe_report state {doc.get('state')!r} was labeled but not observed; "
                    "the adapter must wait for or probe the state")
            elif selector and _generic_state_selector(selector):
                errors.append(
                    f"declared state selector {selector!r} is always present; it does "
                    "not observe the planned state")
            elif probe and _generic_state_probe(probe):
                errors.append(
                    f"declared state probe {probe!r} is constant or non-observing; "
                    "bind a probe that reads the planned state")
            elif not selector and not probe:
                errors.append(
                    f"axe_report state {doc.get('state')!r} has no declared selector/probe; "
                    "a non-default state must be observed, not only labeled")
            elif selector and evidence.lower() != f"selector:{selector}".lower():
                errors.append(
                    f"axe_report state evidence {evidence!r} != declared selector "
                    f"{selector!r}")
            elif probe and evidence.lower() != f"probe:{probe}".lower():
                errors.append(
                    f"axe_report state evidence {evidence!r} != declared probe {probe!r}")
    command = str(ctx.get("command") or "")
    declared_adapter = _norm(ctx.get("adapter"))
    invoked = _invoked_scripts(command)
    if declared_adapter:
        adapter_hit = next((script for script in invoked
                            if _same_script(script, declared_adapter, root)), "")
        if not adapter_hit and root is not None:
            for wrapper in invoked:
                if _wrapper_runs_adapter(root, wrapper, declared_adapter):
                    adapter_hit = declared_adapter
                    break
        if not adapter_hit:
            errors.append(
                f"axe_report command does not execute the declared adapter "
                f"{declared_adapter!r} (executed: {invoked[:4]})")
    else:
        adapter_hit = next((script for script in invoked
                            if Path(script).name in {"a11y_scan.py", "a11y_scan.mjs"}),
                           "")
        if not adapter_hit and root is not None:
            for wrapper in invoked:
                for name in ("a11y_scan.py", "a11y_scan.mjs"):
                    token = next((part for part in command.split()
                                  if Path(part).name == name), "")
                    if token and _wrapper_runs_adapter(root, wrapper, token):
                        adapter_hit = token
                        break
                if adapter_hit:
                    break
        if not adapter_hit:
            errors.append(
                "axe_report command does not execute the package accessibility adapter; "
                "a command that only writes a native-shaped JSON is not an engine run")
    if adapter_hit and root is not None:
        provenance = doc.get("adapter") if isinstance(doc.get("adapter"), dict) else {}
        adapter_path = _norm(provenance.get("path"))
        if not adapter_path or not _same_script(adapter_path, adapter_hit, root):
            errors.append(
                f"axe_report adapter provenance {adapter_path!r} does not match the "
                f"executed adapter {adapter_hit!r}")
        else:
            actual = _package_file_digest(root, adapter_path)
            if not actual or _norm(provenance.get("sha256")) != actual:
                errors.append(
                    f"axe_report adapter {adapter_path!r} bytes do not match the package adapter")

    if root is not None:
        engine_prov = doc.get("engine") if isinstance(doc.get("engine"), dict) else {}
        engine_path = _norm(engine_prov.get("path"))
        engine_sha = _norm(engine_prov.get("sha256"))
        if not engine_path or not engine_sha:
            errors.append("axe_report has no engine path/sha256 provenance")
        else:
            actual = _package_file_digest(root, engine_path)
            if not actual or engine_sha != actual:
                errors.append(
                    f"axe_report engine {engine_path!r} bytes do not match the package engine")
            resolved = (Path(root) / engine_path).resolve()
            canonical = (Path(root) / "vendor/axe-core/axe.min.js").resolve()
            declared_engine_sha = _norm(ctx.get("engine_sha256"))
            if resolved != canonical and not declared_engine_sha:
                errors.append(
                    f"axe_report engine {engine_path!r} is not the packaged "
                    "vendor/axe-core/axe.min.js; an alternate engine needs an "
                    "explicit axe_engine_sha256")
            if resolved == canonical:
                sums = Path(root) / "vendor/axe-core/SHA256SUMS"
                if sums.is_file():
                    approved = {}
                    for line in sums.read_text(encoding="utf-8").splitlines():
                        parts = line.split(None, 1)
                        if len(parts) == 2:
                            approved[parts[1].strip()] = parts[0].strip().lower()
                    trusted = approved.get("axe.min.js", "")
                    digest = actual[len("sha256:"):] if actual.startswith("sha256:") else actual
                    if trusted and digest != trusted:
                        errors.append(
                            "axe_report engine bytes do not match the packaged axe-core "
                            "SHA256SUMS")
    candidate = _norm(ctx.get("candidate_tree") or ctx.get("candidate"))
    if candidate:
        reported = _norm(doc.get("candidate") or doc.get("candidate_tree"))
        if not reported:
            errors.append(
                "axe_report has no candidate binding; the adapter must record the "
                "candidate it scanned")
        elif reported != candidate:
            errors.append(
                f"axe_report candidate {reported!r} != evidence candidate {candidate!r}")
    if ctx.get("viewport"):
        planned = _norm(ctx.get("viewport"))
        mapping = ctx.get("viewport_px") if isinstance(ctx.get("viewport_px"), dict) else {}
        expected_px = _viewport_px(planned) or _viewport_px(mapping.get(planned))
        if not expected_px:
            errors.append(
                f"axe_report planned viewport {planned!r} has no viewport_px mapping; "
                "add page.viewport_px so a label can be bound to a browser size")
        elif _viewport_px(doc.get("viewport")) != expected_px:
            errors.append(
                f"axe_report viewport {doc.get('viewport')!r} != planned {planned!r} "
                f"({expected_px})")
    required_tags = [str(x) for x in (ctx.get("tags") or []) if str(x)]
    if required_tags:
        have = {str(x) for x in (doc.get("runTags") or doc.get("tags") or [])}
        tool_options = doc.get("toolOptions") if isinstance(doc.get("toolOptions"), dict) else {}
        run_only = tool_options.get("runOnly") if isinstance(tool_options.get("runOnly"), dict) else {}
        have.update(str(x) for x in (run_only.get("values") or []))
        missing = [tag for tag in required_tags if tag not in have]
        if missing:
            errors.append(f"axe_report did not run the required rule tags {missing[:8]}")
    stamp = _timestamp(doc.get("timestamp") or doc.get("capturedAt"))
    started = _timestamp(ctx.get("started_at"))
    finished = _timestamp(ctx.get("finished_at"))
    if started is not None or finished is not None:
        if stamp is None:
            errors.append("axe_report has no scan timestamp to bind to this run")
        elif started is not None and stamp < started - 120:
            errors.append("axe_report predates this evidence run (copied scan result)")
        elif finished is not None and stamp > finished + 120:
            errors.append("axe_report is later than this evidence run (not this scan)")
    if ctx.get("case_id") and _norm(doc.get("caseId")):
        if _norm(doc.get("caseId")) != _norm(ctx.get("case_id")):
            errors.append(
                f"axe_report caseId {doc.get('caseId')!r} != evidence case {ctx.get('case_id')!r}")
    if isinstance(doc.get("violations"), list):
        impacts = _axe_rule_impacts(root)
        rank = {"minor": 0, "moderate": 1, "serious": 2, "critical": 3}
        unresolved = []
        for violation in doc["violations"]:
            if not isinstance(violation, dict):
                unresolved.append("UNKNOWN")
                continue
            rule_id = _norm(violation.get("id")).lower()
            reported = _norm(violation.get("impact") or violation.get("severity")).lower()
            trusted = impacts.get(rule_id, "")
            # A violation's disposition is not self-declared: a report cannot
            # close it with status/resolved, and it cannot lower the engine's
            # own impact. Missing impact is unknown, not minor.
            if not reported:
                unresolved.append("UNKNOWN")
            elif trusted and rank.get(reported, 99) < rank.get(trusted, 0):
                unresolved.append(f"{reported}->{trusted}")
            elif reported in {"critical", "serious", "high", "blocker"}:
                unresolved.append(reported)
        if unresolved:
            errors.append(f"axe_report has unresolved violations: {unresolved[:4]}")
    return errors


def _keyboard_errors(doc, context: dict | None = None) -> list[str]:
    """A keyboard/focus claim needs a passing trace and a real return target."""
    ctx = context or {}
    if not isinstance(doc, dict):
        return ["keyboard_trace must be a JSON object"]
    errors = []
    for key in STATUS_KEYS:
        value = _norm(doc.get(key)).lower()
        if value and value not in PASS_VALUES:
            errors.append(f"keyboard_trace {key}={value!r} is not PASS")
    if not any(doc.get(key) for key in
               ("focus_sequence", "focus_trace", "tab_cycle", "focus_return", "steps")):
        errors.append("keyboard_trace has no focus sequence/return evidence")
    expected_return = _norm(ctx.get("focus_return"))
    if expected_return:
        actual = _norm(doc.get("focus_return"))
        if actual != expected_return:
            errors.append(
                f"keyboard_trace focus_return {actual or 'MISSING'!r} != planned "
                f"{expected_return!r}")
    return errors


def validate_artifact(root: Path, rel: str, command: str = "", strict: bool = False,
                      expected: dict | None = None,
                      context: dict | None = None) -> list[str]:
    """Return format/provenance errors for one evidence artifact.

    strict=True is used by per-case TDD packages: structured artifacts must
    carry the fields their name promises, not arbitrary text with a matching
    filename.
    """
    rel = _norm(rel)
    if not rel:
        return ["artifact path is empty"]
    path = (Path(root) / rel).resolve()
    if not _inside(Path(root), path):
        return [f"artifact path escapes the package: {rel}"]
    if not path.is_file():
        return [f"artifact file is missing: {rel}"]
    data = path.read_bytes()
    if not data:
        return [f"artifact is empty: {rel}"]
    text = data.decode("utf-8", "replace")
    if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".zip"}:
        if len(data) < 64:
            return [f"binary artifact is implausibly small: {rel}"]
        suffix = path.suffix.lower()
        if strict and suffix == ".png":
            width, height = _png_size(data)
            if width < 32 or height < 32:
                return [f"screenshot dimensions {width}x{height} are implausibly small: {rel}"]
        magic = {
            ".zip": b"PK\x03\x04",
            ".png": b"\x89PNG\r\n\x1a\n",
            ".jpg": b"\xff\xd8\xff",
            ".jpeg": b"\xff\xd8\xff",
            ".webp": b"RIFF",
        }[suffix]
        if not data.startswith(magic):
            return [f"binary artifact is not a real {suffix}: {rel}"]
        return []
    if _placeholder(text):
        return [f"artifact is a placeholder, not a result: {rel}"]

    name = path.name.lower()
    stem = path.stem.lower()
    kind = name if name in ARTIFACT_KINDS else (stem if stem in ARTIFACT_KINDS else "")
    if not kind and (name.endswith("_probe.json") or stem.endswith("_probe")):
        kind = "provider_probe"
    if not kind and strict and "junit" in name:
        return [f"ARTIFACT_JUNIT_INVALID: {rel} names JUnit but is not an exact junit artifact"]

    if kind == "axe_report":
        doc = _json_artifact(text)
        if doc is None:
            return [f"axe_report must be structured JSON, not free text: {rel}"]
        return _axe_errors(doc, context, root)

    if kind == "keyboard_trace":
        doc = _json_artifact(text)
        if doc is None:
            return [f"keyboard_trace must be structured JSON, not free text: {rel}"]
        return _keyboard_errors(doc, context)

    if kind == "provider_probe":
        doc = _json_artifact(text)
        expected = stem[:-len("_probe")] if stem.endswith("_probe") else ""
        return _provider_probe(doc, expected)

    if strict and kind in {"db_snapshot", "readback", "request_response"}:
        doc = _json_artifact(text)
        if kind == "db_snapshot":
            return _db_snapshot(doc, expected, context)
        if kind == "readback":
            return _readback(doc, expected)
        return _request_response(doc)

    if kind == "junit":
        if text.lstrip().startswith("<") or path.suffix.lower() == ".xml":
            return _junit_xml(text)
        doc = _json_artifact(text)
        return _junit_json(doc, command)

    if kind == "business_oracle":
        doc = _json_artifact(text)
        if not isinstance(doc, dict):
            return ["business_oracle must be a JSON object"]
        missing = [k for k in BUSINESS_KEYS if not _norm(doc.get(k))]
        if missing:
            return [f"business_oracle missing {missing}"]
        errors: list[str] = []
        postcondition = _norm(doc.get("postcondition")).strip().lower()
        if postcondition in {"failed", "fail", "denied", "rejected", "error",
                             "not run", "not_run", "missing", "blocked"}:
            errors.append(f"business_oracle postcondition is a failure: {postcondition}")
        for key in STATUS_KEYS:
            value = _norm(doc.get(key)).lower()
            if value and value not in PASS_VALUES:
                errors.append(f"business_oracle {key}={value!r} is not PASS")
        errors.extend(_business_readback_errors(doc, expected))
        return errors

    if kind in {"contract_report", "migration_log", "security_report",
                "perf_report", "ai_eval_report", "recovery_trace",
                "concurrency_trace", "event_trace", "axe_report"}:
        doc = _json_artifact(text)
        if doc is None:
            return [f"{kind} must be structured JSON, not free text"]
        if isinstance(doc, dict) and "exit_code" in doc:
            try:
                code = int(doc.get("exit_code"))
            except Exception:
                return [f"{kind} run payload has non-integer exit_code"]
            if code != 0:
                return [f"{kind} run payload exit_code={code}"]
            declared = _norm(doc.get("command"))
            if not declared:
                return [f"{kind} run payload has no command"]
            if command and declared != command:
                return [f"{kind} run payload command does not match acceptance"]
            if kind == "contract_report" and not any(
                    k in doc for k in ("contract", "contracts", "endpoints", "routes", "checks")):
                return ["contract_report run payload has no contract content"]
            if kind == "security_report" and "findings" not in doc:
                return ["security_report run payload has no findings list"]
            if kind == "migration_log" and not any(k in doc for k in ("migration", "applied")):
                return ["migration_log run payload has no migration result"]
            if kind == "axe_report" and "violations" not in doc:
                return ["axe_report run payload has no violations list"]
            for key in STATUS_KEYS:
                value = _norm(doc.get(key)).lower()
                if value and value not in PASS_VALUES:
                    return [f"{kind} {key}={value!r} is not PASS"]
            return _report_semantics(kind, doc, strict)
        if isinstance(doc, dict):
            if kind == "contract_report" and not any(
                    k in doc for k in ("contract", "contracts", "endpoints", "routes", "checks")):
                return ["contract_report has no contract/endpoint/route/check content"]
            if kind == "security_report" and "findings" not in doc:
                return ["security_report has no findings list"]
            if kind == "axe_report" and "violations" not in doc:
                return ["axe_report has no violations list"]
            if kind in {"migration_log", "perf_report", "ai_eval_report"} \
                    and not any(k in doc for k in ("migration", "applied", "metrics", "evaluation", "results")):
                return [f"{kind} has no result content"]
            if not _status_pass(doc):
                return [f"{kind} status/result is not PASS"]
            return _report_semantics(kind, doc, strict)
        if isinstance(doc, list) and doc:
            if kind == "concurrency_trace":
                return _concurrency_errors({"observations": doc})
            if kind == "recovery_trace":
                return _recovery_errors({"attempts": doc})
            if kind == "event_trace":
                return _report_semantics("event_trace", {"events": doc})
            return []
        return [f"{kind} is empty"]

    if kind == "trace":
        if data[:4] == b"PK\x03\x04":
            return []
        doc = _json_artifact(text)
        if isinstance(doc, (dict, list)) and doc:
            return []
        return ["trace must be a non-empty JSON trace or zip"]

    if len(text.strip()) < 2:
        return [f"artifact content is empty: {rel}"]
    return []
