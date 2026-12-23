#!/usr/bin/env python3
"""Validate the two-way trace crosswalk for imported/external plans.

It prevents a foreign plan from silently losing requirements, cases, tasks or
design items. The crosswalk is a mapping ledger, not a second plan.

Usage:
  python3 -I checks/trace_crosswalk.py validate --root .
  python3 -I checks/trace_crosswalk.py --self-test
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

LEDGER = "EXECUTION/TRACE_CROSSWALK.json"
SOURCE_LAYERS = {"REQUIREMENT", "ACCEPTANCE", "CASE", "BRANCH", "TASK", "PAGE",
                 "ACTION", "FORM", "TABLE", "DESIGN", "EVIDENCE", "TOOLING"}
TARGET_LAYERS = {"PRD_INDEX", "MODEL", "PLAN_MAPPING", "ACCEPTANCE", "TASKS",
                 "DESIGN_CONFORMANCE", "EVIDENCE_INDEX", "TEST_MATRIX", "CHANGE_CONTROL"}
STATUSES = {"MAPPED", "PARTIAL", "NEW", "UNMAPPED", "NOT_APPLICABLE"}


def finding(code: str, path: str, message: str, fix: str) -> dict:
    return {"code": code, "severity": "P1", "path": path, "message": message, "fix": fix}


def nonempty(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def string_list(value) -> bool:
    return isinstance(value, list) and all(isinstance(x, str) and x.strip() for x in value)


def load_target_ids(root: Path, layer: str) -> set[str] | None:
    candidates = {
        "PRD_INDEX": ("EXECUTION/PRD_INDEX.json", "statements", "statement_id"),
        "ACCEPTANCE": ("EXECUTION/ACCEPTANCE.json", "gates", "gate_id"),
        "TASKS": ("EXECUTION/TASKS.json", "tasks", "task_id"),
    }
    if layer not in candidates:
        return None
    rel, key, id_key = candidates[layer]
    path = root / rel
    if not path.is_file():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    rows = doc.get(key) if isinstance(doc, dict) else doc
    if not isinstance(rows, list):
        return None
    return {str(x.get(id_key)) for x in rows if isinstance(x, dict) and x.get(id_key)}


def validate(root: Path, doc: dict) -> dict:
    findings: list[dict] = []
    if doc.get("_template") is True:
        return {"schema_version": "1.0", "kind": "TRACE_CROSSWALK", "result": "NOT_APPLICABLE",
                "findings": [], "limitations": ["Template crosswalk is unfilled; this is not a pass."]}
    if not nonempty(doc.get("source_system")):
        findings.append(finding("CROSSWALK_SOURCE_MISSING", "source_system",
                                "source_system is empty", "Name the imported package/source."))
    rows = doc.get("rows")
    if not isinstance(rows, list) or not rows:
        findings.append(finding("CROSSWALK_ROWS_MISSING", "rows",
                                "rows must be a non-empty list", "Map every source layer or mark NOT_APPLICABLE."))
        rows = []
    seen = set()
    counts = {k: 0 for k in STATUSES}
    for i, row in enumerate(rows):
        p = f"rows[{i}]"
        if not isinstance(row, dict):
            findings.append(finding("CROSSWALK_ROW_NOT_OBJECT", p, "row must be an object", "Use one row per mapping."))
            continue
        source_layer = row.get("source_layer")
        target_layer = row.get("target_layer")
        if source_layer not in SOURCE_LAYERS:
            findings.append(finding("CROSSWALK_SOURCE_LAYER_INVALID", p, f"invalid source_layer {source_layer!r}",
                                    f"Use one of {sorted(SOURCE_LAYERS)}."))
        if target_layer not in TARGET_LAYERS:
            findings.append(finding("CROSSWALK_TARGET_LAYER_INVALID", p, f"invalid target_layer {target_layer!r}",
                                    f"Use one of {sorted(TARGET_LAYERS)}."))
        source_ids = row.get("source_ids")
        target_ids = row.get("target_ids", [])
        if not string_list(source_ids) or not source_ids:
            findings.append(finding("CROSSWALK_SOURCE_IDS_MISSING", p, "source_ids must be a non-empty string list",
                                    "Name the exact source IDs."))
            source_ids = []
        if not isinstance(target_ids, list) or not string_list(target_ids):
            findings.append(finding("CROSSWALK_TARGET_IDS_INVALID", p, "target_ids must be a string list",
                                    "Use [] only for UNMAPPED rows."))
            target_ids = []
        status = row.get("status")
        if status not in STATUSES:
            findings.append(finding("CROSSWALK_STATUS_INVALID", p, f"invalid status {status!r}",
                                    f"Use one of {sorted(STATUSES)}."))
            continue
        counts[status] += 1
        if status in {"MAPPED", "PARTIAL"} and not target_ids:
            findings.append(finding("CROSSWALK_TARGET_IDS_EMPTY", p, f"{status} needs target_ids",
                                    "Name the target IDs or use UNMAPPED."))
        if status in {"MAPPED", "PARTIAL"} and not (isinstance(row.get("evidence_refs"), list) and row["evidence_refs"]):
            findings.append(finding("CROSSWALK_EVIDENCE_MISSING", p, f"{status} needs evidence_refs",
                                    "Attach the mapping/review evidence."))
        if status in {"PARTIAL", "UNMAPPED"}:
            if not nonempty(row.get("reason")):
                findings.append(finding("CROSSWALK_REASON_MISSING", p, f"{status} needs reason",
                                        "State what is missing or why it is unmapped."))
            if not nonempty(row.get("owner")):
                findings.append(finding("CROSSWALK_OWNER_MISSING", p, f"{status} needs owner",
                                        "Name the person/task that resolves or accepts the gap."))
        if status == "NEW":
            if not nonempty(row.get("reason")) or not nonempty(row.get("source_of_truth")):
                findings.append(finding("CROSSWALK_NEW_SOURCE_MISSING", p, "NEW needs reason and source_of_truth",
                                        "Record why this target has no imported source."))
        for sid in source_ids:
            key = (source_layer, sid, target_layer, status)
            if key in seen:
                findings.append(finding("CROSSWALK_DUPLICATE", p, f"duplicate mapping {key}",
                                        "Keep one row per source/target/status."))
            seen.add(key)
        known = load_target_ids(root, target_layer) if target_layer else None
        if known is not None and status != "NEW":
            for tid in target_ids:
                if tid not in known:
                    findings.append(finding("CROSSWALK_TARGET_UNKNOWN", p,
                                            f"target {tid!r} is not in {target_layer}",
                                            "Fix the target ID or mark the row NEW with a source of truth."))
    summary = doc.get("summary")
    if summary is not None:
        if not isinstance(summary, dict):
            findings.append(finding("CROSSWALK_SUMMARY_INVALID", "summary", "summary must be an object",
                                    "Use counts per status."))
        else:
            for key, count in counts.items():
                if summary.get(key, count) != count:
                    findings.append(finding("CROSSWALK_SUMMARY_MISMATCH", "summary",
                                            f"summary[{key}]={summary.get(key)!r} != {count}",
                                            "Recompute the summary from rows."))
    return {"schema_version": "1.0", "kind": "TRACE_CROSSWALK",
            "result": "PASS" if not findings else "FAIL",
            "evidence_level": "STATIC", "audit_class": "LINT_ONLY",
            "counts": counts, "findings": findings,
            "limitations": ["Checks mapping structure and known target IDs; does not prove the mapping is semantically correct."]}


def load_ledger(root: Path) -> tuple[dict | None, dict | None]:
    path = root / LEDGER
    if not path.exists():
        return None, {"schema_version": "1.0", "kind": "TRACE_CROSSWALK", "result": "NOT_APPLICABLE",
                      "findings": [], "limitations": ["No TRACE_CROSSWALK.json; no imported plan is mapped."]}
    if path.is_symlink():
        return None, {"schema_version": "1.0", "kind": "TRACE_CROSSWALK", "result": "FAIL",
                      "findings": [finding("CROSSWALK_SYMLINK", LEDGER, "ledger is a symlink", "Use a regular file.")]}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return None, {"schema_version": "1.0", "kind": "TRACE_CROSSWALK", "result": "FAIL",
                      "findings": [finding("CROSSWALK_JSON_INVALID", LEDGER, f"invalid JSON: {exc}", "Fix the JSON.")]}
    if not isinstance(doc, dict):
        return None, {"schema_version": "1.0", "kind": "TRACE_CROSSWALK", "result": "FAIL",
                      "findings": [finding("CROSSWALK_NOT_OBJECT", LEDGER, "ledger must be an object", "Use an object.")]}
    return doc, None


def self_test() -> int:
    checks = 0
    with tempfile.TemporaryDirectory(prefix="crosswalk-") as td:
        root = Path(td)
        (root / "EXECUTION").mkdir()
        (root / "EXECUTION/PRD_INDEX.json").write_text(json.dumps({"statements": [
            {"statement_id": "S1"}, {"statement_id": "S2"}]}), encoding="utf-8")
        (root / "EXECUTION/ACCEPTANCE.json").write_text(json.dumps({"gates": [
            {"gate_id": "A1"}]}), encoding="utf-8")
        good = {"schema_version": "1.0", "_template": False, "source_system": "TRADEOS_1.5.7",
                "rows": [
                    {"source_layer": "REQUIREMENT", "source_ids": ["FIN-01"],
                     "target_layer": "PRD_INDEX", "target_ids": ["S1"], "status": "MAPPED",
                     "evidence_refs": ["docs/trace.md"]},
                    {"source_layer": "CASE", "source_ids": ["B-01-01"],
                     "target_layer": "ACCEPTANCE", "target_ids": ["A1"], "status": "MAPPED",
                     "evidence_refs": ["docs/trace.md"]},
                    {"source_layer": "DESIGN", "source_ids": ["A16"],
                     "target_layer": "DESIGN_CONFORMANCE", "target_ids": [], "status": "UNMAPPED",
                     "reason": "no zone ledger in imported package", "owner": "T04"},
                ], "summary": {"MAPPED": 2, "PARTIAL": 0, "NEW": 0, "UNMAPPED": 1, "NOT_APPLICABLE": 0}}
        out = validate(root, good)
        checks += 1
        if out["result"] != "PASS":
            print("SELF_TEST FAIL valid", json.dumps(out, ensure_ascii=False))
            return 1

        def expect_fail(label, mutate):
            nonlocal checks
            checks += 1
            import copy
            bad = copy.deepcopy(good)
            mutate(bad)
            got = validate(root, bad)
            if got["result"] != "FAIL":
                print("SELF_TEST FAIL", label, json.dumps(got, ensure_ascii=False))
                return False
            return True

        ok = True
        ok &= expect_fail("unknown target", lambda x: x["rows"][0].__setitem__("target_ids", ["NOPE"]))
        ok &= expect_fail("mapped no evidence", lambda x: x["rows"][0].pop("evidence_refs"))
        ok &= expect_fail("unmapped no owner", lambda x: x["rows"][2].pop("owner"))
        ok &= expect_fail("summary mismatch", lambda x: x["summary"].__setitem__("MAPPED", 9))
        ok &= expect_fail("new no source", lambda x: x["rows"].append({
            "source_layer": "TASK", "source_ids": [], "target_layer": "TASKS",
            "target_ids": ["T1"], "status": "NEW", "reason": "x"}))
        if not ok:
            return 1
    print(f"SELF_TEST PASS {checks}/{checks}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", nargs="?", choices=["validate"], default="validate")
    ap.add_argument("--root", default=".")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    root = Path(args.root).resolve()
    doc, early = load_ledger(root)
    out = early if doc is None else validate(root, doc)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("result") in {"PASS", "NOT_APPLICABLE"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
