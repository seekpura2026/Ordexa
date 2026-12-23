#!/usr/bin/env python3
"""Executable fixture probes for the v6 package toolchain.

The legacy audit_package cases were removed with the clean cut: historical
packages are read-only evidence, not a second execution model. These probes
exercise the shipped v6 helpers directly.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve()
PACKAGE_ROOT = HERE.parents[2]
CHECKS = PACKAGE_ROOT / "checks"


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _module(name: str):
    path = PACKAGE_ROOT / "checks" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"fixture_{name}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def unit_postcondition() -> tuple[str, bool, str]:
    ac = _module("artifact_check")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        _write(root, "business_oracle.json", json.dumps({
            "object_id": "order", "status": "PASS",
            "postcondition": "status reads STORED",
            "readback": {"status": "FAILED"},
            "expected": {"readback": "order.get", "postcondition": "status reads STORED"}}))
        errors = ac.validate_artifact(root, "business_oracle.json", strict=True)
    specific = [e for e in errors if "FAILED" in e and "STORED" in e]
    return ("unit_postcondition_reads", bool(specific),
            f"errors={errors} specific={specific}")


def unit_db_assertions() -> tuple[str, bool, str]:
    ac = _module("artifact_check")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        _write(root, "db_snapshot", json.dumps({
            "rows": [{"id": 1}],
            "assertions": [{"assertion": "one row", "status": "PASS"}]}))
        errors = ac.validate_artifact(root, "db_snapshot", strict=True,
                                      context={"db_assertions": ["one row", "audit event"]})
    return ("unit_db_assertions", any("audit event" in e for e in errors), f"{errors}")


def unit_a11y_contract() -> tuple[str, bool, str]:
    ac = _module("artifact_check")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        _write(root, "docs/a11y/page.html", "<html></html>")
        _write(root, "alt/docs/a11y/page.html", "<html></html>")
        right_page = ac._url_matches((root / "docs/a11y/page.html").as_uri(),
                                     "docs/a11y/page.html", root)
        alt_page = ac._url_matches((root / "alt/docs/a11y/page.html").as_uri(),
                                   "docs/a11y/page.html", root)
        remote_page = ac._url_matches("http://evil.example/docs/a11y/page.html",
                                      "docs/a11y/page.html", root)
        route_exact = ac._url_matches("http://app.example/admin/checkout", "/checkout")
    return ("unit_a11y_full_path",
            right_page and not alt_page and not remote_page and not route_exact,
            f"right={right_page} alt={alt_page} remote={remote_page} "
            f"route={route_exact}")


def unit_views_close_sync() -> tuple[str, bool, str]:
    bv = _module("build_views")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        _write(root, "EXECUTION/CHAIN.json", json.dumps({
            "chain_id": "CHAIN-FIXTURE", "status": "COMPLETE"}))
        _write(root, "EXECUTION/STARTS.json", json.dumps({"starts": [{
            "start_id": "S1", "start_status": "CLOSED_DONE", "task_ids": ["T1"]}]}))
        _write(root, "EXECUTION/TASKS.json", json.dumps({"tasks": [{
            "task_id": "T1", "status": "DONE"}]}))
        _write(root, "EXECUTION/ACCEPTANCE.json", json.dumps({"gates": [{
            "gate_id": "A1", "status": "PASS"}]}))
        _write(root, "EXECUTION/EVIDENCE_INDEX.json", json.dumps({"records": [{
            "evidence_id": "EV1", "task_id": "T1", "case_id": "A1",
            "artifacts": [{"path": "evidence/axe_report"}]}]}))
        _write(root, "evidence/axe_report", json.dumps({
            "testEngine": {"name": "axe-core", "version": "4.10.3"},
            "violations": [], "incomplete": []}))
        _write(root, "START_HERE.md",
               "# Fixture\n\n- 状态：`PAUSED`\n- START：1；Task：1；Acceptance：0（全部 `NOT_RUN`）\n")
        bv.write_views(root)
        views = json.loads((root / "EXECUTION/VIEWS.json").read_text(encoding="utf-8"))
        entry = (root / "START_HERE.md").read_text(encoding="utf-8")
        (root / "EXECUTION/EVIDENCE_INDEX.json").unlink()
        bv.write_views(root)
        zero_views = json.loads((root / "EXECUTION/VIEWS.json").read_text(encoding="utf-8"))
    ok = (str((views.get("chain") or {}).get("id")) == "CHAIN-FIXTURE"
          and str((views.get("chain") or {}).get("status")) == "COMPLETE"
          and (views.get("a11y") or {}).get("native_runs") == 1
          and (zero_views.get("a11y") or {}).get("native_runs") == 0
          and "CHAIN-FIXTURE" in entry and "COMPLETE" in entry)
    return ("unit_views_close_sync", ok,
            f"views={views.get('chain')} a11y={views.get('a11y')} "
            f"zero={zero_views.get('a11y')}")


def unit_evidence_history() -> tuple[str, bool, str]:
    he = _module("host_evidence")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        _write(root, "evidence/run.txt", "first")
        first = he.capture(root, "T", "C", "python3 -c \"print('first')\"",
                           ["evidence/run.txt"], candidate="sha256:first")
        first["kind"] = "RUN"
        he.append_record(root, first)
        second = he.capture(root, "T", "C", "python3 -c \"print('second')\"",
                            ["evidence/run.txt"], candidate="sha256:second")
        second["kind"] = "RUN"
        he.append_record(root, second)
        index = json.loads((root / "EXECUTION/EVIDENCE_INDEX.json").read_text(encoding="utf-8"))
        rows = [r for r in index.get("records") or [] if str(r.get("kind")) == "RUN"]
        history = [h for row in rows for h in (row.get("history") or [])]
    ok = (len(rows) == 1 and any(h.get("evidence_id") == first.get("evidence_id")
                                 for h in history))
    return ("unit_evidence_history", ok, f"rows={len(rows)} history={len(history)}")


def unit_close_receipt() -> tuple[str, bool, str]:
    rc = _module("release_check")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        gate_rel = "EXECUTION/GATES/START-S.json"
        receipt = {"schema_version": "1.0", "kind": "START_CLOSE_GATE",
                   "start_id": "S", "status": "CLOSED_DONE",
                   "gate_result": {"result": "PASS", "errors": []},
                   "created_at": "2026-12-08T00:00:00Z"}
        receipt["receipt_digest"] = rc._canonical_digest(receipt)
        _write(root, gate_rel, json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
        import hashlib
        file_sha = hashlib.sha256((root / gate_rel).read_bytes()).hexdigest()
        start = {"start_id": "S", "close_gate": {
            "path": gate_rel, "digest": receipt["receipt_digest"], "file_sha256": file_sha}}
        valid = not rc.start_close_receipt_errors(root, start)
        forged = dict(receipt, created_at="2026-12-09T00:00:00Z")
        _write(root, gate_rel, json.dumps(forged, ensure_ascii=False, indent=2) + "\n")
        start["close_gate"]["file_sha256"] = hashlib.sha256(
            (root / gate_rel).read_bytes()).hexdigest()
        rejected = any("content digest" in e for e in rc.start_close_receipt_errors(root, start))
    return ("unit_close_receipt", valid and rejected, f"valid={valid} rejected={rejected}")


UNIT_CASES = (unit_postcondition, unit_db_assertions, unit_a11y_contract,
                unit_views_close_sync, unit_evidence_history, unit_close_receipt)



def unit_export_warn_policy() -> tuple[str, bool, str]:
    ep = _module("export_package")
    warn = {"result": "WARN", "finding_counts": {"P0": 0, "P1": 0, "P2": 2}}
    passdoc = {"result": "PASS", "finding_counts": {"P0": 0, "P1": 0}}
    blocked = {"result": "PASS", "finding_counts": {"P0": 0, "P1": 1}}
    ok = (ep.result_policy(warn, False).startswith("ONEPACK_WARN_REQUIRES_ALLOW_WARN")
          and ep.result_policy(warn, True) == ""
          and ep.result_policy(passdoc, False) == ""
          and ep.result_policy(blocked, True).startswith("ONEPACK_NOT_EXPORTABLE"))
    return ("unit_export_warn_policy", ok,
            f"warn_denied={ep.result_policy(warn, False)[:40]} "
            f"warn_allowed={ep.result_policy(warn, True)!r}")


def unit_source_index_required() -> tuple[str, bool, str]:
    """v6 compiles from SOURCE_INDEX only; a plain PRD is not a source ledger."""
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        _write(root, "docs/prd/PRD.md", "# P\n\n必须保留退款记录。\n")
        proc = subprocess.run(
            [sys.executable, "-I", str(CHECKS / "build_plan.py"),
             "--root", str(root), "--write"],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return ("unit_source_index_required",
                proc.returncode != 0 and "SOURCE_INDEX_REQUIRED" in proc.stdout,
                proc.stdout[:300])


UNIT_CASES = (unit_postcondition, unit_db_assertions, unit_a11y_contract,
              unit_views_close_sync, unit_evidence_history, unit_close_receipt,
              unit_source_index_required, unit_export_warn_policy)


def run_public() -> int:
    failures = 0
    for case in UNIT_CASES:
        name, ok, detail = case()
        print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}")
        failures += 0 if ok else 1
    return failures


def main() -> int:
    failures = run_public()
    total = len(UNIT_CASES)
    print(f"{total - failures}/{total} fixtures passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
