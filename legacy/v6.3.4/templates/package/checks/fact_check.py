#!/usr/bin/env python3
"""Validate structured execution facts and their factRefs.

Usage:
  python3 -I checks/fact_check.py validate --root . --fact path/to/fact.json
  python3 -I checks/fact_check.py validate --root .
  python3 -I checks/fact_check.py --self-test
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path

FACTS = "EXECUTION/FACTS"
SHA_RE = re.compile(r"^(?:sha256:)?[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40,64}$")
REQUIRED = ("case", "commit", "expected", "observed", "runtimeIdentity", "actor",
            "objectOrFixture", "requestOrAction", "independentReadback",
            "negativeOrBoundary", "specReview", "codeReview", "reviewMode", "factRefs")
REVIEW_MODES = {"SELF_REVIEW", "INDEPENDENT_AGENT", "HUMAN", "CI"}


def finding(code: str, path: str, message: str, fix: str) -> dict:
    return {"code": code, "severity": "P1", "path": path, "message": message, "fix": fix}


def safe_ref(root: Path, rel: str) -> Path | None:
    if not isinstance(rel, str) or not rel.startswith(("evidence/", "EXECUTION/")):
        return None
    if rel.startswith(("/", "\\")) or ".." in Path(rel).parts:
        return None
    p = root / rel
    try:
        if p.is_symlink() or not p.resolve().is_relative_to(root.resolve()):
            return None
    except OSError:
        return None
    return p


def validate_fact(root: Path, doc: dict, rel: str) -> list[dict]:
    findings: list[dict] = []
    if not isinstance(doc, dict):
        return [finding("FACT_NOT_OBJECT", rel, "fact must be a JSON object", "Use the schema shape.")]
    for key in REQUIRED:
        value = doc.get(key)
        if key == "factRefs":
            if not isinstance(value, list) or not value:
                findings.append(finding("FACT_REFS_MISSING", rel, "factRefs must be a non-empty list",
                                        "Attach at least one archived log/artifact."))
            continue
        if not isinstance(value, str) or not value.strip():
            findings.append(finding("FACT_FIELD_MISSING", rel, f"missing/non-string {key}", f"Fill {key} with the real value."))
    if isinstance(doc.get("commit"), str) and not COMMIT_RE.fullmatch(doc["commit"]):
        findings.append(finding("FACT_COMMIT_INVALID", rel, "commit must be 40-64 hex", "Use the actual commit."))
    mode = doc.get("reviewMode")
    if mode not in REVIEW_MODES:
        findings.append(finding("FACT_REVIEW_MODE_INVALID", rel, f"invalid reviewMode {mode!r}",
                                "Use SELF_REVIEW/INDEPENDENT_AGENT/HUMAN/CI."))
    if mode in {"INDEPENDENT_AGENT", "HUMAN", "CI"} and not str(doc.get("reviewer") or "").strip():
        findings.append(finding("FACT_REVIEWER_MISSING", rel, "independent review needs a reviewer identity",
                                "Record the real reviewer/issuer."))
    refs = doc.get("factRefs")
    if isinstance(refs, list):
        for i, ref in enumerate(refs):
            p = f"{rel}.factRefs[{i}]"
            if not isinstance(ref, dict):
                findings.append(finding("FACT_REF_NOT_OBJECT", p, "factRef must be an object", "Use path/sha256."))
                continue
            path = safe_ref(root, ref.get("path"))
            digest = ref.get("sha256")
            if path is None or not path.is_file():
                findings.append(finding("FACT_REF_PATH_INVALID", p, "factRef path is missing/unsafe",
                                        "Use a regular file under evidence/ or EXECUTION/."))
                continue
            if not isinstance(digest, str) or not SHA_RE.fullmatch(digest):
                findings.append(finding("FACT_REF_SHA_INVALID", p, "factRef sha256 must be 64-hex",
                                        "Hash the exact archived bytes."))
                continue
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            if actual != digest.removeprefix("sha256:"):
                findings.append(finding("FACT_REF_SHA_MISMATCH", p, "factRef bytes do not match sha256",
                                        "Recompute from the archived file; do not edit the ref."))
    return findings


def validate_one(root: Path, rel: str) -> dict:
    path = root / rel
    if not path.is_file() or path.is_symlink():
        return {"schema_version": "1.0", "kind": "FACT_CHECK", "result": "FAIL",
                "findings": [finding("FACT_MISSING", rel, "fact file missing/unsafe", "Use a regular file.")]}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"schema_version": "1.0", "kind": "FACT_CHECK", "result": "FAIL",
                "findings": [finding("FACT_JSON_INVALID", rel, f"invalid JSON: {exc}", "Fix the JSON.")]}
    findings = validate_fact(root, doc, rel)
    return {"schema_version": "1.0", "kind": "FACT_CHECK",
            "result": "PASS" if not findings else "FAIL", "findings": findings,
            "evidence_level": "STATIC", "audit_class": "LINT_ONLY",
            "limitations": ["Checks structure and factRef bytes; does not prove the observation or review is true."]}


def validate_all(root: Path) -> dict:
    folder = root / FACTS
    files = sorted(p for p in folder.glob("*.json") if p.name != "_template.json") if folder.is_dir() else []
    if not files:
        return {"schema_version": "1.0", "kind": "FACT_CHECK", "result": "NOT_APPLICABLE",
                "findings": [], "limitations": ["No execution facts present."]}
    findings: list[dict] = []
    for path in files:
        rel = path.relative_to(root).as_posix()
        findings.extend(validate_one(root, rel)["findings"])
    return {"schema_version": "1.0", "kind": "FACT_CHECK",
            "result": "PASS" if not findings else "FAIL", "findings": findings,
            "facts": len(files), "limitations": ["Checks structure and factRef bytes; not semantic truth."]}


def self_test() -> int:
    checks = 0
    with tempfile.TemporaryDirectory(prefix="fact-check-") as td:
        root = Path(td)
        (root / "evidence").mkdir(parents=True)
        (root / "EXECUTION/FACTS").mkdir(parents=True)
        artifact = root / "evidence/run.log"
        artifact.write_text("real output\n", encoding="utf-8")
        digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
        good = {
            "case": "A1", "commit": "a" * 40, "expected": "x", "observed": "y",
            "runtimeIdentity": "build 1", "actor": "ADMIN", "objectOrFixture": "fixture-1",
            "requestOrAction": "POST /x", "independentReadback": "SELECT 1",
            "negativeOrBoundary": "bad input rejected", "specReview": "ok", "codeReview": "ok",
            "reviewMode": "SELF_REVIEW", "reviewer": None,
            "factRefs": [{"path": "evidence/run.log", "sha256": digest}],
        }
        fact = root / "EXECUTION/FACTS/A1.json"
        fact.write_text(json.dumps(good), encoding="utf-8")
        checks += 1
        if validate_all(root)["result"] != "PASS":
            print("SELF_TEST FAIL valid", json.dumps(validate_all(root), ensure_ascii=False))
            return 1

        def expect_fail(label, mutate):
            nonlocal checks
            checks += 1
            import copy
            bad = copy.deepcopy(good)
            mutate(bad)
            fact.write_text(json.dumps(bad), encoding="utf-8")
            if validate_all(root)["result"] != "FAIL":
                print("SELF_TEST FAIL", label)
                return False
            return True

        ok = True
        ok &= expect_fail("missing field", lambda x: x.pop("independentReadback"))
        ok &= expect_fail("bad hash", lambda x: x["factRefs"][0].__setitem__("sha256", "f" * 64))
        ok &= expect_fail("path escape", lambda x: x["factRefs"][0].__setitem__("path", "evidence/../x"))
        ok &= expect_fail("independent no reviewer", lambda x: x.update({"reviewMode": "INDEPENDENT_AGENT", "reviewer": None}))
        if not ok:
            return 1
        fact.write_text(json.dumps(good), encoding="utf-8")
        (root / "EXECUTION/FACTS/_template.json").write_text(json.dumps({"case": "template"}), encoding="utf-8")
        checks += 1
        if validate_all(root)["result"] != "PASS":
            print("SELF_TEST FAIL template skipped")
            return 1
    print(f"SELF_TEST PASS {checks}/{checks}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", nargs="?", choices=["validate"], default="validate")
    ap.add_argument("--root", default=".")
    ap.add_argument("--fact", default="")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    root = Path(args.root).resolve()
    out = validate_one(root, args.fact) if args.fact else validate_all(root)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("result") in {"PASS", "NOT_APPLICABLE"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
