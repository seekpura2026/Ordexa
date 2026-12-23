#!/usr/bin/env python3
"""Add explicit write classes to a MODEL that predates v5.23.

The migration is deliberately conservative:
  - single-object transactions become DIRECT_OWNER automatically;
  - multi-object or cross-owner transactions require an explicit
    --classify OBJECT=CLASS decision and the supporting fields;
  - frozen or audited packages are refused;
  - --write backs up the MODEL files first; dry-run is the default.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_check  # noqa: E402

WRITE_CLASSES = model_check.WRITE_CLASSES
EXTRA_FIELDS = {
    "ATOMIC_PARTICIPANT": ("consistency",),
    "SYSTEM_SHARED": ("shared_authority",),
    "COMMAND_TO_OWNER": ("owner_commands",),
    "EVENT_TO_OWNER": ("event_routes",),
    "SCHEMA_TRIGGER": ("trigger_writes",),
    "BOOTSTRAP": ("bootstrap", "bootstrap_reason", "mode"),
}
REFUSE_RUN = {"ADMITTED", "FROZEN", "COMMITTED", "CLOSED", "CLOSED_CLAIMED", "CLOSED_LEGACY"}


def load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    with open(handle, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    Path(tmp).replace(path)


def migration_blockers(root: Path) -> list[str]:
    blockers = []
    run = load(root / "state/RUN.json", {}) or {}
    status = str(run.get("status") or "").upper() if isinstance(run, dict) else ""
    if status in REFUSE_RUN:
        blockers.append(f"RUN status={status}")
    gate_path = root / "EXECUTION/TEAM_AUDIT_GATE.json"
    gate = load(gate_path, {}) or {}
    result = str(gate.get("result") or gate.get("status") or "").upper() if isinstance(gate, dict) else ""
    if result in {"PASS", "PASS_WITH_LIMITATIONS"}:
        blockers.append(f"TEAM_AUDIT_GATE={result}")
    if not gate_path.is_file() and ((root / "EXECUTION/AUDIT_PLAN.json").is_file()
                                    or (root / "EXECUTION/AUDIT_RECEIPTS").is_dir()):
        blockers.append("TEAM_AUDIT_GATE missing while audit evidence exists")
    return blockers


def classify(tx: dict, objects: dict, mapping: dict, decisions: dict) -> tuple[dict | None, list[str]]:
    tid = str(tx.get("transaction_id") or "")
    tx_objects = [str(x) for x in (tx.get("objects") or [])]
    errors = []
    owners = {str(t.get("transaction_id")): str(t.get("task_id"))
              for t in (mapping.get("tasks") or []) if isinstance(t, dict)}
    owner = str(tx.get("owner_task") or owners.get(tid) or "")
    cross = len(tx_objects) > 1
    for oid in tx_objects:
        obj = objects.get(oid) or {}
        if (set(str(x) for x in (obj.get("writer_tasks") or [])) - {owner}
                or obj.get("event_routes")):
            cross = True
    classes = {}
    for oid in tx_objects:
        chosen = str(decisions.get(oid) or "").upper()
        if not chosen:
            if cross:
                errors.append(f"MIGRATE_CLASS_REQUIRED: {tid}:{oid}")
                continue
            chosen = "DIRECT_OWNER"
        if chosen not in WRITE_CLASSES:
            errors.append(f"MIGRATE_CLASS_UNKNOWN: {tid}:{oid}:{chosen}")
            continue
        missing = [key for key in EXTRA_FIELDS.get(chosen, ()) if not tx.get(key)]
        if missing:
            errors.append(f"MIGRATE_FIELD_REQUIRED: {tid}:{oid}:{chosen}:{missing}")
            continue
        classes[oid] = chosen
    if errors:
        return None, errors
    tx["write_objects"] = tx_objects
    tx["write_classes"] = classes
    if owner:
        tx["owner_task"] = owner
    return tx, []


def migrate(root: Path, decisions: dict, write_output: bool) -> dict:
    blockers = migration_blockers(root)
    if blockers:
        return {"result": "REFUSED", "blockers": blockers}
    mapping = load(root / "construction/PLAN_MAPPING.json", {}) or {}
    objects_doc = load(root / "MODEL/objects.json", {}) or {}
    tx_doc = load(root / "MODEL/transactions.json", {}) or {}
    if not isinstance(objects_doc, dict) or not isinstance(objects_doc.get("objects"), list):
        return {"result": "REFUSED", "blockers": ["MODEL/objects.json is missing or invalid"]}
    if not isinstance(tx_doc, dict) or not isinstance(tx_doc.get("transactions"), list):
        return {"result": "REFUSED", "blockers": ["MODEL/transactions.json is missing or invalid"]}
    objects = {str(o.get("object_id")): o for o in (objects_doc.get("objects") or [])
               if isinstance(o, dict)}
    disabled = [o for o in objects
                if isinstance(o, dict)
                and all(d.get("decision") == "N/A" for d in (o.get("applicability") or [{}]))]
    changes, errors = [], []
    for tx in tx_doc.get("transactions") or []:
        if not isinstance(tx, dict):
            continue
        if isinstance(tx.get("write_classes"), dict) and tx.get("write_classes"):
            continue
        updated, problems = classify(tx, objects, mapping, decisions)
        if problems:
            errors.extend(problems)
            continue
        classes = updated.get("write_classes") or {}
        owner = str(updated.get("owner_task") or "")
        for oid, cls in classes.items():
            obj = objects.get(oid)
            if not isinstance(obj, dict):
                continue
            if cls == "DIRECT_OWNER" and not obj.get("owner_task"):
                errors.append(f"MIGRATE_OWNER_REQUIRED: {oid} needs an explicit owner_task")
            if cls == "ATOMIC_PARTICIPANT" and not obj.get("writer_tasks"):
                errors.append(f"MIGRATE_WRITERS_REQUIRED: {oid} needs explicit writer_tasks")
        changes.append({"transaction_id": updated.get("transaction_id"),
                        "write_classes": classes,
                        "owner_task": owner})
        tx.update(updated)
    if not errors:
        write_errors = model_check.validate_write_classes(
            objects_doc.get("objects") or [], tx_doc.get("transactions") or [])
        errors.extend(f"MIGRATE_MODEL_INVALID: {f.get('code')}: {f.get('issue')}"
                      for f in write_errors)
    result = {"result": "PASS" if not errors else "FAIL", "dry_run": not write_output,
              "changes": changes, "errors": errors, "disabled_objects": len(disabled)}
    if errors or not write_output:
        return result
    backup = root / "MODEL/.migration-backup" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup.mkdir(parents=True, exist_ok=True)
    for name in ("objects.json", "transactions.json"):
        src = root / "MODEL" / name
        if src.is_file():
            shutil.copyfile(src, backup / name)
    write(root / "MODEL/transactions.json", tx_doc)
    result["backup"] = str(backup.relative_to(root))
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--classify", action="append", default=[],
                    help="OBJECT=CLASS decision for a cross-owner object")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.write and args.dry_run:
        print(json.dumps({"result": "FAIL", "error": "WRITE_DRY_RUN_CONFLICT"}, ensure_ascii=False))
        return 1
    decisions = {}
    for item in args.classify:
        if "=" not in item:
            print(json.dumps({"result": "FAIL", "error": f"BAD_CLASSIFY: {item}"}, ensure_ascii=False))
            return 1
        key, value = item.split("=", 1)
        decisions[key.strip()] = value.strip().upper()
    result = migrate(Path(args.root).resolve(), decisions, args.write)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("result") == "PASS" else 1


def self_test() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "MODEL").mkdir()
        (root / "construction").mkdir()
        (root / "MODEL/objects.json").write_text(json.dumps({"objects": [
            {"object_id": "order", "owner_task": "T00", "writer_tasks": ["T00"]},
            {"object_id": "payment", "owner_task": "T00", "writer_tasks": ["T00"]}]}), encoding="utf-8")
        (root / "MODEL/transactions.json").write_text(json.dumps({"transactions": [
            {"transaction_id": "capture", "objects": ["order", "payment"]}]}), encoding="utf-8")
        (root / "construction/PLAN_MAPPING.json").write_text(json.dumps({"tasks": [
            {"task_id": "T00", "transaction_id": "capture"}]}), encoding="utf-8")
        refused = migrate(root, {}, False)
        assert refused.get("errors"), refused
        ok = migrate(root, {"order": "DIRECT_OWNER", "payment": "ATOMIC_PARTICIPANT"}, False)
        assert ok.get("result") == "FAIL"  # atomic needs consistency
        tx = json.loads((root / "MODEL/transactions.json").read_text())
        tx["transactions"][0]["consistency"] = "ATOMIC"
        (root / "MODEL/transactions.json").write_text(json.dumps(tx), encoding="utf-8")
        ok = migrate(root, {"order": "DIRECT_OWNER", "payment": "ATOMIC_PARTICIPANT"}, False)
        assert ok.get("result") == "PASS", ok
        assert ok["changes"][0]["write_classes"]["payment"] == "ATOMIC_PARTICIPANT"
        print("MIGRATE_CROSS_OWNER SELF-TEST PASS")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
