#!/usr/bin/env python3
"""Build and verify the read-only execution contract.

The contract is a deterministic projection of EXECUTION/TASKS.json and
EXECUTION/ACCEPTANCE.json: cases, owner tasks, branches/layers, schedule
dependencies and declared consumer candidates. It is not a second plan.

Usage:
  python3 -I checks/execution_contract.py build --root . --write
  python3 -I checks/execution_contract.py verify --root .
  python3 -I checks/execution_contract.py --self-test
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

TASKS = "EXECUTION/TASKS.json"
ACCEPTANCE = "EXECUTION/ACCEPTANCE.json"
CONTRACT = "EXECUTION/EXECUTION_CONTRACT.json"


def canonical_digest(doc) -> str:
    raw = json.dumps(doc, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def rows(doc, key: str) -> list:
    if isinstance(doc, dict):
        value = doc.get(key)
        return value if isinstance(value, list) else []
    if isinstance(doc, list):
        return doc
    return []


def build_from_docs(tasks_doc, acceptance_doc) -> dict:
    tasks = rows(tasks_doc, "tasks")
    gates = rows(acceptance_doc, "gates")
    cases: dict[str, dict] = {}
    for gate in gates:
        if not isinstance(gate, dict):
            continue
        gid = str(gate.get("gate_id") or "")
        if not gid:
            continue
        owners = gate.get("task_ids")
        if not isinstance(owners, list):
            owners = [gate.get("owner_task")] if gate.get("owner_task") else []
        layer = str(gate.get("layer") or gate.get("suite_id") or "TASK_FOCUSED")
        declared = gate.get("branches")
        branches: list[dict] = []
        if isinstance(declared, list) and declared:
            for item in declared:
                if isinstance(item, dict):
                    layers = item.get("layers")
                    branches.append({
                        "id": str(item.get("id") or gid),
                        "layers": [str(x) for x in layers] if isinstance(layers, list) and layers else [layer],
                        "expectation": str(item.get("expectation") or ""),
                    })
        if not branches:
            branches = [{"id": gid, "layers": [layer],
                         "expectation": str(gate.get("oracle") or gate.get("command") or "")}]
        cases[gid] = {
            "owner_tasks": sorted({str(x) for x in owners if x}),
            "layers": [layer],
            "branches": branches,
        }
    task_rows: dict[str, dict] = {}
    for task in tasks:
        if not isinstance(task, dict):
            continue
        tid = str(task.get("task_id") or "")
        if not tid:
            continue
        ownership = task.get("test_ownership") if isinstance(task.get("test_ownership"), dict) else {}
        consumers = ownership.get("consumer_tasks") if isinstance(ownership.get("consumer_tasks"), list) else []
        task_rows[tid] = {
            "start_id": task.get("start_id"),
            "kind": task.get("execution_stage") or task.get("kind"),
            "cases": [str(x) for x in (task.get("acceptance_ids") or []) if x],
            "depends_on": [str(x) for x in (task.get("depends_on") or []) if x],
            "consumer_candidates": sorted({str(x) for x in consumers if x}),
        }
    summary = {
        "cases": len(cases),
        "branches": sum(len(x["branches"]) for x in cases.values()),
        "obligations": sum(len(b["layers"]) for x in cases.values() for b in x["branches"]),
        "tasks": len(task_rows),
        "consumer_edges": sum(len(x["consumer_candidates"]) for x in task_rows.values()),
    }
    projection = {"cases": cases, "tasks": task_rows, "summary": summary}
    return {
        "schema_version": "1.0",
        "kind": "EXECUTION_CONTRACT",
        # Digest the stable projection, not mutable task/gate status fields.
        "source_digests": {"PROJECTION": canonical_digest(projection)},
        "cases": cases,
        "tasks": task_rows,
        "summary": summary,
    }


def build(root: Path) -> tuple[dict | None, list[str]]:
    tasks_path, acc_path = root / TASKS, root / ACCEPTANCE
    errors: list[str] = []
    if not tasks_path.is_file():
        errors.append(f"{TASKS} missing")
    if not acc_path.is_file():
        errors.append(f"{ACCEPTANCE} missing")
    if errors:
        return None, errors
    try:
        tasks_doc = json.loads(tasks_path.read_text(encoding="utf-8"))
        acc_doc = json.loads(acc_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return None, [f"input JSON invalid: {exc}"]
    return build_from_docs(tasks_doc, acc_doc), []


def verify(root: Path) -> list[str]:
    expected, errors = build(root)
    if expected is None:
        return errors
    path = root / CONTRACT
    if not path.is_file():
        return [f"{CONTRACT} missing"]
    if path.is_symlink():
        return [f"{CONTRACT} is a symlink"]
    try:
        actual = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return [f"{CONTRACT} invalid JSON: {exc}"]
    if not isinstance(actual, dict):
        return [f"{CONTRACT} must be an object"]
    errors = []
    for key in ("source_digests", "cases", "tasks", "summary"):
        if actual.get(key) != expected.get(key):
            errors.append(f"{CONTRACT} {key} does not match the current TASKS/ACCEPTANCE projection")
    return errors


def self_test() -> int:
    checks = 0
    with tempfile.TemporaryDirectory(prefix="exec-contract-") as td:
        root = Path(td)
        (root / "EXECUTION").mkdir()
        tasks = {"tasks": [
            {"task_id": "T1", "start_id": "S1", "acceptance_ids": ["A1"],
             "depends_on": [], "test_ownership": {"consumer_tasks": ["T2"]}},
            {"task_id": "T2", "start_id": "S1", "acceptance_ids": ["A2"],
             "depends_on": ["T1"]},
        ]}
        acc = {"gates": [
            {"gate_id": "A1", "layer": "TASK_FOCUSED", "task_ids": ["T1"], "oracle": "ok"},
            {"gate_id": "A2", "layer": "START_CLOSE", "task_ids": ["T2"], "oracle": "ok"},
        ]}
        (root / TASKS).write_text(json.dumps(tasks), encoding="utf-8")
        (root / ACCEPTANCE).write_text(json.dumps(acc), encoding="utf-8")
        expected, errors = build(root)
        checks += 1
        if errors or expected is None:
            print("SELF_TEST FAIL build", errors)
            return 1
        if expected["summary"] != {"cases": 2, "branches": 2, "obligations": 2,
                                  "tasks": 2, "consumer_edges": 1}:
            print("SELF_TEST FAIL summary", expected["summary"])
            return 1
        (root / CONTRACT).write_text(json.dumps(expected), encoding="utf-8")
        checks += 1
        if verify(root):
            print("SELF_TEST FAIL verify", verify(root))
            return 1
        bad = dict(expected)
        bad["summary"] = dict(expected["summary"], cases=99)
        (root / CONTRACT).write_text(json.dumps(bad), encoding="utf-8")
        checks += 1
        if not any("summary" in x for x in verify(root)):
            print("SELF_TEST FAIL mismatch not rejected", verify(root))
            return 1
        (root / CONTRACT).unlink()
        checks += 1
        if not any("missing" in x for x in verify(root)):
            print("SELF_TEST FAIL missing not rejected")
            return 1
    print(f"SELF_TEST PASS {checks}/{checks}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", nargs="?", choices=["build", "verify"], default="verify")
    ap.add_argument("--root", default=".")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    root = Path(args.root).resolve()
    if args.command == "build":
        doc, errors = build(root)
        if errors or doc is None:
            print(json.dumps({"kind": "EXECUTION_CONTRACT", "result": "FAIL", "errors": errors}, ensure_ascii=False))
            return 1
        if args.write:
            target = root / CONTRACT
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"kind": "EXECUTION_CONTRACT", "result": "PASS", "summary": doc["summary"]}, ensure_ascii=False))
        return 0
    errors = verify(root)
    out = {"schema_version": "1.0", "kind": "EXECUTION_CONTRACT_CHECK",
           "result": "PASS" if not errors else "FAIL", "errors": errors}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
