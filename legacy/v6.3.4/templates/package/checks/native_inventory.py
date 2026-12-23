#!/usr/bin/env python3
"""Compare a native test collection inventory with its execution report.

A passing report alone is not enough: the executed selectors must exactly match
the collected selectors. Missing, unexpected, skipped, duplicated or failed
target tests are rejected.

Usage:
  python3 -I checks/native_inventory.py compare --collection c.json --report r.json --runner vitest
  python3 -I checks/native_inventory.py --self-test
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path


def norm(value) -> str:
    return re.sub(r"\s+", " ", str(value or "").replace(" > ", " ")).strip()


def collection_rows(doc, runner: str) -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    if isinstance(doc, dict) and isinstance(doc.get("selectors"), list):
        for item in doc["selectors"]:
            if isinstance(item, dict):
                rows.append((str(item.get("file") or ""), norm(item.get("name") or item.get("title")),
                             str(item.get("project") or "")))
        return rows
    if isinstance(doc, list):
        for item in doc:
            if isinstance(item, dict):
                rows.append((str(item.get("file") or item.get("filepath") or ""),
                             norm(item.get("name") or item.get("fullName") or item.get("title")),
                             str(item.get("project") or item.get("projectName") or "")))
        return rows
    if isinstance(doc, dict) and isinstance(doc.get("tests"), list):
        for item in doc["tests"]:
            if isinstance(item, dict):
                rows.append((str(item.get("file") or ""), norm(item.get("title") or item.get("name")),
                             str(item.get("project") or "")))
        return rows
    raise ValueError(f"unsupported {runner} collection format")


def report_rows(doc, runner: str) -> list[tuple[str, str, str, str]]:
    rows: list[tuple[str, str, str, str]] = []
    if isinstance(doc, dict) and isinstance(doc.get("results"), list):
        for item in doc["results"]:
            if isinstance(item, dict):
                rows.append((str(item.get("file") or ""), norm(item.get("name") or item.get("title")),
                             str(item.get("project") or ""), str(item.get("status") or "")))
        return rows
    if isinstance(doc, dict) and isinstance(doc.get("testResults"), list):
        for suite in doc["testResults"]:
            if not isinstance(suite, dict):
                continue
            name = str(suite.get("name") or "")
            for test in suite.get("assertionResults") or []:
                if not isinstance(test, dict):
                    continue
                title = test.get("fullName") or test.get("title") or ""
                rows.append((name, norm(title), str(suite.get("projectName") or ""), str(test.get("status") or "")))
        return rows
    if isinstance(doc, dict) and isinstance(doc.get("suites"), list):
        def walk(suites):
            for suite in suites:
                if not isinstance(suite, dict):
                    continue
                for spec in suite.get("specs") or []:
                    if not isinstance(spec, dict):
                        continue
                    file = str(spec.get("file") or suite.get("file") or "")
                    for test in spec.get("tests") or []:
                        if not isinstance(test, dict):
                            continue
                        results = test.get("results") or []
                        statuses = [str(x.get("status") or "") for x in results if isinstance(x, dict)]
                        status = ("passed" if statuses and all(x == "passed" for x in statuses)
                                  and str(test.get("expectedStatus") or "passed") == "passed"
                                  else "failed")
                        rows.append((file, norm(spec.get("title")), str(test.get("projectName") or ""), status))
                walk(suite.get("suites") or [])
        walk(doc["suites"])
        return rows
    raise ValueError(f"unsupported {runner} report format")


def compare_docs(collection, report, runner: str = "generic") -> dict:
    try:
        expected = collection_rows(collection, runner)
        actual = report_rows(report, runner)
    except ValueError as exc:
        return {"schema_version": "1.0", "kind": "NATIVE_INVENTORY", "result": "FAIL",
                "errors": [str(exc)]}
    if not expected:
        return {"schema_version": "1.0", "kind": "NATIVE_INVENTORY", "result": "FAIL",
                "errors": ["collection is empty"]}
    exp = {(f, n, p) for f, n, p in expected}
    seen: set[tuple[str, str, str]] = set()
    errors: list[str] = []
    for f, n, p, status in actual:
        key = (f, n, p)
        if key in seen:
            errors.append(f"duplicate execution row: {key}")
        seen.add(key)
        if key not in exp:
            errors.append(f"unexpected execution row: {key}")
        if status != "passed":
            errors.append(f"target row not passed: {key} status={status!r}")
    missing = sorted(exp - seen)
    for key in missing:
        errors.append(f"missing execution row: {key}")
    if len(exp) != len(expected):
        errors.append("collection contains duplicate selectors")
    return {"schema_version": "1.0", "kind": "NATIVE_INVENTORY",
            "result": "PASS" if not errors else "FAIL",
            "collection": len(expected), "report": len(actual),
            "missing": len(missing), "errors": errors,
            "limitations": ["Compares inventory/selectors; it does not judge assertion semantics."]}


def self_test() -> int:
    checks = 0
    with tempfile.TemporaryDirectory(prefix="native-inventory-") as td:
        root = Path(td)
        collection = {"selectors": [{"file": "tests/a.test.ts", "name": "a > one"},
                                    {"file": "tests/a.test.ts", "name": "a > two"}]}
        report = {"results": [{"file": "tests/a.test.ts", "name": "a one", "status": "passed"},
                              {"file": "tests/a.test.ts", "name": "a two", "status": "passed"}]}
        checks += 1
        if compare_docs(collection, report)["result"] != "PASS":
            print("SELF_TEST FAIL valid", json.dumps(compare_docs(collection, report), ensure_ascii=False))
            return 1

        def expect_fail(label, rep):
            nonlocal checks
            checks += 1
            got = compare_docs(collection, rep)
            if got["result"] != "FAIL":
                print("SELF_TEST FAIL", label)
                return False
            return True

        ok = True
        ok &= expect_fail("missing", {"results": [report["results"][0]]})
        ok &= expect_fail("unexpected", {"results": report["results"] + [
            {"file": "tests/a.test.ts", "name": "a three", "status": "passed"}]})
        ok &= expect_fail("failed", {"results": [dict(report["results"][0], status="failed"), report["results"][1]]})
        ok &= expect_fail("duplicate", {"results": report["results"] + [report["results"][0]]})
        if not ok:
            return 1
        # Native Vitest/Playwright shapes are accepted.
        vitest = {"testResults": [{"name": "tests/a.test.ts", "assertionResults": [
            {"fullName": "a one", "status": "passed"}, {"fullName": "a two", "status": "passed"}]}]}
        checks += 1
        if compare_docs(collection, vitest, "vitest")["result"] != "PASS":
            print("SELF_TEST FAIL vitest", json.dumps(compare_docs(collection, vitest, "vitest"), ensure_ascii=False))
            return 1
    print(f"SELF_TEST PASS {checks}/{checks}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", nargs="?", choices=["compare"], default="compare")
    ap.add_argument("--collection", required=False)
    ap.add_argument("--report", required=False)
    ap.add_argument("--runner", default="generic")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if not args.collection or not args.report:
        print(json.dumps({"kind": "NATIVE_INVENTORY", "result": "FAIL",
                          "errors": ["--collection and --report required"]}, ensure_ascii=False))
        return 1
    try:
        collection = json.loads(Path(args.collection).read_text(encoding="utf-8"))
        report = json.loads(Path(args.report).read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"kind": "NATIVE_INVENTORY", "result": "FAIL",
                          "errors": [f"invalid input JSON: {exc}"]}, ensure_ascii=False, indent=2))
        return 1
    out = compare_docs(collection, report, args.runner)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["result"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
