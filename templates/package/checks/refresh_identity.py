#!/usr/bin/env python3
"""Recompute Task source/capsule identity after edits.

Rules:
  - source_path points at the upstream PRD/plan/source file, never at the capsule.
  - source_sha256 hashes source_path.
  - capsule_sha256 hashes capsule_path and lives only in TASKS.json; a file
    cannot contain its own hash.

Usage:
  python3 -I checks/refresh_identity.py --root . --write
  python3 -I checks/refresh_identity.py --root . --check
"""

from __future__ import annotations

import argparse
import hashlib
import json
import posixpath
from pathlib import Path


def sha(p: Path) -> str:
    return "sha256:" + hashlib.sha256(p.read_bytes()).hexdigest()


def norm(value: str) -> str:
    return posixpath.normpath(str(value).strip().replace("\\", "/")).lstrip("./")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    tasks_path = root / "EXECUTION/TASKS.json"
    try:
        doc = json.loads(tasks_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "FAIL", "error": f"TASKS.json: {exc}"}, ensure_ascii=False))
        return 1
    tasks = doc.get("tasks") if isinstance(doc, dict) else None
    if not isinstance(tasks, list):
        print(json.dumps({"status": "FAIL", "error": "TASKS.json has no tasks[]"}, ensure_ascii=False))
        return 1
    findings: list[dict[str, str]] = []
    for t in tasks:
        if not isinstance(t, dict):
            continue
        tid = str(t.get("task_id") or "<unknown>")
        capsule = t.get("capsule_path")
        source = t.get("source_path")
        if not capsule or not (root / str(capsule)).is_file():
            findings.append({"task_id": tid, "code": "CAPSULE_MISSING", "detail": str(capsule)})
            continue
        if not source:
            findings.append({"task_id": tid, "code": "SOURCE_PATH_MISSING", "detail": ""})
            continue
        if norm(str(source)) == norm(str(capsule)):
            findings.append({"task_id": tid, "code": "SOURCE_PATH_IS_CAPSULE",
                             "detail": "Point source_path at the upstream PRD/plan; a capsule cannot hash itself."})
            continue
        source_file = root / str(source)
        if not source_file.is_file():
            findings.append({"task_id": tid, "code": "SOURCE_FILE_MISSING", "detail": str(source)})
            continue
        source_hash = sha(source_file)
        capsule_hash = sha(root / str(capsule))
        if args.check:
            if t.get("source_sha256") != source_hash:
                findings.append({"task_id": tid, "code": "STALE_SOURCE_SHA",
                                 "detail": f"{t.get('source_sha256')} != {source_hash}"})
            if t.get("capsule_sha256") and t.get("capsule_sha256") != capsule_hash:
                findings.append({"task_id": tid, "code": "STALE_CAPSULE_SHA",
                                 "detail": f"{t.get('capsule_sha256')} != {capsule_hash}"})
        else:
            t["source_sha256"] = source_hash
            t["capsule_sha256"] = capsule_hash
    if args.write and not findings:
        tasks_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    result = {
        "status": "PASS" if not findings else "FAIL",
        "mode": "check" if args.check else "write",
        "tasks": len(tasks),
        "findings": findings,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not findings else 1


if __name__ == "__main__":
    raise SystemExit(main())
