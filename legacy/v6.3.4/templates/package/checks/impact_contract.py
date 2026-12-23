#!/usr/bin/env python3
"""Build and validate the consumer-impact contract.

Business consumer candidates are not schedule descendants. A candidate is only
verified by a current-commit regression/fact; it must never be cleared by a
schedule successor or a free-text note.

Usage:
  python3 -I checks/impact_contract.py build --root . --write
  python3 -I checks/impact_contract.py validate --root .
  python3 -I checks/impact_contract.py --self-test
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

TASKS = "EXECUTION/TASKS.json"
LEDGER = "EXECUTION/IMPACT_CONTRACT.json"
COMMIT_RE = re.compile(r"^[0-9a-f]{40,64}$")
STATUSES = {"PENDING", "VERIFIED", "NOT_AFFECTED"}
VERDICTS = {"NOT_AFFECTED", "REGRESSED", "FIXED"}


def finding(code: str, path: str, message: str, fix: str) -> dict:
    return {"code": code, "severity": "P1", "path": path, "message": message, "fix": fix}


def rows(doc, key: str) -> list:
    if isinstance(doc, dict):
        value = doc.get(key)
        return value if isinstance(value, list) else []
    if isinstance(doc, list):
        return doc
    return []


def build_from_tasks(tasks_doc) -> dict:
    tasks = rows(tasks_doc, "tasks")
    ids = {str(t.get("task_id")) for t in tasks if isinstance(t, dict) and t.get("task_id")}
    deps: dict[str, list[str]] = {}
    consumers: dict[str, list[str]] = {}
    for task in tasks:
        if not isinstance(task, dict) or not task.get("task_id"):
            continue
        tid = str(task["task_id"])
        deps[tid] = [str(x) for x in (task.get("depends_on") or []) if x]
        ownership = task.get("test_ownership") if isinstance(task.get("test_ownership"), dict) else {}
        consumers[tid] = sorted({str(x) for x in (ownership.get("consumer_tasks") or []) if x})
    descendants: dict[str, list[str]] = {tid: [] for tid in ids}
    for tid in ids:
        stack = list(deps.get(tid, []))
        seen: set[str] = set()
        while stack:
            current = stack.pop()
            if current in seen or current not in ids:
                continue
            seen.add(current)
            stack.extend(deps.get(current, []))
        for child in seen:
            descendants.setdefault(child, []).append(tid)
    candidates = []
    for tid in sorted(ids):
        for consumer in consumers.get(tid, []):
            candidates.append({"task_id": tid, "consumer_task": consumer,
                               "reason": "declared test-ownership consumer",
                               "status": "PENDING", "evidence_refs": []})
    schedule = []
    for tid in sorted(descendants):
        for descendant in sorted(set(descendants[tid])):
            schedule.append({"task_id": tid, "descendant_task": descendant,
                             "reason": "transitive schedule dependency"})
    return {"schema_version": "1.0", "kind": "IMPACT_CONTRACT", "_template": False,
            "consumer_candidates": candidates, "schedule_descendants": schedule,
            "verified_impacts": []}


def validate(root: Path, doc: dict) -> dict:
    findings: list[dict] = []
    if doc.get("_template") is True:
        return {"schema_version": "1.0", "kind": "IMPACT_CONTRACT", "result": "NOT_APPLICABLE",
                "findings": [], "limitations": ["Template impact ledger is unfilled; this is not a pass."]}
    candidates = doc.get("consumer_candidates")
    schedule = doc.get("schedule_descendants")
    verified = doc.get("verified_impacts")
    if not isinstance(candidates, list):
        findings.append(finding("IMPACT_CANDIDATES_NOT_LIST", "consumer_candidates",
                                "consumer_candidates must be a list", "Use [] when none."))
        candidates = []
    if not isinstance(schedule, list):
        findings.append(finding("IMPACT_SCHEDULE_NOT_LIST", "schedule_descendants",
                                "schedule_descendants must be a list", "Use [] when none."))
        schedule = []
    if not isinstance(verified, list):
        findings.append(finding("IMPACT_VERIFIED_NOT_LIST", "verified_impacts",
                                "verified_impacts must be a list", "Use [] until verified."))
        verified = []
    candidate_pairs = set()
    verified_pairs = set()
    for i, row in enumerate(candidates):
        p = f"consumer_candidates[{i}]"
        if not isinstance(row, dict):
            findings.append(finding("IMPACT_CANDIDATE_NOT_OBJECT", p, "candidate must be an object", "Use task/consumer/status."))
            continue
        pair = (str(row.get("task_id") or ""), str(row.get("consumer_task") or ""))
        if not all(pair) or pair in candidate_pairs:
            findings.append(finding("IMPACT_CANDIDATE_PAIR_INVALID", p, "candidate pair is empty/duplicate", "Use one row per task/consumer."))
        candidate_pairs.add(pair)
        status = row.get("status")
        if status not in STATUSES:
            findings.append(finding("IMPACT_CANDIDATE_STATUS_INVALID", p, f"invalid status {status!r}",
                                    f"Use one of {sorted(STATUSES)}."))
        if status in {"VERIFIED", "NOT_AFFECTED"} and not (isinstance(row.get("evidence_refs"), list) and row["evidence_refs"]):
            findings.append(finding("IMPACT_CANDIDATE_EVIDENCE_MISSING", p, f"{status} needs evidence_refs",
                                    "Attach the current-commit regression/fact."))
    for i, row in enumerate(schedule):
        p = f"schedule_descendants[{i}]"
        if not isinstance(row, dict) or not str(row.get("task_id") or "").strip() or not str(row.get("descendant_task") or "").strip():
            findings.append(finding("IMPACT_SCHEDULE_ROW_INVALID", p, "schedule row needs task_id/descendant_task",
                                    "Name both tasks."))
    for i, row in enumerate(verified):
        p = f"verified_impacts[{i}]"
        if not isinstance(row, dict):
            findings.append(finding("IMPACT_VERIFIED_NOT_OBJECT", p, "verified impact must be an object",
                                    "Use task/consumer/commit/run_refs."))
            continue
        pair = (str(row.get("task_id") or ""), str(row.get("consumer_task") or ""))
        if not all(pair):
            findings.append(finding("IMPACT_VERIFIED_PAIR_INVALID", p, "verified impact pair is empty",
                                    "Name task and consumer."))
            continue
        if pair in verified_pairs:
            findings.append(finding("IMPACT_VERIFIED_DUPLICATE", p, f"duplicate verified pair {pair}",
                                    "Keep one verdict per pair."))
        verified_pairs.add(pair)
        if not isinstance(row.get("commit"), str) or not COMMIT_RE.fullmatch(row["commit"]):
            findings.append(finding("IMPACT_VERIFIED_COMMIT_INVALID", p, "commit must be 40-64 hex",
                                    "Use the actual current commit."))
        if not isinstance(row.get("run_refs"), list) or not row["run_refs"]:
            findings.append(finding("IMPACT_VERIFIED_RUNS_MISSING", p, "run_refs must be non-empty",
                                    "Attach the current-commit regression/fact run IDs."))
        if row.get("verdict") not in VERDICTS:
            findings.append(finding("IMPACT_VERIFIED_VERDICT_INVALID", p, f"invalid verdict {row.get('verdict')!r}",
                                    f"Use one of {sorted(VERDICTS)}."))
        if not isinstance(row.get("evidence_refs"), list) or not row["evidence_refs"]:
            findings.append(finding("IMPACT_VERIFIED_EVIDENCE_MISSING", p, "verified impact needs evidence_refs",
                                    "Attach the actual run/fact evidence."))
    for pair in candidate_pairs:
        row = next((x for x in candidates if isinstance(x, dict)
                    and (str(x.get("task_id") or ""), str(x.get("consumer_task") or "")) == pair), {})
        if row.get("status") == "VERIFIED" and pair not in verified_pairs:
            findings.append(finding("IMPACT_VERIFIED_ROW_MISSING", "verified_impacts",
                                    f"candidate {pair} is VERIFIED without a verified_impacts row",
                                    "Add the current-commit verification row."))
    return {"schema_version": "1.0", "kind": "IMPACT_CONTRACT",
            "result": "PASS" if not findings else "FAIL",
            "findings": findings, "candidates": len(candidates),
            "schedule_descendants": len(schedule), "verified": len(verified),
            "limitations": ["Checks structure; does not prove the regression covered the real consumer behavior."]}


def load_ledger(root: Path) -> tuple[dict | None, dict | None]:
    path = root / LEDGER
    if not path.exists():
        return None, {"schema_version": "1.0", "kind": "IMPACT_CONTRACT", "result": "NOT_APPLICABLE",
                      "findings": [], "limitations": ["No IMPACT_CONTRACT.json."]}
    if path.is_symlink():
        return None, {"schema_version": "1.0", "kind": "IMPACT_CONTRACT", "result": "FAIL",
                      "findings": [finding("IMPACT_SYMLINK", LEDGER, "ledger is a symlink", "Use a regular file.")]}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return None, {"schema_version": "1.0", "kind": "IMPACT_CONTRACT", "result": "FAIL",
                      "findings": [finding("IMPACT_JSON_INVALID", LEDGER, f"invalid JSON: {exc}", "Fix the JSON.")]}
    if not isinstance(doc, dict):
        return None, {"schema_version": "1.0", "kind": "IMPACT_CONTRACT", "result": "FAIL",
                      "findings": [finding("IMPACT_NOT_OBJECT", LEDGER, "ledger must be an object", "Use an object.")]}
    return doc, None


def self_test() -> int:
    checks = 0
    with tempfile.TemporaryDirectory(prefix="impact-contract-") as td:
        root = Path(td)
        (root / "EXECUTION").mkdir()
        tasks = {"tasks": [
            {"task_id": "T1", "depends_on": [], "test_ownership": {"consumer_tasks": ["T2"]}},
            {"task_id": "T2", "depends_on": ["T1"]},
        ]}
        (root / TASKS).write_text(json.dumps(tasks), encoding="utf-8")
        doc = build_from_tasks(tasks)
        checks += 1
        if doc["consumer_candidates"] != [{"task_id": "T1", "consumer_task": "T2",
                                           "reason": "declared test-ownership consumer",
                                           "status": "PENDING", "evidence_refs": []}]:
            print("SELF_TEST FAIL build candidates", doc["consumer_candidates"])
            return 1
        good = dict(doc)
        good["verified_impacts"] = [{"task_id": "T1", "consumer_task": "T2", "commit": "a" * 40,
                                     "run_refs": ["RUN-1"], "verdict": "NOT_AFFECTED",
                                     "evidence_refs": ["evidence/run.json"]}]
        good["consumer_candidates"] = [dict(doc["consumer_candidates"][0], status="VERIFIED",
                                            evidence_refs=["evidence/run.json"])]
        (root / LEDGER).write_text(json.dumps(good), encoding="utf-8")
        checks += 1
        if validate(root, good)["result"] != "PASS":
            print("SELF_TEST FAIL valid", json.dumps(validate(root, good), ensure_ascii=False))
            return 1

        def expect_fail(label, mutate):
            nonlocal checks
            checks += 1
            import copy
            bad = copy.deepcopy(good)
            mutate(bad)
            if validate(root, bad)["result"] != "FAIL":
                print("SELF_TEST FAIL", label)
                return False
            return True

        ok = True
        ok &= expect_fail("verified no row", lambda x: x.__setitem__("verified_impacts", []))
        ok &= expect_fail("bad commit", lambda x: x["verified_impacts"][0].__setitem__("commit", "abc"))
        ok &= expect_fail("duplicate candidate", lambda x: x["consumer_candidates"].append(dict(x["consumer_candidates"][0])))
        if not ok:
            return 1
    print(f"SELF_TEST PASS {checks}/{checks}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", nargs="?", choices=["build", "validate"], default="validate")
    ap.add_argument("--root", default=".")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    root = Path(args.root).resolve()
    if args.command == "build":
        path = root / TASKS
        if not path.is_file():
            print(json.dumps({"kind": "IMPACT_CONTRACT", "result": "FAIL", "errors": [f"{TASKS} missing"]}, ensure_ascii=False))
            return 1
        try:
            doc = build_from_tasks(json.loads(path.read_text(encoding="utf-8")))
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"kind": "IMPACT_CONTRACT", "result": "FAIL", "errors": [str(exc)]}, ensure_ascii=False))
            return 1
        if args.write:
            target = root / LEDGER
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"kind": "IMPACT_CONTRACT", "result": "PASS",
                          "candidates": len(doc["consumer_candidates"]),
                          "schedule_descendants": len(doc["schedule_descendants"])}, ensure_ascii=False))
        return 0
    doc, early = load_ledger(root)
    out = early if doc is None else validate(root, doc)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("result") in {"PASS", "NOT_APPLICABLE"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
