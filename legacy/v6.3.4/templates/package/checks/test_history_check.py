#!/usr/bin/env python3
"""Protect accepted test/fixture identity across Tasks, STARTs and Release.

Records are append-only. A later Task may add a new test version only when the
old declarations are preserved. Python uses an AST check; other languages use
an explicit append-only byte guard and still require a real collection report
and review. Fixtures/helpers are digest-pinned.

Usage:
  python3 -I test_history_check.py write --root . --test-path tests/x.py \
      --runner pytest --node tests/x.py::test_a --owner-task T1 \
      --run-id RUN-1 --commit <sha> --fixture tests/fixtures/f.json
  python3 -I test_history_check.py verify --root .
  python3 -I test_history_check.py final --root .
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

FILE = "EXECUTION/TEST_HISTORY.json"


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def record_digest(record: dict) -> str:
    return "sha256:" + hashlib.sha256(
        canonical({k: v for k, v in record.items() if k != "record_digest"}).encode("utf-8")
    ).hexdigest()


def load(root: Path) -> dict:
    p = Path(root) / FILE
    if not p.is_file():
        return {"schema_version": "1.0", "records": []}
    try:
        doc = json.loads(p.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        raise ValueError(f"TEST_HISTORY invalid JSON: {exc}") from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("records"), list):
        raise ValueError("TEST_HISTORY must be an object with records[]")
    return doc


def save(root: Path, doc: dict) -> None:
    p = Path(root) / FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def tracked(root: Path, rel: str) -> bool:
    try:
        out = subprocess.check_output(["git", "-C", str(root), "ls-files", "--", rel],
                                      text=True, stderr=subprocess.DEVNULL).strip()
        return bool(out)
    except (OSError, subprocess.CalledProcessError):
        return False


def digest_rows(root: Path, values: list[str], label: str) -> list[dict]:
    rows = []
    for raw in values or []:
        value = str(raw or "").strip()
        if not value:
            continue
        p = (Path(root) / value).resolve()
        try:
            p.relative_to(Path(root).resolve())
        except ValueError as exc:
            raise ValueError(f"{label} outside root: {value}") from exc
        if not p.is_file():
            raise ValueError(f"{label} missing: {value}")
        if not tracked(root, value):
            raise ValueError(f"{label} not git-tracked: {value}")
        rows.append({"path": value, "sha256": sha(p)})
    return sorted(rows, key=lambda row: row["path"])


def python_preserved(old: str, current: str) -> bool:
    try:
        old_tree = ast.parse(old)
        new_tree = ast.parse(current)
    except SyntaxError:
        return False
    old_body = old_tree.body
    if len(new_tree.body) < len(old_body):
        return False
    if [ast.dump(n) for n in new_tree.body[:len(old_body)]] != [ast.dump(n) for n in old_body]:
        return False
    for node in new_tree.body[len(old_body):]:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return False
        if not node.name.startswith("test_"):
            return False
    return True


def append_only(path: Path, old: bytes, current: bytes) -> bool:
    if path.suffix.lower() == ".py":
        return python_preserved(old.decode("utf-8", "replace"),
                                current.decode("utf-8", "replace"))
    return current.startswith(old)


def node_present(path: Path, node: str) -> bool:
    if "::" not in node:
        return False
    leaf = node.rsplit("::", 1)[-1]
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() == ".py":
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return False
        return any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == leaf
                   for n in ast.walk(tree))
    return leaf in text


def write(root: Path, *, test_path: str, runner: str, nodes: list[str], owner_task: str,
          run_id: str, commit: str, fixtures: list[str], helpers: list[str],
          mode: str = "EXACT") -> dict:
    root = Path(root)
    p = (root / test_path).resolve()
    try:
        p.relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError("test path outside root") from exc
    if not p.is_file():
        raise ValueError("test path missing")
    if not tracked(root, test_path):
        raise ValueError("test path not git-tracked")
    if mode not in {"EXACT", "APPEND_ONLY"}:
        raise ValueError("mode must be EXACT or APPEND_ONLY")
    doc = load(root)
    record = {
        "schema_version": "1.0",
        "test_path": test_path,
        "runner": runner,
        "test_nodes": sorted(set(str(x) for x in nodes if str(x).strip())),
        "file_sha256": sha(p),
        "mode": mode,
        "fixtures": digest_rows(root, fixtures, "fixture"),
        "helpers": digest_rows(root, helpers, "helper"),
        "owner_task": owner_task,
        "accepted_run_id": run_id,
        "accepted_commit": commit,
        "recorded_at": now(),
    }
    if not record["test_nodes"]:
        raise ValueError("at least one test node required")
    if not str(run_id or "").strip() or not str(commit or "").strip():
        raise ValueError("accepted_run_id and accepted_commit are required")
    previous = doc["records"][-1] if doc["records"] else {}
    record["prev_record_digest"] = str(previous.get("record_digest") or "")
    record["record_digest"] = record_digest(record)
    doc["records"].append(record)
    save(root, doc)
    return record


def latest(doc: dict) -> list[dict]:
    out: dict[str, dict] = {}
    for row in doc.get("records") or []:
        if isinstance(row, dict) and row.get("test_path"):
            out[str(row["test_path"])] = row
    return [out[k] for k in sorted(out)]


def verify(root: Path, final: bool = False) -> list[str]:
    root = Path(root)
    errors: list[str] = []
    try:
        doc = load(root)
    except ValueError as exc:
        return [str(exc)]
    previous_digest = ""
    for index, row in enumerate(doc.get("records") or []):
        if not isinstance(row, dict):
            errors.append(f"TEST_HISTORY record {index} is not an object")
            continue
        if row.get("record_digest") or row.get("prev_record_digest"):
            if str(row.get("prev_record_digest") or "") != previous_digest:
                errors.append(f"TEST_HISTORY record {index} breaks the history chain")
            if str(row.get("record_digest") or "") != record_digest(row):
                errors.append(f"TEST_HISTORY record {index} digest mismatch")
            previous_digest = str(row.get("record_digest") or "")
    for record in latest(doc):
        rel = str(record.get("test_path") or "")
        p = (root / rel).resolve()
        try:
            p.relative_to(root.resolve())
        except ValueError:
            errors.append(f"{rel}: test path outside root")
            continue
        if not p.is_file():
            errors.append(f"{rel}: test file missing")
            continue
        if not tracked(root, rel):
            errors.append(f"{rel}: test file not git-tracked")
        current_hash = sha(p)
        if current_hash != record.get("file_sha256"):
            if record.get("mode") != "APPEND_ONLY":
                errors.append(f"{rel}: test file changed")
            else:
                old = subprocess.check_output(["git", "-C", str(root), "show",
                                               str(record.get("accepted_commit") or "HEAD") + ":" + rel],
                                              stderr=subprocess.DEVNULL)
                if not append_only(p, old, p.read_bytes()):
                    errors.append(f"{rel}: append-only test change is not append-only")
        for node in record.get("test_nodes") or []:
            if not node_present(p, str(node)):
                errors.append(f"{rel}: test node missing: {node}")
        for key, label in (("fixtures", "fixture"), ("helpers", "helper")):
            for row in record.get(key) or []:
                path = str(row.get("path") or "")
                fp = (root / path).resolve()
                if not fp.is_file():
                    errors.append(f"{path}: {label} missing")
                elif not tracked(root, path):
                    errors.append(f"{path}: {label} not git-tracked")
                elif sha(fp) != row.get("sha256"):
                    errors.append(f"{path}: {label} changed")
    if final and not latest(doc):
        errors.append("no accepted test history")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["write", "verify", "final"])
    ap.add_argument("--root", default=".")
    ap.add_argument("--test-path", default="")
    ap.add_argument("--runner", default="pytest")
    ap.add_argument("--node", action="append", default=[])
    ap.add_argument("--fixture", action="append", default=[])
    ap.add_argument("--helper", action="append", default=[])
    ap.add_argument("--owner-task", default="")
    ap.add_argument("--run-id", default="")
    ap.add_argument("--commit", default="")
    ap.add_argument("--mode", default="EXACT")
    args = ap.parse_args()
    try:
        if args.command == "write":
            record = write(Path(args.root), test_path=args.test_path, runner=args.runner,
                           nodes=args.node, owner_task=args.owner_task, run_id=args.run_id,
                           commit=args.commit, fixtures=args.fixture, helpers=args.helper,
                           mode=args.mode)
            print(json.dumps({"result": "WRITTEN", "record": record}, ensure_ascii=False, indent=2))
            return 0
        errors = verify(Path(args.root), final=args.command == "final")
        print(json.dumps({"result": "PASS" if not errors else "FAIL", "errors": errors}, ensure_ascii=False))
        return 0 if not errors else 1
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(json.dumps({"result": "ERROR", "errors": [str(exc)]}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
