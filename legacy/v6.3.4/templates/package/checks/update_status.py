#!/usr/bin/env python3
"""Regenerate package status counts and bind digests from source ledgers.

Idempotent: it does not change as_of or prose; it only recomputes counts,
digest bindings and gate/lint references. Run after integrate_domains.py and
before build_manifest.py (or after, because digests exclude mutable files).

Usage:
  python3 -I checks/update_status.py --root .
  python3 -I checks/update_status.py --root . --check   # fail if out of sync
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

MUTABLE_STATE = {
    "EXECUTION/STATE.json", "EXECUTION/STARTS.json", "EXECUTION/TASKS.json",
    "EXECUTION/WORKSTREAMS.json", "EXECUTION/COVERAGE.json", "EXECUTION/ACCEPTANCE.json",
    "EXECUTION/INTEGRATION_GATES.json", "EXECUTION/RECEIPTS.json", "EXECUTION/RELEASE.json",
    "EXECUTION/BLOCKERS.json", "EXECUTION/RUN_STATE.json",
    "EXECUTION/DOMAIN_GATE.json", "EXECUTION/DOMAIN_LINT.json",
    "EXECUTION/VIEWS.json",
    "PACKAGE_STATUS.json", "STARTS.md", "START_HERE.md", "HANDOFF.md", "CONFLICTS.md",
}


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def load_optional(p: Path, default=None):
    """Optional ledgers are absent in packages that do not use that dimension."""
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def first_json(root: Path, *rels: str) -> tuple[Path | None, dict]:
    for rel in rels:
        path = root / rel
        doc = load_optional(path, None)
        if isinstance(doc, dict) and doc:
            return path, doc
    return None, {}


def write(p: Path, data):
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def checked_digest(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if not p.is_file() or ".git" in p.parts or "__pycache__" in p.parts:
            continue
        rel = p.relative_to(root).as_posix()
        if rel == "MANIFEST.sha256" or rel.startswith("evidence/"):
            continue
        if rel in MUTABLE_STATE or rel.startswith("EXECUTION/") or rel.startswith("state/") or rel.startswith("docs/states/"):
            continue
        h.update(rel.encode())
        h.update(b"\0")
        h.update(p.read_bytes())
    return "sha256:" + h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    # A package without domain contracts is a valid shape: the contract
    # registry is optional and its absence means zero registered contracts,
    # not a crash after the audit and model gates have passed.
    reg = load_optional(root / "CURRENT_SPEC/CONTRACT_REGISTRY.json", {})
    if not isinstance(reg, dict):
        reg = {}
    tasks = (load_optional(root / "EXECUTION/TASKS.json", {}) or {}).get("tasks") or []
    starts = (load_optional(root / "EXECUTION/STARTS.json", {}) or {}).get("starts") or []
    prd = []
    source_dir = root / "EXECUTION/SOURCE_INDEX"
    if source_dir.is_dir():
        for path in sorted(source_dir.glob("*.json")):
            doc = load_optional(path, {}) or {}
            if isinstance(doc, dict):
                prd.extend(s for s in doc.get("statements") or [] if isinstance(s, dict))
    if not prd:
        prd = (load_optional(root / "EXECUTION/PRD_INDEX.json", {}) or {}).get("statements") or []
    acc = load_optional(root / "EXECUTION/ACCEPTANCE.json", {}) or {}
    gates = acc.get("gates") or acc.get("acceptance") or []
    domain_entries = [c for c in reg.get("contracts") or [] if c.get("kind") == "DOMAIN_PACK"]
    counts = {
        "starts": len(starts),
        "tasks": len(tasks),
        "musts": sum(1 for s in prd if s.get("class") == "MUST"),
        "shoulds": sum(1 for s in prd if s.get("class") == "SHOULD"),
        "capsules_ready": sum(1 for t in tasks if t.get("status") == "READY"),
        "task_gates": len(gates),
        "contracts_registered": len(reg.get("contracts") or []),
        "contracts_draft": sum(1 for c in reg.get("contracts") or [] if c.get("status") == "DRAFT"),
        "contracts_planned": sum(1 for c in reg.get("contracts") or [] if c.get("status") == "PLANNED"),
        "domain_packs_built": len(domain_entries),
        "domain_packs_reviewed": sum(1 for c in domain_entries
                                     if isinstance(c.get("review_status"), dict)
                                     and c["review_status"].get("status") == "REVIEWED_WITH_LIMITATIONS"),
        "domain_pack_statements": sum(len(c.get("covered_statements") or []) for c in domain_entries),
    }
    digest = checked_digest(root)
    state_path, state = first_json(root, "EXECUTION/STATE.json", "state/STATE.json")
    if state_path is None:
        state_path = root / "state/STATE.json"
    if not isinstance(state.get("package"), dict):
        state["package"] = {}
    pkg = load_optional(root / "PACKAGE_STATUS.json", {})
    if not isinstance(pkg, dict):
        pkg = {}
    auth = load_optional(root / "EXECUTION/AUTHORIZATION.json", {})
    if not isinstance(auth, dict):
        auth = {}
    plan_digest = str((load_optional(root / "construction/effective-plan.json", {}) or {}).get(
        "plan_digest") or state.get("plan_digest") or "")
    gate = None
    if (root / "EXECUTION/DOMAIN_GATE.json").is_file():
        g = load(root / "EXECUTION/DOMAIN_GATE.json")
        gate = {"result": g.get("result"), "gate_result": g.get("gate_result"),
                "ref": "EXECUTION/DOMAIN_GATE.json", "packs": g.get("pack_count"),
                "tasks": g.get("task_count"), "statements": g.get("statement_count"),
                "p2": (g.get("finding_counts") or {}).get("P2", 0),
                "checked_digest": g.get("checked_digest")}
    lint = None
    if (root / "EXECUTION/DOMAIN_LINT.json").is_file():
        l = load(root / "EXECUTION/DOMAIN_LINT.json")
        lint = {"result": l.get("result"), "ref": "EXECUTION/DOMAIN_LINT.json",
                "p1": (l.get("finding_counts") or {}).get("P1", 0),
                "p2": (l.get("finding_counts") or {}).get("P2", 0),
                "checked_digest": l.get("checked_digest")}
    gate_stale = bool(gate and gate.get("checked_digest") != digest)
    lint_stale = bool(lint and lint.get("checked_digest") != digest)
    if gate:
        gate["stale"] = gate_stale
    if lint:
        lint["stale"] = lint_stale
    if args.check:
        bad = []
        if state.get("package", {}).get("digest") != digest:
            bad.append("STATE.package.digest")
        if pkg.get("package_digest") != digest:
            bad.append("PACKAGE_STATUS.package_digest")
        if auth and plan_digest and auth.get("package_digest") != plan_digest:
            bad.append("AUTHORIZATION.package_digest")
        if pkg.get("counts") != counts:
            bad.append("PACKAGE_STATUS.counts")
        if gate and gate.get("checked_digest") != digest:
            bad.append("DOMAIN_GATE.checked_digest")
        if lint and lint.get("checked_digest") != digest:
            bad.append("DOMAIN_LINT.checked_digest")
        print(json.dumps({"status": "FAIL" if bad else "PASS", "out_of_sync": bad,
                          "digest": digest, "counts": counts}, ensure_ascii=False, indent=2))
        raise SystemExit(1 if bad else 0)

    state["package"]["digest"] = digest
    if gate:
        state["package"]["domain_gate"] = gate
    if lint:
        state["package"]["domain_lint"] = lint
    pkg["package_digest"] = digest
    pkg["counts"] = counts
    if gate:
        pkg["domain_gate"] = gate
    if lint:
        pkg["domain_lint"] = lint
    # Authorization binds the plan it granted, matching the runner's staleness
    # check (plan_digest == package_digest); the package content digest stays a
    # state/status binding.
    if auth and plan_digest:
        auth["package_digest"] = plan_digest
        auth["plan_digest"] = plan_digest
    write(state_path, state)
    write(root / "PACKAGE_STATUS.json", pkg)
    if auth:
        write(root / "EXECUTION/AUTHORIZATION.json", auth)
    print(json.dumps({"status": "UPDATED", "digest": digest, "counts": counts}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
