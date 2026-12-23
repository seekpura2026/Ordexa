#!/usr/bin/env python3
"""Build or verify the immutable package manifest.

Usage:
  python3 -I checks/build_manifest.py --root .
  python3 -I checks/build_manifest.py --root . --check
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

MUTABLE_STATE = {
    "EXECUTION/STATE.json", "EXECUTION/STARTS.json", "EXECUTION/TASKS.json",
    "EXECUTION/WORKSTREAMS.json", "EXECUTION/COVERAGE.json", "EXECUTION/ACCEPTANCE.json",
    "EXECUTION/INTEGRATION_GATES.json", "EXECUTION/RECEIPTS.json", "EXECUTION/RELEASE.json",
    "EXECUTION/BLOCKERS.json", "EXECUTION/RUN_STATE.json",
    "EXECUTION/DOMAIN_GATE.json", "EXECUTION/DOMAIN_LINT.json",
    "EXECUTION/VIEWS.json",
    "PACKAGE_STATUS.json", "STARTS.md", "START_HERE.md", "HANDOFF.md", "HANDOFF.json",
    "CONFLICTS.md", "PACKAGE_INDEX.md", "DOCUMENT_GRAPH.json",
    "CURRENT_SPEC/PRD_INDEX.md", "CURRENT_SPEC/TECH_DESIGN_INDEX.md",
}


MUTABLE_PREFIXES = ("EXECUTION/", "state/", "docs/states/")


def included(rel: str) -> bool:
    if rel in {"MANIFEST.sha256", "CONTROL_MANIFEST.sha256", "EXPORT.json"} or rel.startswith("evidence/"):
        return False
    if rel in MUTABLE_STATE or any(rel.startswith(prefix) for prefix in MUTABLE_PREFIXES):
        return False
    return True


def entries(root: Path):
    out = []
    for p in sorted(root.rglob("*")):
        if (not p.is_file() or p.is_symlink() or ".git" in p.parts
                or "__pycache__" in p.parts or ".pytest_cache" in p.parts
                or "node_modules" in p.parts or ".venv" in p.parts):
            continue
        rel = p.relative_to(root).as_posix()
        if included(rel):
            out.append((rel, hashlib.sha256(p.read_bytes()).hexdigest()))
    return out


def build(root: Path) -> int:
    """Write the manifest for the package at root and return entry count."""
    root = Path(root).resolve()
    actual = entries(root)
    text = "\n".join(f"{h}  {rel}" for rel, h in actual) + "\n"
    target = root / "MANIFEST.sha256"
    if target.is_symlink():
        raise SystemExit("MANIFEST.sha256 is a symlink; refusing to write")
    target.write_text(text, encoding="utf-8")
    return len(actual)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    if not args.check:
        count = build(root)
        print({"status": "UPDATED", "entries": count})
        return
    actual = entries(root)
    if args.check:
        p = root / "MANIFEST.sha256"
        if not p.is_file():
            raise SystemExit("MANIFEST.sha256 is missing")
        listed = {}
        for line in p.read_text(encoding="utf-8").splitlines():
            parts = line.split(None, 1)
            if len(parts) == 2:
                listed[parts[1].strip()] = parts[0]
        bad = [(rel, h) for rel, h in actual if listed.get(rel) != h]
        extra = sorted(set(listed) - {rel for rel, _ in actual})
        print({"status": "FAIL" if bad or extra else "PASS",
               "mismatch": [x[0] for x in bad], "unlisted_manifest_entries": extra,
               "entries": len(actual)})
        raise SystemExit(1 if bad or extra else 0)


if __name__ == "__main__":
    main()
