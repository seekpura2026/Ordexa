#!/usr/bin/env python3
"""Convergence check: compare package claims with execution evidence.

Absorbed from Spec Kit's `converge` and GSD's Verify step. This is an
execution-layer check, not a package gate: a freshly built package is expected
to report GAPS_FOUND because acceptance is NOT_RUN. The same collector is
imported by onepack.py so `run close` derives from one convergence view.

Usage:
  python3 -I checks/verify_work.py --root .                  # current START
  python3 -I checks/verify_work.py --root . --scope all      # whole system
  python3 -I checks/verify_work.py --root . --write          # write CONVERGENCE.json
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path


def load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def as_list(value):
    return value if isinstance(value, list) else []


def artifact_names(value) -> set[str]:
    """Normalize legacy name lists and host artifact rows (dict paths)."""
    out: set[str] = set()
    if isinstance(value, dict):
        values = list(value.keys())
    elif isinstance(value, list):
        values = value
    else:
        values = []
    for item in values:
        if isinstance(item, dict):
            item = item.get("path")
        if not isinstance(item, str) or not item.strip():
            continue
        out.add(item)
        out.add(Path(item).name)
        out.add(Path(item).stem)
    return out


def collect(root: Path, scope: str = "current") -> dict:
    """Return the convergence document for the requested scope."""
    root = Path(root).resolve()
    coverage_doc = load(root / "EXECUTION/COVERAGE.json", {}) or {}
    acceptance_doc = load(root / "EXECUTION/ACCEPTANCE.json", {}) or {}
    tasks_doc = load(root / "EXECUTION/TASKS.json", {}) or {}
    starts_doc = load(root / "EXECUTION/STARTS.json", {}) or {}
    evidence_doc = load(root / "EXECUTION/EVIDENCE_INDEX.json", {}) or {}
    state = load(root / "state/STATE.json", {}) or {}
    effective = load(root / "construction/effective-plan.json", {}) or {}

    coverage = [r for r in as_list(coverage_doc.get("requirements")) if isinstance(r, dict)]
    gates = [g for g in as_list(acceptance_doc.get("gates")) if isinstance(g, dict)]
    tasks = [t for t in as_list(tasks_doc.get("tasks")) if isinstance(t, dict)]
    if not tasks:
        tasks = [t for t in as_list(effective.get("tasks")) if isinstance(t, dict)]
    starts = [s for s in as_list(starts_doc.get("starts")) if isinstance(s, dict)]
    if not starts:
        starts = [s for s in as_list(effective.get("starts")) if isinstance(s, dict)]
    evidence = [r for r in as_list(evidence_doc.get("records")) if isinstance(r, dict)]

    task_by_id = {t.get("task_id"): t for t in tasks}
    start_by_id = {s.get("start_id"): s for s in starts}
    gate_by_id = {g.get("gate_id"): g for g in gates}
    evidence_by_id = {e.get("evidence_id"): e for e in evidence}

    current = state.get("current_start")
    missing = []
    if scope == "current" and current:
        if str(current) not in start_by_id:
            missing.append(
                f"state.current_start={current!r} is not a known START; "
                "the current scope cannot be evaluated")
            scope_starts = set()
        else:
            scope_starts = {str(current)}
    else:
        scope_starts = set(start_by_id)
    if not coverage:
        missing.append("EXECUTION/COVERAGE.json:requirements")
    if not gates:
        missing.append("EXECUTION/ACCEPTANCE.json:gates")
    if not tasks:
        missing.append("EXECUTION/TASKS.json:tasks")
    if not starts:
        missing.append("EXECUTION/STARTS.json:starts")

    def task_in_scope(task_id):
        task = task_by_id.get(task_id)
        return bool(task and task.get("start_id") in scope_starts)

    gaps = []

    def add(code, message, source, task_id=None, start_id=None, fix=""):
        gaps.append({
            "gap_id": f"GAP-{len(gaps) + 1:03d}", "code": code, "message": message,
            "source": source, "task_id": task_id, "start_id": start_id,
            "fix": fix or "Close the gap, produce fresh evidence, and re-run verify_work.",
        })

    for row in coverage:
        sid = row.get("source_id") or row.get("statement_id")
        tid = row.get("task_id")
        start = row.get("start_id") or (task_by_id.get(tid) or {}).get("start_id")
        if scope == "current" and start not in scope_starts:
            continue
        if str(row.get("coverage") or "").upper() != "COVERED":
            add("COVERAGE_NOT_COVERED", f"{sid}: coverage={row.get('coverage')!r}",
                f"coverage:{sid}", tid, start, "Bind a passing evidence record and mark COVERED.")
        eid = row.get("evidence_id")
        if not eid:
            add("COVERAGE_NO_EVIDENCE", f"{sid}: no evidence_id", f"coverage:{sid}", tid, start)
        elif eid not in evidence_by_id:
            add("COVERAGE_EVIDENCE_MISSING", f"{sid}: evidence {eid!r} not in EVIDENCE_INDEX",
                f"coverage:{sid}", tid, start)
        else:
            ev = evidence_by_id[eid]
            if str(ev.get("result") or "").upper() != "PASS":
                add("COVERAGE_EVIDENCE_NOT_PASS", f"{sid}: evidence {eid} result={ev.get('result')!r}",
                    f"coverage:{sid}", tid, start)
            if ev.get("task_id") and ev.get("task_id") != tid:
                add("COVERAGE_EVIDENCE_TASK_MISMATCH", f"{sid}: evidence {eid} belongs to {ev.get('task_id')}",
                    f"coverage:{sid}", tid, start)
            if ev.get("case_id") and row.get("case_ids") and ev.get("case_id") not in row.get("case_ids"):
                add("COVERAGE_EVIDENCE_CASE_MISMATCH", f"{sid}: evidence {eid} case {ev.get('case_id')}",
                    f"coverage:{sid}", tid, start)

    for gate in gates:
        gid = gate.get("gate_id")
        tids = as_list(gate.get("task_ids"))
        if scope == "current" and tids and not any(task_in_scope(t) for t in tids):
            continue
        if str(gate.get("status") or "").upper() != "PASS":
            add("ACCEPTANCE_NOT_PASS", f"{gid}: status={gate.get('status')!r}",
                f"acceptance:{gid}", (tids[0] if tids else None), None,
                "Run the gate and record PASS with required artifacts.")
        else:
            eid = gate.get("evidence_id")
            bound = evidence_by_id.get(eid) if eid else None
            if bound is None:
                bound = next((e for e in evidence if e.get("case_id") == gid or e.get("gate_id") == gid), None)
            if bound is None:
                add("ACCEPTANCE_NO_EVIDENCE", f"{gid}: PASS without resolvable evidence",
                    f"acceptance:{gid}", (tids[0] if tids else None), None,
                    "Bind a real evidence_id with artifacts/oracle readback.")
            elif str(gate.get("layer") or "").upper() == "START_INTEGRATION":
                case = str(bound.get("case_id") or bound.get("gate_id") or "")
                if case and case != gid:
                    add("ACCEPTANCE_EVIDENCE_CASE_MISMATCH",
                        f"{gid}: evidence {bound.get('evidence_id')} case={case}",
                        f"acceptance:{gid}", (tids[0] if tids else None), None,
                        "Use the integration case's own evidence, not a Task unit record.")
                required = [str(x) for x in (gate.get("required_artifacts") or [])]
                artifacts = bound.get("artifacts")
                names = artifact_names(artifacts)
                missing_artifacts = [x for x in required if x not in names]
                if missing_artifacts:
                    add("ACCEPTANCE_EVIDENCE_ARTIFACT_MISSING",
                        f"{gid}: evidence missing artifacts {missing_artifacts[:6]}",
                        f"acceptance:{gid}", (tids[0] if tids else None), None,
                        "Record the gate's required artifacts.")

    for task in tasks:
        tid = task.get("task_id")
        if task.get("start_id") not in scope_starts:
            continue
        status = str(task.get("status") or "").upper()
        if status not in {"DONE", "COMMITTED"}:
            add("TASK_NOT_DONE", f"{tid}: status={status or 'EMPTY'}",
                f"task:{tid}", tid, task.get("start_id"))
        for aid in as_list(task.get("acceptance_ids")):
            if aid not in gate_by_id:
                add("TASK_ACCEPTANCE_MISSING", f"{tid}: acceptance {aid} not found",
                    f"task:{tid}", tid, task.get("start_id"))

    for start in starts:
        sid = start.get("start_id")
        if sid not in scope_starts:
            continue
        status = str(start.get("start_status") or start.get("status") or "").upper()
        if status not in {"CLOSED_DONE"}:
            add("START_NOT_CLOSED", f"{sid}: status={status or 'EMPTY'}",
                f"start:{sid}", None, sid, "Close the START with integration evidence.")

    if missing:
        result = "NOT_VERIFIED"
    elif gaps:
        result = "GAPS_FOUND"
    else:
        result = "CONVERGED"
    suggested = []
    for i, gap in enumerate(gaps, 1):
        suggested.append({
            "suggested_task_id": f"CONV-{i:03d}",
            "title": gap["fix"],
            "source_gap": gap["gap_id"],
            "reason": gap["message"],
            "task_id": gap.get("task_id"),
            "start_id": gap.get("start_id"),
        })
    return {
        "schema_version": "1.0", "kind": "VERIFY_WORK",
        "evidence_level": "STATIC", "audit_class": "LINT_ONLY",
        "gate_eligible": False, "can_close_task": False, "can_close_start": False, "can_close_release": False,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "scope": scope, "scope_starts": sorted(scope_starts),
        "result": result,
        "summary": {
            "coverage": len(coverage), "acceptance": len(gates),
            "tasks": len(tasks), "starts": len(starts), "evidence": len(evidence),
            "gaps": len(gaps), "missing_sources": missing,
        },
        "gaps": gaps, "suggested_tasks": suggested, "missing_sources": missing,
        "limitations": ["Static file check; it does not run tests, query a DB, or prove business correctness."],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--scope", choices=["current", "all"], default="current")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    out = collect(root, args.scope)
    if args.write:
        p = root / "EXECUTION/CONVERGENCE.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["result"] == "CONVERGED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
