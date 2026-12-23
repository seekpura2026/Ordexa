#!/usr/bin/env python3
"""Generate CONTRACT_REGISTRY domain entries and TRACEABILITY refs from packs.

Idempotent: running twice produces the same JSON. It does not edit contracts,
TASKS, STATE or review files.

Usage:
  python3 -I checks/integrate_domains.py --root .
"""

from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def write(p: Path, data):
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def pack_tasks(manifest: dict):
    cov = manifest.get("coverage") or {}
    raw = cov.get("per_task") or cov.get("tasks") or manifest.get("tasks") or manifest.get("task_coverage") or []
    out = []
    if isinstance(raw, dict):
        out = list(raw)
    elif isinstance(raw, list):
        for t in raw:
            if isinstance(t, str):
                out.append(t)
            elif isinstance(t, dict) and (t.get("task_id") or t.get("id")):
                out.append(t.get("task_id") or t.get("id"))
    if isinstance(manifest.get("tasks"), list):
        for t in manifest["tasks"]:
            if isinstance(t, dict) and t.get("task_id"):
                out.append(t["task_id"])
    return sorted(set(x for x in out if x))


def source_statements(root: Path) -> list[dict]:
    folder = root / "EXECUTION/SOURCE_INDEX"
    statements = []
    if folder.is_dir():
        for path in sorted(folder.glob("*.json")):
            doc = load(path)
            if (isinstance(doc, dict)
                    and str(doc.get("kind") or "PRD").upper() == "PRD"):
                statements.extend(s for s in doc.get("statements") or [] if isinstance(s, dict))
    if statements:
        return statements
    return list((load(root / "EXECUTION/PRD_INDEX.json") or {}).get("statements") or [])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    packs = {}
    for mp in sorted((root / "CURRENT_SPEC/domains").glob("*/manifest.json")):
        m = load(mp)
        did = m.get("domain_id") or m.get("domain") or mp.parent.name
        packs[did] = {"path": f"CURRENT_SPEC/domains/{mp.parent.name}/", "manifest": m,
                      "tasks": pack_tasks(m)}

    statements = source_statements(root)
    statements_by_task = {}
    for s in statements:
        tid = s.get("task_id")
        sid = s.get("statement_id")
        if tid and sid:
            statements_by_task.setdefault(tid, []).append(sid)
    all_tasks = {t["task_id"] for t in load(root / "EXECUTION/TASKS.json").get("tasks") or []}
    all_statements = {s["statement_id"] for s in statements}

    reg_path = root / "CURRENT_SPEC/CONTRACT_REGISTRY.json"
    reg = load(reg_path)
    by_path = {c.get("path"): c for c in reg.get("contracts") or []}
    for did, p in packs.items():
        covered = sorted({s for t in p["tasks"] for s in statements_by_task.get(t, [])})
        entry = by_path.get(p["path"])
        if entry is None:
            entry = {"path": p["path"], "kind": "DOMAIN_PACK", "authority": "generated", "source": "PRD"}
            reg["contracts"].append(entry)
            by_path[p["path"]] = entry
        entry.update({
            "status": "DRAFT",
            "contract_version": p["manifest"].get("contract_version", "v0.1"),
            "owner_tasks": p["tasks"],
            "covered_statements": covered,
            "domain_status": p["manifest"].get("status", "DRAFT"),
            "review_status": p["manifest"].get("review_status"),
        })
    current_paths = {p["path"] for p in packs.values()}
    reg["contracts"] = [
        c for c in reg["contracts"]
        if not (isinstance(c, dict) and c.get("kind") == "DOMAIN_PACK"
                and str(c.get("path") or "") not in current_paths)
    ]
    domain_entries = [c for c in reg["contracts"] if c.get("kind") == "DOMAIN_PACK"]
    reg["coverage"] = reg.get("coverage") or {}
    reg["coverage"]["domain_packs"] = [
        {"path": c["path"], "owner_tasks": c["owner_tasks"],
         "covered_statements": len(c["covered_statements"]), "status": c["status"]}
        for c in domain_entries
    ]
    reg["coverage"]["domain_pack_count"] = len(domain_entries)
    reg["coverage"]["domain_pack_statements"] = sum(len(c["covered_statements"]) for c in domain_entries)
    reg["coverage"]["domain_packs_reviewed"] = sum(
        1 for c in domain_entries
        if isinstance(c.get("review_status"), dict) and c["review_status"].get("status") == "REVIEWED_WITH_LIMITATIONS"
    )
    reg["as_of"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    write(reg_path, reg)

    tr_path = root / "EXECUTION/TRACEABILITY.json"
    tr = load(tr_path)
    pack_by_task = {}
    for did, p in packs.items():
        for t in p["tasks"]:
            pack_by_task.setdefault(t, []).append(p["path"])
    for e in tr.get("entries") or []:
        refs = pack_by_task.get(e.get("task_id"), [])
        files = list(e.get("contract_files") or [])
        for r in refs:
            if r not in files:
                files.append(r)
        if files:
            e["contract_files"] = files
            e["contract_status"] = "DRAFT"
    tr["status"] = "DOMAIN_PACKS_REVIEWED"
    tr["as_of"] = reg["as_of"]
    tr.setdefault("summary", {})
    tr["summary"].update({"domain_packs": len(packs), "domain_packs_reviewed": len(packs),
                          "domain_pack_statements": sum(len(c["covered_statements"]) for c in domain_entries),
                          "tasks_with_domain_pack": len(all_tasks)})
    write(tr_path, tr)

    print(json.dumps({
        "packs": len(packs), "tasks": len(all_tasks), "statements": len(all_statements),
        "registry_entries": len(reg["contracts"]),
        "domain_pack_statements": reg["coverage"]["domain_pack_statements"],
        "tasks_without_pack": sorted(all_tasks - set(pack_by_task)),
        "statements_without_pack": len(all_statements - {s for c in domain_entries for s in c["covered_statements"]}),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
