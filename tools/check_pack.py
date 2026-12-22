#!/usr/bin/env python3
"""Check the structure and basic evidence of an Ordexa complete development pack (stdlib only).

Usage: ``python3 tools/check_pack.py <pack-dir> [--json]``

Required (FAIL when missing/broken): top-level ``README.md`` with status/HEAD/verification/L2/
recheck/residual sections; ``docs/README.md`` plus UI-UX spec, architecture contract and independent
audit report; ``evidence/`` with a non-empty PNG, a parseable ``axe*.json`` whose serious and critical
counts are both 0, a non-empty test output (``*test*.txt``/``*.log``), ``evidence/l2/`` with a JSON
result paired with a non-empty ``.sig``, and a non-empty ``VERIFY.md`` (root or ``evidence/l2/``).
Advisory (WARN only): ``input/``, ``export/`` archives, ``e2e/`` tests, remediation report and L2
outcome reasonableness. Residual template placeholders (uppercase ``{{NAME}}`` or literal ``{{...}}``,
``TODO``, ``FIXME``, ``TBD``, ``<fill``; Jinja expressions such as ``{{ request.path }}`` are ignored)
in delivery documents are FAIL. Invalid L2 JSON is FAIL; its outcome sanity is WARN.

Boundary: this tool checks structure, non-emptiness, misplaced placeholders and basic JSON fields
only. It does not verify business correctness, that tests or browser journeys really ran, that
evidence is bound to HEAD, or that signatures are valid. Exit codes: 0 PASS/WARN (no FAIL), 1 FAIL,
2 bad usage or path.
"""
import argparse
import json
import re
import sys
from pathlib import Path

BOUNDARY = ("结构与非空检查、占位符扫描、axe serious/critical 计数与基础 JSON 解析；"
            "不验证业务内容真伪、测试是否真实运行、证据与 HEAD 的绑定或签名有效性。")

README_KEYWORDS = (
    ("HEAD", re.compile(r"HEAD|\bcommit\b|提交", re.IGNORECASE)),
    ("状态/status", re.compile(r"状态|status", re.IGNORECASE)),
    ("验证/测试/verify/test", re.compile(r"验证|测试|verify|test|passed|通过", re.IGNORECASE)),
    ("L2", re.compile(r"\bL2\b", re.IGNORECASE)),
    ("复核/recheck/command", re.compile(r"复核|复检|重跑|recheck|rerun|reproduce|命令|command", re.IGNORECASE)),
    ("残余/限制/residual", re.compile(r"残余|限制|遗留|未验证|待验证|residual|limitation|risk", re.IGNORECASE)),
)

PLACEHOLDER_PATTERNS = (
    ("{{...}}", re.compile(r"\{\{\s*(?:\.\.\.|[A-Z][A-Z0-9_ ]*)\s*\}\}")),
    ("TODO", re.compile(r"\bTODO\b")),
    ("FIXME", re.compile(r"\bFIXME\b")),
    ("TBD", re.compile(r"\bTBD\b")),
    ("<fill", re.compile(r"<fill", re.IGNORECASE)),
)

CORE_DOCS = (
    ("UI-UX spec", "ui"),
    ("architecture contract", "arch"),
    ("independent audit report", "audit"),
)


class Report:
    """Collects PASS/WARN/FAIL results in deterministic order."""

    def __init__(self, pack):
        self.pack = pack
        self.results = []

    def add(self, level, name, message, path=None):
        item = {"level": level, "name": name, "message": message}
        if path is not None:
            item["path"] = path
        self.results.append(item)

    def counts(self):
        counts = {"pass": 0, "warn": 0, "fail": 0}
        for item in self.results:
            counts[item["level"].lower()] += 1
        return counts


def _rel(pack, path):
    try:
        return path.relative_to(pack).as_posix()
    except ValueError:
        return str(path)


