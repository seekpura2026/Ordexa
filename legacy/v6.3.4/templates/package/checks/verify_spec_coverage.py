#!/usr/bin/env python3
"""Validate the spec-to-skill coverage ledger.

The ledger is not proof of runtime; it proves every spec mechanism has an
explicit home: CORE (machine-enforced package path), OPTIONAL (project/host
owned) or N/A. `--strict` rejects unresolved debt and is the release gate.

The gate checks the ledger's own integrity: ids are unique and complete
against the frozen source snapshot, the spec digest recomputes, every FULL
basis names a real regression step, and the published counts are pinned.

Usage:
  python3 -I checks/verify_spec_coverage.py
  python3 -I checks/verify_spec_coverage.py --strict
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

# Pinned release counts. A ledger change is a release decision: update these
# numbers in the same reviewed change that edits the ledger.
EXPECTED_COUNTS = {"CORE": 17, "OPTIONAL": 42, "N/A": 1}
EXPECTED_COVERAGE = {"FULL": 15, "PARTIAL": 2}
NA_APPROVERS = {"spec-owner", "skill-owner", "user"}
STEP_TOKEN = re.compile(r"[a-z][a-z0-9_-]*(?::[a-z0-9_-]+)+")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill-root", default="")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()
    root = Path(args.skill_root).resolve() if args.skill_root else Path(__file__).resolve().parents[3]
    current = root / "references/spec-coverage-current.json"
    ledger_path = current if current.is_file() else root / "references/spec-coverage.json"
    errors = []
    if not ledger_path.is_file():
        print(json.dumps({"result": "FAIL", "error": f"missing {ledger_path}"}, ensure_ascii=False, indent=2))
        return 1
    try:
        doc = json.loads(ledger_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"result": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2))
        return 1
    groups = doc.get("groups")
    if not isinstance(groups, list) or not groups:
        errors.append("groups[] is missing/empty")
        groups = []
    allowed = {"CORE", "OPTIONAL", "N/A"}
    counts = {"CORE": 0, "OPTIONAL": 0, "N/A": 0}
    ids: list[str] = []
    for i, g in enumerate(groups):
        if not isinstance(g, dict):
            errors.append(f"groups[{i}] is not an object")
            continue
        gid = str(g.get("id") or f"row-{i}")
        ids.append(gid)
        status = str(g.get("status") or "")
        if status not in allowed:
            errors.append(f"{gid}: invalid status {status!r}")
            continue
        counts[status] += 1
        if status == "N/A":
            if not g.get("reason") or not g.get("approved_by"):
                errors.append(f"{gid}: N/A without reason/approved_by")
            if str(g.get("approved_by") or "") not in NA_APPROVERS:
                errors.append(f"{gid}: N/A approver {g.get('approved_by')!r} is not an owner")
            ref = str(g.get("approval_ref") or "")
            if not ref:
                errors.append(f"{gid}: N/A without approval_ref")
            else:
                target = (root / ref).resolve()
                try:
                    target.relative_to(root)
                except ValueError:
                    errors.append(f"{gid}: approval_ref escapes the skill: {ref}")
                else:
                    if not target.is_file():
                        errors.append(f"{gid}: approval_ref does not exist: {ref}")
        else:
            for key in ("mechanism", "artifact", "owner"):
                if not g.get(key):
                    errors.append(f"{gid}: missing {key}")
        if status == "CORE":
            coverage = str(g.get("coverage") or "").upper()
            if coverage not in {"FULL", "PARTIAL"}:
                errors.append(f"{gid}: CORE without coverage FULL/PARTIAL")
            elif coverage == "FULL":
                if not g.get("basis"):
                    errors.append(f"{gid}: CORE/FULL without basis")
            elif coverage == "PARTIAL" and not (g.get("next") or g.get("boundary")):
                errors.append(f"{gid}: CORE/PARTIAL without next/boundary")
        elif status == "OPTIONAL" and not g.get("reason"):
            errors.append(f"{gid}: OPTIONAL without reason")
    if len(ids) != len(set(ids)):
        dupes = sorted({x for x in ids if ids.count(x) > 1})
        errors.append(f"duplicate group ids: {dupes[:6]}")

    # Completeness against the frozen source snapshot: a group may be
    # reclassified, never silently deleted.
    snapshot_rel = str(doc.get("source_snapshot") or "")
    if snapshot_rel:
        snapshot = root / snapshot_rel
        if not snapshot.is_file():
            errors.append(f"source_snapshot is missing: {snapshot_rel}")
        else:
            try:
                old = json.loads(snapshot.read_text(encoding="utf-8"))
                old_ids = [str(g.get("id")) for g in (old.get("groups") or [])
                           if isinstance(g, dict)]
                missing = sorted(set(old_ids) - set(ids))
                extra = sorted(set(ids) - set(old_ids))
                if missing:
                    errors.append(f"groups removed from the ledger: {missing[:6]}")
                if extra:
                    errors.append(f"groups added without a snapshot update: {extra[:6]}")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"source_snapshot unreadable: {exc}")

    # The spec digest must describe the spec on disk.
    spec_path = doc.get("spec_path")
    spec_sha = str(doc.get("spec_sha256") or "")
    if not spec_path:
        errors.append("spec_path is missing")
    else:
        target = (root / str(spec_path)).resolve()
        if not target.is_file():
            errors.append(f"spec_path does not exist: {spec_path}")
        else:
            actual = hashlib.sha256(target.read_bytes()).hexdigest()
            declared = spec_sha[len("sha256:"):] if spec_sha.startswith("sha256:") else spec_sha
            if not spec_sha:
                errors.append("spec_sha256 is missing")
            elif declared != actual:
                errors.append(f"spec_sha256 {spec_sha!r} != on-disk sha256:{actual}")

    # A FULL basis must name a real regression step, not a placeholder.
    steps: set[str] = set()
    steps_path = root / "templates/package/checks/expected_steps.json"
    if steps_path.is_file():
        try:
            steps = {str(s) for s in (json.loads(
                steps_path.read_text(encoding="utf-8")).get("steps") or [])}
        except Exception:
            steps = set()
    if not steps:
        errors.append("expected_steps.json is missing/empty; FULL basis cannot be checked")
    for g in groups:
        if not isinstance(g, dict):
            continue
        if str(g.get("status")) != "CORE" or str(g.get("coverage") or "").upper() != "FULL":
            continue
        gid = g.get("id")
        basis = str(g.get("basis") or "")
        named = [step for step in steps
                 if (":" in step or "-" in step) and len(step) >= 8 and step in basis]
        if not named:
            errors.append(f"{gid}: FULL basis names no real regression step")
        for token in STEP_TOKEN.findall(basis):
            if token not in steps:
                errors.append(f"{gid}: basis cites unknown step {token!r}")

    core_full = sum(1 for g in groups if isinstance(g, dict)
                    and g.get("status") == "CORE"
                    and str(g.get("coverage") or "").upper() == "FULL")
    core_partial = sum(1 for g in groups if isinstance(g, dict)
                       and g.get("status") == "CORE"
                       and str(g.get("coverage") or "").upper() == "PARTIAL")
    if counts != EXPECTED_COUNTS:
        errors.append(f"counts {counts} != pinned {EXPECTED_COUNTS}")
    if {"FULL": core_full, "PARTIAL": core_partial} != EXPECTED_COVERAGE:
        errors.append(f"coverage {core_full}/{core_partial} != pinned "
                      f"{EXPECTED_COVERAGE['FULL']}/{EXPECTED_COVERAGE['PARTIAL']}")
    if args.strict and any(g.get("status") not in allowed for g in groups if isinstance(g, dict)):
        errors.append("strict: unresolved LEGACY/DOC/MISSING status remains")
    result = "PASS" if not errors else "FAIL"
    print(json.dumps({
        "schema_version": "1.0", "kind": "SPEC_COVERAGE", "result": result,
        "ledger": ledger_path.relative_to(root).as_posix() if root in ledger_path.parents else str(ledger_path),
        "spec_sha256": doc.get("spec_sha256"), "route_rows": doc.get("route_rows"),
        "groups": len(groups), "counts": counts, "core_full": core_full,
        "core_partial": core_partial, "strict": args.strict, "errors": errors,
    }, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
