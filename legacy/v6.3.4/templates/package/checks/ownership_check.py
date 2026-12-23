#!/usr/bin/env python3
"""Check that declared product surfaces have one owner Task and one acceptance.

Optional for generic packages; hardened/commerce packages should provide
EXECUTION/OWNERSHIP_MATRIX.json. The check also compares the package version
against SKILL_VERSION when the skill root is available.

Usage:
  python3 -I ownership_check.py verify --root .
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

MATRIX = "EXECUTION/OWNERSHIP_MATRIX.json"
KINDS = {"API", "PAGE", "ROUTE", "OBJECT", "PROVIDER"}


def load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}


def verify(root: Path, skill_root: Path | None = None, require: bool = False) -> list[str]:
    root = Path(root)
    errors: list[str] = []
    plan = load(root / "construction/effective-plan.json")
    if not plan:
        plan = load(root / "ONEPACK_PLAN.json")
    tasks = {str(t.get("task_id")) for t in (plan.get("tasks") or []) if isinstance(t, dict)}
    acceptance = {str(g.get("acceptance_id") or g.get("gate_id"))
                  for g in (load(root / "EXECUTION/ACCEPTANCE.json").get("gates") or [])
                  if isinstance(g, dict)}
    matrix_path = root / MATRIX
    if matrix_path.is_file():
        matrix = load(matrix_path)
        seen: set[str] = set()
        rows = [row for row in (matrix.get("surfaces") or []) if isinstance(row, dict)]
        if require and not rows:
            errors.append("OWNERSHIP_MATRIX has no surfaces")
        for row in matrix.get("surfaces") or []:
            if not isinstance(row, dict):
                errors.append("ownership surface must be an object")
                continue
            sid = str(row.get("id") or "")
            kind = str(row.get("kind") or "")
            owner = str(row.get("owner_task") or "")
            acc = str(row.get("acceptance_id") or "")
            if not sid or sid in seen:
                errors.append(f"duplicate/missing ownership id {sid!r}")
            seen.add(sid)
            if kind not in KINDS:
                errors.append(f"{sid}: invalid kind {kind!r}")
            if owner not in tasks:
                errors.append(f"{sid}: owner task {owner!r} not in plan")
            if not acc:
                errors.append(f"{sid}: missing acceptance_id")
            elif acc not in acceptance:
                errors.append(f"{sid}: acceptance {acc!r} not in acceptance gates")
    elif require:
        errors.append("OWNERSHIP_MATRIX missing")
    if skill_root is not None:
        skill_version = str(load(Path(skill_root) / "SKILL_VERSION.json").get("skill_version") or "")
        state = load(root / "EXECUTION/STATE.json")
        package = state.get("package") if isinstance(state.get("package"), dict) else {}
        package_version = str(package.get("skill_version") or "")
        if package_version and skill_version and package_version != skill_version:
            errors.append("package skill_version differs from SKILL_VERSION")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["verify"])
    ap.add_argument("--root", default=".")
    ap.add_argument("--skill-root", default="")
    ap.add_argument("--require", action="store_true")
    args = ap.parse_args()
    errors = verify(Path(args.root), Path(args.skill_root) if args.skill_root else None,
                    require=args.require)
    print(json.dumps({"result": "PASS" if not errors else "FAIL", "errors": errors}, ensure_ascii=False))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