def _nonempty(path):
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def _read_text(path):
    try:
        return path.read_text("utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def _one_line(exc):
    return " ".join(str(exc).split())[:200]


def _is_ui_doc(name):
    n = name.lower()
    if any(key in n for key in ("ui-ux", "ui_ux", "uiux", "ui/ux", "ui ux")):
        return True
    has_ui = re.search(r"(^|[^a-z])ui([^a-z]|$)", n) is not None or "界面" in name or "交互" in name
    return has_ui and ("规格" in name or "spec" in n or "ux" in n)


def _doc_match(name, kind):
    n = name.lower()
    if kind == "ui":
        return _is_ui_doc(name)
    if kind == "arch":
        return "架构" in name or "architecture" in n
    if kind == "audit":
        return "审计" in name or "audit" in n
    if kind == "remediation":
        return "整改" in name or "remediation" in n
    return False


def check_readme(pack, report):
    path = pack / "README.md"
    if not path.is_file():
        report.add("FAIL", "readme", "missing README.md")
        return
    text = _read_text(path)
    if not text.strip():
        report.add("FAIL", "readme", "README.md is empty or unreadable")
        return
    missing = [label for label, pattern in README_KEYWORDS if not pattern.search(text)]
    if missing:
        report.add("FAIL", "readme", "README.md missing required section keyword(s): " + ", ".join(missing))
    else:
        report.add("PASS", "readme", "README.md has status/HEAD/verification/L2/recheck/residual sections")


def check_docs(pack, report):
    docs = pack / "docs"
    if not docs.is_dir():
        report.add("FAIL", "docs", "missing docs/ directory")
        return
    if _nonempty(docs / "README.md"):
        report.add("PASS", "docs", "docs/README.md present and non-empty")
    else:
        report.add("FAIL", "docs", "missing or empty docs/README.md")
    md_files = sorted(p for p in docs.rglob("*.md") if p.is_file() and p.name.lower() != "readme.md")
    if not md_files:
        report.add("FAIL", "docs", "no documentation files under docs/ besides README.md")
        return
    for label, kind in CORE_DOCS:
        matches = [p for p in md_files if _doc_match(p.name, kind)]
        if not matches:
            report.add("FAIL", "docs", "missing core document: " + label)
        else:
            good = next((p for p in matches if _nonempty(p)), None)
            if good is None:
                report.add("FAIL", "docs", "core document is empty: " + label + " (" + _rel(pack, matches[0]) + ")")
            else:
                report.add("PASS", "docs", label + " present: " + _rel(pack, good))
    remediation = [p for p in md_files if _doc_match(p.name, "remediation")]
    if not remediation:
        report.add("WARN", "docs", "no remediation/re-verification report under docs/ (recommended)")
    elif not any(_nonempty(p) for p in remediation):
        report.add("WARN", "docs", "remediation report is empty: " + _rel(pack, remediation[0]))
    else:
        good = next(p for p in remediation if _nonempty(p))
        report.add("PASS", "docs", "remediation report present: " + _rel(pack, good))


def _files_with_suffix(base, suffix):
    return sorted(p for p in base.rglob("*") if p.is_file() and p.suffix.lower() == suffix)


def _to_int(value):
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _pair(counts):
    serious = _to_int(counts.get("serious", 0))
    critical = _to_int(counts.get("critical", 0))
    if serious is None or critical is None:
        return None
    return serious, critical


def _violation_counts(violations):
    serious = critical = 0
    for item in violations:
        if not isinstance(item, dict):
            continue
        impact = item.get("impact")
        if impact == "serious":
            serious += 1
        elif impact == "critical":
            critical += 1
    return serious, critical


def _sum_counts(parts):
    total = [0, 0]
    seen = False
    for part in parts:
        if part is None:
            continue
        seen = True
        total[0] += part[0]
        total[1] += part[1]
    return (total[0], total[1]) if seen else None


def axe_counts(obj):
    """Return (serious, critical) from common axe-results JSON shapes, or None when unknown."""
    if isinstance(obj, dict):
        summary = obj.get("summary")
        if isinstance(summary, dict) and ("serious" in summary or "critical" in summary):
            return _pair(summary)
        if "serious" in obj or "critical" in obj:
            return _pair(obj)
        counts = obj.get("counts")
        if isinstance(counts, dict) and ("serious" in counts or "critical" in counts):
            return _pair(counts)
        violations = obj.get("violations")
        if isinstance(violations, list):
            return _violation_counts(violations)
        scans = obj.get("scans")
        if isinstance(scans, list):
            return _sum_counts(axe_counts(item) for item in scans)
        return None
    if isinstance(obj, list):
        return _sum_counts(axe_counts(item) for item in obj)
    return None


def _find_sig(json_path):
    for candidate in (Path(str(json_path) + ".sig"), json_path.with_suffix(".sig")):
        if candidate.is_file():
            return candidate
    return None


def l2_outcome_problems(obj, filename):
    """Return advisory problems about an L2 result's outcome/verdict."""
    if not isinstance(obj, dict):
        return ["JSON root is not an object"]
    problems = []
    kind = str(obj.get("kind") or "").lower()
    outcome = obj.get("outcome")
    if outcome == "error":
        problems.append("outcome is 'error'")
    elif outcome == "fail":
        problems.append("outcome is 'fail'")
    if kind == "suite":
        if outcome not in ("ran", "pass", "none"):
            problems.append("suite outcome {!r} not in ran/pass/none".format(outcome))
        if obj.get("others_ok") is False:
            problems.append("others_ok is false")
        tokens = obj.get("tokens")
        if isinstance(tokens, dict):
            failed = []
            for key in sorted(tokens):
                value = tokens[key]
                result = value.get("result", value.get("outcome")) if isinstance(value, dict) else None
                if result not in (None, "passed"):
                    failed.append(str(key))
            if failed:
                problems.append("non-passing suite token(s): " + ", ".join(failed[:5]))
    elif kind == "audit":
        if outcome not in ("audited", "none"):
            problems.append("audit outcome {!r} not in audited/none".format(outcome))
        delivery = obj.get("delivery")
        if isinstance(delivery, dict) and delivery.get("verdict") not in (None, "pass"):
            problems.append("delivery verdict {!r}".format(delivery.get("verdict")))
    elif kind == "task":
        if outcome not in ("pass", "none"):
            problems.append("task outcome {!r} not in pass/none".format(outcome))
    elif not kind:
        lower = filename.lower()
        if any(word in lower for word in ("suite", "audit", "task")) and outcome in (None, "error", "fail"):
            problems.append("missing/unexpected outcome {!r}".format(outcome))
    return problems


def check_verify(pack, report):
    candidates = [pack / "VERIFY.md", pack / "evidence" / "l2" / "VERIFY.md"]
    existing = [p for p in candidates if p.is_file()]
    good = next((p for p in existing if _nonempty(p)), None)
    if good is not None:
        report.add("PASS", "verify-md", "VERIFY.md present: " + _rel(pack, good))
    elif existing:
        report.add("FAIL", "verify-md", "VERIFY.md is empty: " + _rel(pack, existing[0]))
    else:
        report.add("FAIL", "verify-md", "missing VERIFY.md (root VERIFY.md or evidence/l2/VERIFY.md)")


def _check_l2(pack, evidence, report):
    l2 = evidence / "l2"
    if not l2.is_dir():
        report.add("FAIL", "evidence-l2", "missing evidence/l2/ directory")
        return
    jsons = sorted(p for p in l2.glob("*.json") if p.is_file())
    if not jsons:
        report.add("FAIL", "evidence-l2", "no *.json under evidence/l2/")
        return
    valid_pairs = []
    for path in jsons:
        sig = _find_sig(path)
        if sig is None:
            report.add("WARN", "evidence-l2", "no paired .sig for " + _rel(pack, path))
        elif sig.stat().st_size == 0:
            report.add("FAIL", "evidence-l2", "empty .sig for " + _rel(pack, path) + ": " + _rel(pack, sig))
        else:
            valid_pairs.append((path, sig))
        try:
            obj = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError) as exc:
            report.add("FAIL", "evidence-l2", "invalid JSON in " + _rel(pack, path) + ": " + _one_line(exc))
            continue
        problems = l2_outcome_problems(obj, path.name)
        if problems:
            report.add("WARN", "evidence-l2", _rel(pack, path) + ": " + "; ".join(problems))
        else:
            report.add("PASS", "evidence-l2", "L2 result outcome reasonable: " + _rel(pack, path))
    if not valid_pairs:
        report.add("FAIL", "evidence-l2", "no evidence/l2/*.json has a non-empty paired .sig")
    else:
        path, sig = valid_pairs[0]
        report.add("PASS", "evidence-l2", "signed result pair: " + _rel(pack, path) + " + " + _rel(pack, sig))


