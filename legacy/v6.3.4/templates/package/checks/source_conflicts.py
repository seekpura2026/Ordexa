#!/usr/bin/env python3
"""M1-6: machine-readable multi-source conflicts.

A conflict is not a prose note. It names the sources, the topic, the winning
source, the resolution, the owner and the independent adjudicator. OPEN
conflicts may be recorded only while intake is in progress; a round that
admits the source set must carry no open conflict.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import source_registry_v6  # noqa: E402
import path_safety  # noqa: E402

STATUSES = {"OPEN", "RESOLVED", "REJECTED"}


def _load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def _write(root: Path, registry: dict) -> None:
    path = root / "EXECUTION/SOURCE_REGISTRY.json"
    path_safety.write_text(root, path,
                           json.dumps(registry, ensure_ascii=False, indent=2) + "\n")


def external_rows(root: Path) -> tuple[list[dict], str | None]:
    """Read EXECUTION/SOURCE_CONFLICTS.json without failing open.

    Accepts the documented ``{"conflicts": [...]}`` envelope, a bare list, or
    a single conflict object. Malformed JSON or an unknown shape is an error,
    never an empty conflict set.
    """
    path = root / "EXECUTION/SOURCE_CONFLICTS.json"
    if not path.is_file():
        return [], None
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return [], "SOURCE_CONFLICTS_INVALID"
    if isinstance(doc, list):
        rows = doc
    elif isinstance(doc, dict) and isinstance(doc.get("conflicts"), list):
        rows = doc["conflicts"]
    elif isinstance(doc, dict) and doc.get("conflict_id"):
        rows = [doc]
    else:
        return [], "SOURCE_CONFLICTS_INVALID"
    if not all(isinstance(row, dict) for row in rows):
        return [], "SOURCE_CONFLICTS_INVALID"
    return rows, None


def _source_ids(registry: dict) -> set[str]:
    return {str(s.get("id")) for s in registry.get("sources") or []
            if isinstance(s, dict) and str(s.get("status") or "").upper() == "PRESENT"}


def add(root: Path, conflict_id: str, sources: list[str], topic: str, *,
        winner: str, resolution: str, owner: str, adjudicator: str,
        status: str = "RESOLVED") -> dict:
    root = root.resolve()
    registry = _load(root / "EXECUTION/SOURCE_REGISTRY.json", {}) or {}
    if not isinstance(registry, dict):
        raise ValueError("SOURCE_REGISTRY_INVALID")
    if not str(conflict_id or "").strip():
        raise ValueError("SOURCE_CONFLICT_ID_INVALID")
    if not isinstance(sources, list) or len(sources) < 2:
        raise ValueError("SOURCE_CONFLICT_SOURCES_INSUFFICIENT")
    unknown = [str(x) for x in sources if str(x) not in _source_ids(registry)]
    if unknown:
        raise ValueError(f"SOURCE_CONFLICT_UNKNOWN_SOURCE: {unknown}")
    if not all(str(x or "").strip() for x in (topic, winner, resolution, owner, adjudicator)):
        raise ValueError("SOURCE_CONFLICT_FIELDS_MISSING")
    status = str(status or "").upper()
    if status not in STATUSES:
        raise ValueError(f"SOURCE_CONFLICT_STATUS_INVALID: {status!r}")
    conflicts = [c for c in registry.get("conflicts") or [] if isinstance(c, dict)]
    if any(str(c.get("conflict_id")) == conflict_id for c in conflicts):
        raise ValueError(f"SOURCE_CONFLICT_EXISTS: {conflict_id}")
    row = {
        "conflict_id": conflict_id,
        "sources": [str(x) for x in sources],
        "topic": topic,
        "winner": winner,
        "resolution": resolution,
        "owner": owner,
        "adjudicator": adjudicator,
        "status": status,
    }
    conflicts.append(row)
    registry["conflicts"] = conflicts
    if status != "OPEN":
        errors = source_registry_v6.validate(root, registry)
        if errors:
            raise ValueError("; ".join(errors[:8]))
    # OPEN conflicts are allowed in the working registry only; the next
    # registry --write / intake admission still fails closed until resolved.
    _write(root, registry)
    return row


def resolve(root: Path, conflict_id: str, *, winner: str, resolution: str,
            owner: str, adjudicator: str) -> dict:
    root = root.resolve()
    registry = _load(root / "EXECUTION/SOURCE_REGISTRY.json", {}) or {}
    if not isinstance(registry, dict):
        raise ValueError("SOURCE_REGISTRY_INVALID")
    if not all(str(x or "").strip() for x in (winner, resolution, owner, adjudicator)):
        raise ValueError("SOURCE_CONFLICT_FIELDS_MISSING")
    conflicts = [c for c in registry.get("conflicts") or [] if isinstance(c, dict)]
    row = next((c for c in conflicts if str(c.get("conflict_id")) == conflict_id), None)
    if row is None:
        raise ValueError(f"SOURCE_CONFLICT_NOT_FOUND: {conflict_id}")
    row.update({"winner": winner, "resolution": resolution, "owner": owner,
                "adjudicator": adjudicator, "status": "RESOLVED"})
    registry["conflicts"] = conflicts
    errors = source_registry_v6.validate(root, registry)
    if errors:
        raise ValueError("; ".join(errors[:8]))
    _write(root, registry)
    return row


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="command", required=True)
    add_p = sub.add_parser("add")
    add_p.add_argument("--root", default=".")
    add_p.add_argument("--conflict", required=True)
    add_p.add_argument("--sources", required=True, help="comma-separated source ids")
    add_p.add_argument("--topic", required=True)
    add_p.add_argument("--winner", required=True)
    add_p.add_argument("--resolution", required=True)
    add_p.add_argument("--owner", required=True)
    add_p.add_argument("--adjudicator", required=True)
    add_p.add_argument("--status", default="RESOLVED")
    res_p = sub.add_parser("resolve")
    res_p.add_argument("--root", default=".")
    res_p.add_argument("--conflict", required=True)
    res_p.add_argument("--winner", required=True)
    res_p.add_argument("--resolution", required=True)
    res_p.add_argument("--owner", required=True)
    res_p.add_argument("--adjudicator", required=True)
    ver_p = sub.add_parser("verify")
    ver_p.add_argument("--root", default=".")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    try:
        if args.command == "add":
            row = add(root, args.conflict,
                      [x.strip() for x in args.sources.split(",") if x.strip()],
                      args.topic, winner=args.winner, resolution=args.resolution,
                      owner=args.owner, adjudicator=args.adjudicator, status=args.status)
        elif args.command == "resolve":
            row = resolve(root, args.conflict, winner=args.winner,
                          resolution=args.resolution, owner=args.owner,
                          adjudicator=args.adjudicator)
        else:
            registry = _load(root / "EXECUTION/SOURCE_REGISTRY.json", {}) or {}
            errors = source_registry_v6.validate(root, registry)
            print(json.dumps({"result": "PASS" if not errors else "FAIL",
                              "errors": errors[:20]}, ensure_ascii=False))
            return 0 if not errors else 1
        print(json.dumps({"result": "WRITTEN", "conflict": row}, ensure_ascii=False))
        return 0
    except ValueError as exc:
        print(json.dumps({"result": "FAIL", "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
