#!/usr/bin/env python3
"""Validate independent, two-stage Task review receipts.

Absorbed from Superpowers' subagent-driven development: a fresh reviewer for
spec compliance, then a second independent reviewer for code quality, both on
the same frozen candidate. This is an optional execution-layer check; it is not
a package gate. The same validator is imported by onepack.py so `run task-done`
and `run close` consume one review implementation.

Usage:
  python3 -I checks/review_check.py verify --root .
  python3 -I checks/review_check.py verify --root . --strict
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def load_records_checked(root: Path) -> tuple[list[dict], list[str]]:
    path = Path(root) / "EXECUTION/REVIEW_RECEIPTS.json"
    if not path.is_file():
        return [], []
    doc = load(path, None)
    if not isinstance(doc, dict):
        return [], ["EXECUTION/REVIEW_RECEIPTS.json is not an object"]
    records = doc.get("tasks") if "tasks" in doc else doc.get("records")
    if records is None:
        return [], []
    if not isinstance(records, list):
        return [], ["EXECUTION/REVIEW_RECEIPTS.json: tasks/records is not a list"]
    rows = [r for r in records if isinstance(r, dict)]
    errors = [] if len(rows) == len(records) else [
        "EXECUTION/REVIEW_RECEIPTS.json: tasks/records contains non-object entries"]
    return rows, errors


def load_records(root: Path) -> list[dict]:
    return load_records_checked(root)[0]


def load_tasks(root: Path) -> dict:
    tasks_doc = load(Path(root) / "EXECUTION/TASKS.json", {}) or {}
    return {t.get("task_id"): t for t in (tasks_doc.get("tasks") or []) if isinstance(t, dict)}



def load_plan_tasks(root: Path) -> dict:
    """Prefer the compiled plan; fall back to the execution ledger."""
    effective = load(Path(root) / "construction/effective-plan.json", {}) or {}
    rows = effective.get("tasks") if isinstance(effective, dict) else None
    if not isinstance(rows, list) or not rows:
        rows = (load(Path(root) / "EXECUTION/TASKS.json", {}) or {}).get("tasks") or []
    return {str(t.get("task_id")): t for t in rows if isinstance(t, dict) and t.get("task_id")}


def build_case_matrix(root: Path) -> dict:
    """Derive case status from TDD/evidence records; never trust a review claim."""
    tasks = load_plan_tasks(root)
    ev = load(Path(root) / "EXECUTION/EVIDENCE_INDEX.json", {}) or {}
    records = [r for r in (ev.get("records") or []) if isinstance(r, dict)]
    by_case: dict[str, list[dict]] = {}
    for rec in records:
        cid = str(rec.get("case_id") or rec.get("gate_id") or "")
        if cid:
            by_case.setdefault(cid, []).append(rec)
    matrix = {}
    for tid, task in tasks.items():
        rows = []
        for cid in [str(x) for x in (task.get("tdd_cases") or []) if str(x)]:
            recs = by_case.get(cid, [])
            tdd = [r for r in recs if str(r.get("kind") or "").upper() == "TDD"]
            passed = [r for r in tdd
                      if str(r.get("result") or "").upper() == "PASS"
                      and isinstance(r.get("green"), dict) and r.get("green")]
            red = [r for r in tdd if isinstance(r.get("red"), dict) and r.get("red")]
            green = [r for r in tdd if isinstance(r.get("green"), dict) and r.get("green")]
            if passed and (green or not tdd):
                status = "PASS"
            elif green:
                status = "GREEN"
            elif red:
                status = "RED_ONLY"
            else:
                status = "MISSING"
            rows.append({"case_id": cid, "status": status,
                         "evidence": [str(r.get("evidence_id")) for r in recs]})
        matrix[tid] = rows
    return matrix


def validate_records(records: list[dict], task_by_id: dict | None = None,
                     strict: bool = False, matrix: dict | None = None,
                     max_rounds: int = 2) -> tuple[list[str], list[str]]:
    """Return (errors, warnings) for review receipt records."""
    task_by_id = task_by_id if isinstance(task_by_id, dict) else {}
    errors: list[str] = []
    warnings: list[str] = []
    for rec in records:
        tid = rec.get("task_id") or "<task>"
        candidate = rec.get("candidate_tree")
        reviews = [r for r in (rec.get("reviews") or rec.get("receipts") or []) if isinstance(r, dict)]
        if not tid or not candidate:
            errors.append(f"{tid}: missing task_id/candidate_tree")
        if not reviews:
            errors.append(f"{tid}: no review receipts")
            continue
        stages = {str(r.get("stage") or "").upper() for r in reviews}
        for required in ("SPEC_COMPLIANCE", "CODE_QUALITY"):
            if required not in stages:
                (errors if strict else warnings).append(f"{tid}: missing {required} review")
        contexts = [str(r.get("context_id") or "") for r in reviews]
        runs = [str(r.get("run_id") or "") for r in reviews]
        if len(set(contexts)) < len(contexts) or len(set(runs)) < len(runs):
            errors.append(f"{tid}: reviewers share context_id/run_id")
        ids = [str(r.get("review_id") or "") for r in reviews]
        if len(set(ids)) < len(ids):
            errors.append(f"{tid}: duplicate review_id")
        for review in reviews:
            rid = review.get("review_id") or "<review>"
            if not review.get("context_id") or not review.get("run_id"):
                errors.append(f"{tid}/{rid}: missing context_id/run_id")
            if str(review.get("verdict") or "").upper() != "PASS":
                errors.append(f"{tid}/{rid}: verdict={review.get('verdict')!r}")
            rc = review.get("candidate_tree")
            if candidate and rc and rc != candidate:
                errors.append(f"{tid}/{rid}: review candidate != task candidate")
            task = task_by_id.get(tid) or {}
            known_cases = {str(x) for x in (task.get("tdd_cases") or []) if str(x)}
            known_cases |= {str(x) for x in (task.get("acceptance_ids") or []) if str(x)}
            claimed = review.get("cases")
            claimed_ids = []
            if isinstance(claimed, dict):
                claimed_ids = [str(k) for k in claimed]
            elif isinstance(claimed, list):
                for item in claimed:
                    cid = item.get("case_id") if isinstance(item, dict) else item
                    if cid:
                        claimed_ids.append(str(cid))
            for cid in claimed_ids:
                if known_cases and cid not in known_cases:
                    errors.append(f"{tid}/{rid}: review claims unknown case {cid}")
            if len(set(claimed_ids)) < len(claimed_ids):
                errors.append(f"{tid}/{rid}: duplicate review case claim")
            for finding in review.get("findings") or []:
                if not isinstance(finding, dict):
                    continue
                if matrix is not None:
                    cid = str(finding.get("case_id") or "")
                    gap = str(finding.get("gap_type") or "").upper()
                    if not cid:
                        errors.append(f"{tid}/{rid}: finding without case_id")
                    elif known_cases and cid not in known_cases:
                        errors.append(f"{tid}/{rid}: finding unknown case {cid}")
                    if gap not in {"DESIGN", "IMPL", "EVIDENCE", "SPEC"}:
                        errors.append(f"{tid}/{rid}: finding gap_type={gap!r}")
                if str(finding.get("severity") or "").upper() in {"CRITICAL", "BLOCKER"} \
                        and str(finding.get("status") or "OPEN").upper() != "CLOSED":
                    errors.append(f"{tid}/{rid}: unresolved {finding.get('severity')} finding")
        if matrix is not None:
            rows = matrix.get(tid) or []
            for row in rows:
                if str(row.get("status")) != "PASS" and strict:
                    errors.append(f"{tid}/{row.get('case_id')}: REVIEW_CASE_GAP: {row.get('status')}")
            try:
                round_no = int(rec.get("round") or 0)
            except Exception:
                round_no = 0
            if not round_no:
                round_no = max([int(r.get("round") or 0) for r in reviews] or [0])
            new_p0 = (rec.get("new_p0") is True or any(
                (isinstance(f, dict) and f.get("new") is True
                 and str(f.get("severity") or "").upper() == "P0"
                 and str(f.get("status") or "OPEN").upper() != "CLOSED")
                for r in reviews for f in (r.get("findings") or [])))
            if round_no > max_rounds and not new_p0:
                errors.append(f"{tid}: REVIEW_ROUNDS_EXCEEDED: round={round_no} max={max_rounds}")
            if new_p0 and any(row.get("status") != "PASS" for row in rows):
                warnings.append(f"{tid}: new P0 permits an extra review round")
        task = task_by_id.get(tid)
        if (task and task.get("candidate_tree") and review.get("reviewer_tree")
                and str(review.get("reviewer_tree")) != str(task.get("candidate_tree"))):
            errors.append(f"{tid}/{rid}: reviewer checkout tree != task candidate tree")
        if (task and task.get("candidate_tree")
                and str(review.get("source") or "") == "TASK_RUN_AB_REVIEW"
                and not review.get("reviewer_tree")):
            errors.append(f"{tid}/{rid}: TASK_RUN_AB_REVIEW lacks reviewer_tree")
        if task and task.get("candidate_tree") and candidate and task.get("candidate_tree") != candidate:
            errors.append(f"{tid}: review candidate != TASKS candidate_tree")
    return errors, warnings


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["verify"])
    ap.add_argument("--root", default=".")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--matrix", action="store_true")
    ap.add_argument("--max-rounds", type=int, default=2)
    args = ap.parse_args()
    root = Path(args.root).resolve()
    records, file_errors = load_records_checked(root)
    matrix = build_case_matrix(root) if args.matrix else None
    errors, warnings = validate_records(records, load_plan_tasks(root), args.strict,
                                        matrix=matrix, max_rounds=args.max_rounds)
    errors = file_errors + errors
    result = "FAIL" if errors else ("NOT_RUN" if not records else ("WARN" if warnings else "PASS"))
    out = {
        "schema_version": "1.0", "kind": "REVIEW_CHECK",
        "evidence_level": "STATIC", "audit_class": "LINT_ONLY",
        "gate_eligible": False, "can_close_task": False, "can_close_start": False, "can_close_release": False,
        "records": len(records), "result": result, "errors": errors, "warnings": warnings,
        "matrix": matrix,
        "limitations": ["Checks receipt shape/independence claims, not reviewer identity or real independence."],
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if result != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