def check_evidence(pack, report):
    evidence = pack / "evidence"
    if not evidence.is_dir():
        report.add("FAIL", "evidence", "missing evidence/ directory")
        check_verify(pack, report)
        return
    pngs = _files_with_suffix(evidence, ".png")
    good_pngs = [p for p in pngs if p.stat().st_size > 0]
    if not pngs:
        report.add("FAIL", "evidence-png", "no *.png screenshot under evidence/")
    elif not good_pngs:
        report.add("FAIL", "evidence-png", "all PNG screenshots under evidence/ are empty")
    else:
        report.add("PASS", "evidence-png", "{} non-empty PNG screenshot(s)".format(len(good_pngs)))

    axe_files = sorted(p for p in evidence.rglob("*.json")
                       if p.is_file() and p.name.lower().startswith("axe"))
    if not axe_files:
        report.add("FAIL", "evidence-axe", "no axe*.json scan under evidence/")
    else:
        for path in axe_files:
            try:
                obj = json.loads(path.read_text("utf-8"))
            except (OSError, ValueError) as exc:
                report.add("FAIL", "evidence-axe", "invalid JSON in " + _rel(pack, path) + ": " + _one_line(exc))
                continue
            counts = axe_counts(obj)
            if counts is None:
                report.add("FAIL", "evidence-axe",
                           "cannot find serious/critical counts in " + _rel(pack, path))
            else:
                serious, critical = counts
                if serious or critical:
                    report.add("FAIL", "evidence-axe", "{}: serious={} critical={} (must be 0)".format(
                        _rel(pack, path), serious, critical))
                else:
                    report.add("PASS", "evidence-axe", "axe serious=0 critical=0: " + _rel(pack, path))

    outputs = []
    for path in sorted(evidence.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in (".txt", ".log"):
            continue
        name = path.name.lower()
        if "pytest" in name or "test" in name:
            outputs.append(path)
    good_outputs = [p for p in outputs if p.stat().st_size > 0]
    if not outputs:
        report.add("FAIL", "evidence-test-output",
                   "no test output file under evidence/ (name contains pytest/test, .txt/.log)")
    elif not good_outputs:
        report.add("FAIL", "evidence-test-output", "test output file(s) are empty: " +
                   ", ".join(_rel(pack, p) for p in outputs[:3]))
    else:
        report.add("PASS", "evidence-test-output", "test output present: " + _rel(pack, good_outputs[0]))

    _check_l2(pack, evidence, report)
    check_verify(pack, report)


def _doc_scan_files(pack):
    files = []

    def add(path):
        if path.is_file() and path not in files:
            files.append(path)

    add(pack / "README.md")
    docs = pack / "docs"
    if docs.is_dir():
        for path in sorted(docs.rglob("*.md")):
            add(path)
    add(pack / "VERIFY.md")
    add(pack / "evidence" / "l2" / "VERIFY.md")
    add(pack / "e2e" / "README.md")
    add(pack / "evidence" / "README.md")
    return files


def check_placeholders(pack, report):
    files = _doc_scan_files(pack)
    hits = []
    for path in files:
        text = _read_text(path)
        if not text:
            continue
        for token, pattern in PLACEHOLDER_PATTERNS:
            match = pattern.search(text)
            if match:
                line_no = text.count("\n", 0, match.start()) + 1
                hits.append("{}:{} ({})".format(_rel(pack, path), line_no, token))
    if hits:
        shown = hits[:12]
        more = "" if len(hits) <= 12 else " (+{} more)".format(len(hits) - 12)
        report.add("FAIL", "placeholders", "residual template placeholder(s): " + ", ".join(shown) + more)
    elif files:
        report.add("PASS", "placeholders", "no template placeholders in {} doc(s)".format(len(files)))


def check_supporting(pack, report):
    inp = pack / "input"
    inputs = [p for p in inp.rglob("*") if _nonempty(p)] if inp.is_dir() else []
    if inputs:
        report.add("PASS", "input", "input/ present with {} non-empty file(s)".format(len(inputs)))
    else:
        report.add("WARN", "input", "input/ missing or empty (recommended: PRD and material copies)")

    exp = pack / "export"
    exports = []
    if exp.is_dir():
        exports = [p for p in exp.rglob("*")
                   if _nonempty(p) and p.suffix.lower() in (".zip", ".bundle")]
    if exports:
        report.add("PASS", "export", "export/ contains {} non-empty .zip/.bundle archive(s)".format(len(exports)))
    else:
        report.add("WARN", "export", "export/ missing or has no non-empty .zip/.bundle")

    e2e = pack / "e2e"
    tests = []
    if e2e.is_dir():
        tests = [p for p in e2e.rglob("*.py")
                 if _nonempty(p) and "test" in p.name.lower()]
    if tests:
        report.add("PASS", "e2e", "e2e/ has test file(s): " + ", ".join(_rel(pack, p) for p in tests[:3]))
    else:
        report.add("WARN", "e2e", "e2e/ missing or has no non-empty test file")


def run_checks(pack):
    pack = Path(pack)
    report = Report(pack)
    check_readme(pack, report)
    check_docs(pack, report)
    check_evidence(pack, report)
    check_placeholders(pack, report)
    check_supporting(pack, report)
    return report


def payload(report, pack):
    counts = report.counts()
    return {
        "pack": str(Path(pack).resolve()),
        "ok": counts["fail"] == 0,
        "counts": counts,
        "results": report.results,
        "boundary": BOUNDARY,
    }


def format_text(report):
    lines = [
        "{:<4} {}: {}".format(item["level"], item["name"], item["message"])
        for item in report.results
    ]
    counts = report.counts()
    verdict = "FAIL" if counts["fail"] else "PASS"
    lines.append("check_pack: {} PASS, {} WARN, {} FAIL -- RESULT: {}".format(
        counts["pass"], counts["warn"], counts["fail"], verdict))
    lines.append("boundary: " + BOUNDARY)
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="check_pack.py",
        description="Check structure and basic evidence of an Ordexa complete development pack.")
    parser.add_argument("pack", help="path to the complete development pack directory")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args(argv)
    pack = Path(args.pack).expanduser()
    if not pack.exists():
        message = "pack directory not found: " + str(pack)
        if args.json:
            print(json.dumps({"pack": str(pack), "ok": False, "error": message, "boundary": BOUNDARY},
                             ensure_ascii=False, indent=2))
        print("check_pack: " + message, file=sys.stderr)
        return 2
    if not pack.is_dir():
        message = "pack path is not a directory: " + str(pack)
        if args.json:
            print(json.dumps({"pack": str(pack), "ok": False, "error": message, "boundary": BOUNDARY},
                             ensure_ascii=False, indent=2))
        print("check_pack: " + message, file=sys.stderr)
        return 2
    report = run_checks(pack)
    if args.json:
        print(json.dumps(payload(report, pack), ensure_ascii=False, indent=2))
    else:
        print(format_text(report))
    return 1 if report.counts()["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
