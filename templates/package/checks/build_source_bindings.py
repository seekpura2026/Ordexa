#!/usr/bin/env python3
"""Validate DUAL-source trace bindings between PRD and TECH_DESIGN.

A DUAL package has two truth sources. A binding is a reviewed statement that
one source's clause is the contract, derivation, verification or engineering
decision for a clause in the other. Bindings are inputs, not generated text:
this module proves they are complete, unambiguous and point at real clauses.

Input:  construction/SOURCE_BINDINGS.json
Output: EXECUTION/SOURCE_BINDINGS.json (materialized by build_onepack)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_source_index  # noqa: E402

INPUT_REL = "construction/SOURCE_BINDINGS.json"
OUTPUT_REL = "EXECUTION/SOURCE_BINDINGS.json"
SCHEMA_VERSION = "1.0"
BINDING_TYPES = {"CONTRACT", "DERIVED", "VERIFICATION", "ENGINEERING_DECISION"}


def load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def build(root: Path, mode: str, prd_statements: list, td_statements: list,
          required: bool | None = None) -> dict:
    mode = str(mode or "").upper()
    if required is None:
        # Bindings are required exactly when both truth sources are present,
        # independent of DUAL vs MULTI_SOURCE. build_plan uses the same rule.
        required = bool(prd_statements) and bool(td_statements)
    doc = load(root / INPUT_REL)
    registry = load(root / "EXECUTION/SOURCE_REGISTRY.json", {}) or {}
    conflict_status = {
        str(row.get("conflict_id")): str(row.get("status") or "").upper()
        for row in (registry.get("conflicts") or []) if isinstance(row, dict)
    }
    if not required:
        if doc is not None:
            return {"schema_version": SCHEMA_VERSION, "mode": mode, "bindings": [],
                    "status": "OUT_OF_SCOPE",
                    "input_errors": [f"SOURCE_BINDINGS_OUT_OF_SCOPE: {INPUT_REL} exists "
                                     f"but no PRD+TECH_DESIGN pair requires it"]}
        return {"schema_version": SCHEMA_VERSION, "mode": mode, "bindings": [],
                "status": "NOT_REQUIRED"}
    if not isinstance(doc, dict):
        return {"schema_version": SCHEMA_VERSION, "mode": mode, "bindings": [],
                "status": "MISSING",
                "input_errors": [f"SOURCE_BINDINGS_MISSING: {INPUT_REL}"]}
    errors: list[str] = []
    review = doc.get("review") if isinstance(doc.get("review"), dict) else {}
    if str(review.get("verdict") or "").upper() not in {"PASS", "PASS_WITH_LIMITATIONS"}:
        errors.append("SOURCE_BINDINGS_REVIEW_PENDING: no PASS review")
    if not str(review.get("reviewer") or "").strip():
        errors.append("SOURCE_BINDINGS_REVIEWER_MISSING: review.reviewer")
    prd_ids = {str(s.get("statement_id")) for s in prd_statements if isinstance(s, dict)}
    td_ids = {str(s.get("statement_id")) for s in td_statements if isinstance(s, dict)}
    rows = doc.get("bindings")
    if not isinstance(rows, list) or not rows:
        errors.append("SOURCE_BINDINGS_EMPTY: bindings must be a non-empty list")
        rows = []
    normalized = []
    seen = set()
    bound_prd, bound_td = set(), set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            errors.append(f"SOURCE_BINDING_INVALID: row {index} is not an object")
            continue
        bid = str(row.get("binding_id") or "")
        prd_id = str(row.get("prd_statement_id") or "")
        td_id = str(row.get("tech_design_statement_id") or "")
        btype = str(row.get("binding_type") or "").upper()
        if not bid or bid in seen:
            errors.append(f"SOURCE_BINDING_ID: {bid or f'row {index}'}")
        seen.add(bid)
        if btype not in BINDING_TYPES:
            errors.append(f"SOURCE_BINDING_TYPE: {bid}:{btype}")
        if prd_id not in prd_ids:
            errors.append(f"SOURCE_BINDING_UNKNOWN_PRD: {bid}:{prd_id}")
        if td_id not in td_ids:
            errors.append(f"SOURCE_BINDING_UNKNOWN_TECH_DESIGN: {bid}:{td_id}")
        for key in ("rationale", "reviewer", "xref"):
            if not str(row.get(key) or "").strip():
                errors.append(f"SOURCE_BINDING_FIELD: {bid}:{key}")
        conflict = row.get("conflict_ref")
        if conflict not in (None, ""):
            status = conflict_status.get(str(conflict), "")
            if status != "RESOLVED":
                errors.append(f"SOURCE_BINDING_CONFLICT_OPEN: {bid}:{conflict}:{status or 'UNKNOWN'}")
        if prd_id in prd_ids and td_id in td_ids:
            bound_prd.add(prd_id)
            bound_td.add(td_id)
        normalized.append({
            "binding_id": bid,
            "prd_statement_id": prd_id,
            "tech_design_statement_id": td_id,
            "binding_type": btype,
            "rationale": str(row.get("rationale") or ""),
            "reviewer": str(row.get("reviewer") or ""),
            "xref": str(row.get("xref") or ""),
            "conflict_ref": None,
        })
    for st in prd_statements:
        if str(st.get("class") or "").upper() == "MUST" and str(st.get("statement_id")) not in bound_prd:
            errors.append(f"SOURCE_BINDING_UNBOUND_PRD: {st.get('statement_id')}")
    for st in td_statements:
        if str(st.get("class") or "").upper() == "MUST" and str(st.get("statement_id")) not in bound_td:
            errors.append(f"SOURCE_BINDING_UNBOUND_TECH_DESIGN: {st.get('statement_id')}")
    out = {"schema_version": SCHEMA_VERSION, "mode": mode,
           "status": "PASS" if not errors else "FAIL",
           "review": {"verdict": str(review.get("verdict") or "").upper(),
                      "reviewer": str(review.get("reviewer") or "")},
           "bindings": normalized,
           "counts": {"bindings": len(normalized), "prd_bound": len(bound_prd),
                      "tech_design_bound": len(bound_td)}}
    if errors:
        out["input_errors"] = errors
    return out


def _ledger(root: Path, kind: str, rel: str) -> dict:
    folder = root / "EXECUTION/SOURCE_INDEX"
    if folder.is_dir():
        for path in sorted(folder.glob("*.json")):
            doc = load(path)
            if isinstance(doc, dict) and str(doc.get("kind") or "PRD").upper() == kind:
                return build_source_index.plan_view(doc, kind)
    return load(root / rel, {}) or {}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--mode", default="DUAL")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--print-template", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    root = Path(args.root).resolve()
    prd = _ledger(root, "PRD", "EXECUTION/PRD_INDEX.json")
    td = _ledger(root, "TECH_DESIGN", "EXECUTION/TECH_DESIGN_INDEX.json")
    if args.print_template:
        rows = []
        prd_musts = [s for s in (prd.get("statements") or [])
                     if isinstance(s, dict) and str(s.get("class") or "").upper() == "MUST"]
        td_musts = [s for s in (td.get("statements") or [])
                    if isinstance(s, dict) and str(s.get("class") or "").upper() == "MUST"]
        index = 0
        for statement in prd_musts:
            index += 1
            rows.append({"binding_id": f"B-{index:03d}",
                         "prd_statement_id": str(statement.get("statement_id") or ""),
                         "tech_design_statement_id": "",
                         "binding_type": "CONTRACT",
                         "rationale": "<how the technical clause realizes the PRD clause>",
                         "reviewer": "<independent reviewer>",
                         "xref": "<contract/path>",
                         "conflict_ref": None})
        for statement in td_musts:
            index += 1
            rows.append({"binding_id": f"B-{index:03d}",
                         "prd_statement_id": "",
                         "tech_design_statement_id": str(statement.get("statement_id") or ""),
                         "binding_type": "ENGINEERING_DECISION",
                         "rationale": "<which PRD clause this technical MUST serves>",
                         "reviewer": "<independent reviewer>",
                         "xref": "<contract/path>",
                         "conflict_ref": None})
        print(json.dumps({"review": {"verdict": "PENDING", "reviewer": ""},
                          "bindings": rows}, ensure_ascii=False, indent=2))
        return 0
    required = bool(prd.get("statements")) and bool(td.get("statements"))
    doc = build(root, args.mode, prd.get("statements") or [], td.get("statements") or [],
                required=required)
    errors = list(doc.get("input_errors") or [])
    text = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
    out = root / OUTPUT_REL
    if args.check:
        same = out.is_file() and out.read_text(encoding="utf-8") == text
        print(json.dumps({"result": "ALIGNED" if same else "STALE", "errors": errors[:20]},
                         ensure_ascii=False, indent=2))
        return 0 if same and not errors else 1
    if args.write:
        if not errors and doc.get("status") != "NOT_REQUIRED":
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8")
        print(json.dumps({"result": "WRITTEN" if not errors else "FAIL",
                          "status": doc.get("status"), "errors": errors[:20]},
                         ensure_ascii=False, indent=2))
        return 0 if not errors else 1
    print(text, end="")
    return 0 if not errors else 1


def self_test() -> int:
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "construction").mkdir()
        prd = [{"statement_id": "REQ-1", "class": "MUST"}]
        tdesign = [{"statement_id": "REQ-2", "class": "MUST"}]
        missing = build(root, "DUAL", prd, tdesign)
        assert missing.get("input_errors"), missing
        (root / INPUT_REL).write_text(json.dumps({
            "review": {"verdict": "PASS", "reviewer": "independent-reviewer"},
            "bindings": [{"binding_id": "B-1", "prd_statement_id": "REQ-1",
                          "tech_design_statement_id": "REQ-2", "binding_type": "CONTRACT",
                          "rationale": "the storage contract realizes the clause",
                          "reviewer": "independent-reviewer", "xref": "PRD#L1 / TDD#L1",
                          "conflict_ref": None}]}), encoding="utf-8")
        good = build(root, "DUAL", prd, tdesign)
        assert not good.get("input_errors"), good.get("input_errors")
        assert good["counts"]["bindings"] == 1
        print("BUILD_SOURCE_BINDINGS SELF-TEST PASS")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
