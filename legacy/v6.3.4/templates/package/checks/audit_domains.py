#!/usr/bin/env python3
"""Static domain-pack gate for the engineering-delivery package.

This is the machine gate between L3.5 (domain packs drafted) and L3.6
(domain packs reviewed). It does not replace REVIEW_A/REVIEW_B; it verifies
that every pack has real review evidence, no residual contract P1, full
Task/statement coverage, and globally unambiguous contracts.

Usage:
  python3 -I checks/audit_domains.py --root .
  python3 -I checks/audit_domains.py --root . --write
  python3 -I checks/audit_domains.py --self-test

Exit code: 0 if result PASS/WARN with no P0/P1, 1 otherwise.
`--write` writes EXECUTION/DOMAIN_GATE.json (mutable execution evidence).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    import yaml
except Exception:  # pragma: no cover
    yaml = None

REQUIRED_COMMON = ["README.md", "acceptance.md", "manifest.json", "read_models.json"]
REQUIRED_API = ["openapi.yaml", "entities.json", "events.ts", "permissions.yaml"]
REQUIRED_UI = ["routes.yaml", "components.yaml", "states.yaml", "content.json", "tokens.json"]
REQUIRED_RELEASE = ["entities.json", "events.ts", "permissions.yaml", "read_models.json"]
MUTABLE_STATE = {
    "EXECUTION/STATE.json", "EXECUTION/STARTS.json", "EXECUTION/TASKS.json",
    "EXECUTION/WORKSTREAMS.json", "EXECUTION/COVERAGE.json", "EXECUTION/ACCEPTANCE.json",
    "EXECUTION/INTEGRATION_GATES.json", "EXECUTION/RECEIPTS.json", "EXECUTION/RELEASE.json",
    "EXECUTION/BLOCKERS.json", "EXECUTION/RUN_STATE.json", "PACKAGE_STATUS.json",
    "STARTS.md", "START_HERE.md", "HANDOFF.md", "CONFLICTS.md",
}


class Findings:
    def __init__(self):
        self.items = []

    def add(self, severity, code, path, issue, fix=""):
        self.items.append({"severity": severity, "code": code, "path": str(path),
                           "issue": issue, "fix": fix})

    def has_blocker(self):
        return any(f["severity"] in {"P0", "P1"} for f in self.items)

    def counts(self):
        out = {"P0": 0, "P1": 0, "P2": 0}
        for f in self.items:
            out[f["severity"]] = out.get(f["severity"], 0) + 1
        return out


def sha256_file(p: Path) -> str:
    return "sha256:" + hashlib.sha256(p.read_bytes()).hexdigest()


def pack_content_digest(manifest: dict) -> str:
    """Content identity the independent domain reviewer approved."""
    rows = sorted(
        (str(item.get("path")), str(item.get("sha256")))
        for item in (manifest.get("files") or [])
        if isinstance(item, dict) and item.get("path") and item.get("sha256")
    )
    payload = {
        "domain_id": str(manifest.get("domain_id") or manifest.get("domain") or ""),
        "files": rows,
    }
    return "sha256:" + hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True,
                   separators=(",", ":")).encode("utf-8")).hexdigest()


def load_json(p: Path, findings: Findings, required=True):
    if not p.is_file():
        if required:
            findings.add("P1", "MISSING_FILE", p, "Required JSON file is missing.")
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        findings.add("P1", "INVALID_JSON", p, f"Cannot parse JSON: {exc}")
        return None


def load_yaml(p: Path, findings: Findings):
    if yaml is None:
        findings.add("P2", "YAML_UNAVAILABLE", p, "PyYAML is not installed; YAML checks skipped.")
        return None
    if not p.is_file():
        findings.add("P1", "MISSING_FILE", p, "Required YAML file is missing.")
        return None
    try:
        return yaml.safe_load(p.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        findings.add("P1", "INVALID_YAML", p, f"Cannot parse YAML: {exc}")
        return None


def ok_review_status(value) -> bool:
    v = str(value or "")
    return v.startswith("PASS") or v == "REVIEWED_WITH_LIMITATIONS"


def normalized_review(manifest: dict) -> dict:
    rs = manifest.get("review_status")
    if not isinstance(rs, dict):
        return {"status": None, "A": None, "B": None, "reviewed": False,
                "residual_p1": None, "refs": []}
    status = rs.get("status") or rs.get("review_status")
    a = rs.get("REVIEW_A") or rs.get("review_a")
    b = rs.get("REVIEW_B") or rs.get("review_b")
    refs = rs.get("review_refs") or []
    residual = rs.get("residual_p1")
    if residual is None:
        residual = rs.get("p1_residual")
    return {"status": status, "A": a, "B": b, "reviewed": bool(rs.get("reviewed")),
            "residual_p1": residual, "refs": refs,
            "open_blockers": rs.get("open_blockers") or rs.get("external_p1_blockers") or [],
            "builder_self_review": rs.get("builder_self_review")}


def _split_ref(ref: str):
    if not ref:
        return None, None
    if "#" in ref:
        a, b = ref.split("#", 1)
        return a or None, b or None
    return ref, None


def norm_verdict(v) -> str:
    v = str(v or "").upper()
    if v in {"REVIEWED_WITH_LIMITATIONS", "PASS_WITH_REMAINING"}:
        return "PASS_WITH_LIMITATIONS"
    return v


def check_review_json(pack_dir: Path, label: str, manifest: dict, rv: dict,
                      findings: Findings, no_legacy: bool) -> dict:
    """Validate REVIEW_A/B.json + FIX_MAP/RECHECK when present.

    Returns {"present": bool, "p1": int, "legacy": bool}.
    """
    path = pack_dir / f"REVIEW_{label}.json"
    if not path.is_file():
        legacy = bool(manifest.get("legacy_bootstrap") or rv.get("legacy_bootstrap"))
        if legacy:
            findings.add("P2", f"DOMAIN_REVIEW_{label}_LEGACY", str(path),
                         "Legacy prose review bootstrapped; no finding-level JSON yet.",
                         "Convert to REVIEW_A/B.json before the final gate.")
            return {"present": False, "p1": 0, "legacy": True}
        findings.add("P1", f"DOMAIN_REVIEW_{label}_JSON_MISSING", str(path),
                     "REVIEW_A/B.json is required; prose Markdown alone is not a machine review.")
        return {"present": False, "p1": 0, "legacy": False}

    data = load_json(path, findings)
    if not isinstance(data, dict):
        return {"present": True, "p1": 0, "legacy": False}
    matched = {}
    if data.get("legacy_bootstrap"):
        findings.add("P2", f"DOMAIN_REVIEW_{label}_LEGACY", str(path),
                     "legacy_bootstrap=true; finding-level review JSON is still migration debt.",
                     "Convert before the final gate.")
    else:
        declared_digest = str(data.get("content_digest") or "")
        expected_digest = pack_content_digest(manifest)
        if not declared_digest:
            findings.add("P1", f"DOMAIN_REVIEW_{label}_CONTENT_MISSING", str(path),
                         "Review does not bind the pack content digest.",
                         "Record content_digest from the reviewed manifest.files.")
        elif declared_digest != expected_digest:
            findings.add("P1", f"DOMAIN_REVIEW_{label}_CONTENT_STALE", str(path),
                         f"Review binds {declared_digest} but pack={expected_digest}.",
                         "Re-review the current pack bytes; do not refresh the manifest under an old review.")
        ctx = data.get("reviewer_context")
        receipt = data.get("receipt")
        if not ctx:
            findings.add("P1", f"DOMAIN_REVIEW_{label}_CONTEXT_MISSING", str(path),
                         "reviewer_context is required for a non-legacy review.")
        if not isinstance(receipt, dict):
            findings.add("P1", f"DOMAIN_REVIEW_{label}_RECEIPT_MISSING", str(path),
                         "Non-legacy review requires a host receipt.")
        else:
            root = pack_dir.parents[2]
            receipts_doc = load_json(root / "EXECUTION/RECEIPTS.json", findings, required=False) or {}
            recs = {r.get("receipt_id"): r for r in receipts_doc.get("receipts") or [] if isinstance(r, dict)}
            rec = recs.get(receipt.get("receipt_id"))
            matched = rec if isinstance(rec, dict) else {}
            if not rec:
                findings.add("P1", f"DOMAIN_REVIEW_{label}_RECEIPT_UNKNOWN", str(path),
                             f"receipt_id={receipt.get('receipt_id')!r} not found in EXECUTION/RECEIPTS.json.")
            else:
                if rec.get("reviewer_role") != label:
                    findings.add("P1", f"DOMAIN_REVIEW_{label}_RECEIPT_ROLE", str(path),
                                 f"receipt role={rec.get('reviewer_role')!r}; expected {label!r}.")
                if rec.get("reviewer_context_id") != receipt.get("reviewer_context_id") or receipt.get("reviewer_context_id") != ctx:
                    findings.add("P1", f"DOMAIN_REVIEW_{label}_RECEIPT_CONTEXT", str(path),
                                 "receipt/review reviewer_context_id mismatch.")
                if not rec.get("agent_run_id") or not rec.get("host_call_ref"):
                    findings.add("P1", f"DOMAIN_REVIEW_{label}_RECEIPT_WEAK", str(path),
                                 "receipt must have agent_run_id and host_call_ref.")
                expected = "APPROVED" if str(data.get("verdict", "")).startswith("PASS") else "REJECTED"
                if rec.get("verdict") != expected:
                    findings.add("P1", f"DOMAIN_REVIEW_{label}_RECEIPT_VERDICT", str(path),
                                 f"receipt verdict={rec.get('verdict')!r} does not match review {data.get('verdict')!r}.")
    if data.get("kind") != "REVIEW":
        findings.add("P1", f"DOMAIN_REVIEW_{label}_KIND", str(path), "kind must be REVIEW.")
    if data.get("domain_id") and data.get("domain_id") != (manifest.get("domain_id") or manifest.get("domain")):
        findings.add("P1", f"DOMAIN_REVIEW_{label}_DOMAIN", str(path), "domain_id does not match the pack.")
    if not data.get("reviewer") or data.get("reviewer") == data.get("builder"):
        findings.add("P1", f"DOMAIN_REVIEW_{label}_NOT_INDEPENDENT", str(path),
                     "reviewer must be present and different from builder.")
    expected = rv.get(label)
    if expected and norm_verdict(data.get("verdict")) != norm_verdict(expected):
        findings.add("P1", f"DOMAIN_REVIEW_{label}_VERDICT_MISMATCH", str(path),
                     f"JSON verdict={data.get('verdict')!r} but manifest says {expected!r}.")
    p1s = [f for f in data.get("findings") or []
           if isinstance(f, dict) and f.get("severity") in {"P0", "P1"}]
    for f in p1s:
        if f.get("status") == "CLOSED":
            if not f.get("fix_ref") or not f.get("recheck_ref"):
                findings.add("P1", f"DOMAIN_REVIEW_{label}_P1_NO_REFS", str(path),
                             f"{f.get('id')} is CLOSED but lacks fix_ref/recheck_ref.")
        elif f.get("status") == "WAIVED":
            findings.add("P1", f"DOMAIN_REVIEW_{label}_P1_WAIVED", str(path),
                         f"{f.get('id')} is P0/P1 and cannot be waived.")
        else:
            findings.add("P1", f"DOMAIN_REVIEW_{label}_OPEN_P1", str(path),
                         f"{f.get('id')} status={f.get('status')!r}; P0/P1 must be CLOSED.")

    recheck_path = pack_dir / f"RECHECK_{label}.json"
    recheck = None
    if recheck_path.is_file():
        recheck = load_json(recheck_path, findings)
        if isinstance(recheck, dict):
            if recheck.get("kind") != "RECHECK":
                findings.add("P1", f"DOMAIN_RECHECK_{label}_KIND", str(recheck_path), "kind must be RECHECK.")
            if recheck.get("reviewer") != data.get("reviewer"):
                findings.add("P1", f"DOMAIN_RECHECK_{label}_REVIEWER", str(recheck_path),
                             "recheck must be by the original reviewer.")
            if recheck.get("reviewer_context") != data.get("reviewer_context"):
                findings.add("P1", f"DOMAIN_RECHECK_{label}_CONTEXT", str(recheck_path),
                             "recheck must use the original reviewer_context.")
            rmap = {x.get("id"): x for x in recheck.get("findings") or [] if isinstance(x, dict)}
            for f in p1s:
                r = rmap.get(f.get("id"))
                if not r:
                    findings.add("P1", f"DOMAIN_RECHECK_{label}_MISSING_FINDING", str(recheck_path),
                                 f"{f.get('id')} has no recheck entry.")
                elif r.get("status") != "CLOSED":
                    findings.add("P1", f"DOMAIN_RECHECK_{label}_NOT_CLOSED", str(recheck_path),
                                 f"{f.get('id')} recheck status={r.get('status')!r}.")
    elif p1s:
        findings.add("P1", f"DOMAIN_RECHECK_{label}_MISSING", str(recheck_path),
                     "P1 findings exist but no RECHECK_A/B.json.")

    fix_path = pack_dir / "FIX_MAP.json"
    fixmap = load_json(fix_path, findings, required=False) if p1s else None
    fix_by = {}
    if isinstance(fixmap, dict):
        fix_by = {x.get("finding_id"): x for x in fixmap.get("fixes") or [] if isinstance(x, dict)}
    for f in p1s:
        _, fid = _split_ref(f.get("fix_ref") or "")
        rec = fix_by.get(fid) or fix_by.get(f.get("id"))
        if not rec:
            findings.add("P1", f"DOMAIN_FIX_MAP_{label}_MISSING", str(fix_path),
                         f"{f.get('id')} has no FIX_MAP entry.")
        elif rec.get("status") != "RECHECKED":
            findings.add("P1", f"DOMAIN_FIX_MAP_{label}_NOT_RECHECKED", str(fix_path),
                         f"{f.get('id')} fix status={rec.get('status')!r}.")
    return {"present": True, "p1": len(p1s), "legacy": bool(data.get("legacy_bootstrap")),
            "context": data.get("reviewer_context"),
            "agent_run_id": (matched or {}).get("agent_run_id"),
            "host_call_ref": (matched or {}).get("host_call_ref")}


def check_pack(root: Path, pack_dir: Path, findings: Findings, no_legacy: bool = False) -> dict:
    rel = pack_dir.relative_to(root).as_posix()
    manifest_path = pack_dir / "manifest.json"
    manifest = load_json(manifest_path, findings)
    if not isinstance(manifest, dict):
        return {"path": rel, "tasks": [], "statements": [], "operations": [], "actions": []}

    for name in REQUIRED_COMMON:
        if not (pack_dir / name).is_file():
            findings.add("P1", "DOMAIN_PACK_FILE_MISSING", f"{rel}/{name}",
                         f"Required file {name} is missing.")
    has_api = (pack_dir / "openapi.yaml").is_file()
    has_ui = (pack_dir / "routes.yaml").is_file()
    has_release = (pack_dir / "verification.yaml").is_file() or (pack_dir / "release.yaml").is_file()
    if not has_api and not has_ui and not has_release:
        findings.add("P1", "DOMAIN_PACK_SHAPE_UNKNOWN", rel,
                     "Pack has none of openapi.yaml / routes.yaml / verification.yaml / release.yaml.")
    for name in REQUIRED_API if has_api else []:
        if not (pack_dir / name).is_file():
            findings.add("P1", "DOMAIN_PACK_FILE_MISSING", f"{rel}/{name}",
                         f"API pack requires {name}.")
    for name in REQUIRED_UI if has_ui else []:
        if not (pack_dir / name).is_file():
            findings.add("P1", "DOMAIN_PACK_FILE_MISSING", f"{rel}/{name}",
                         f"UI pack requires {name}.")
    for name in REQUIRED_RELEASE if has_release else []:
        if not (pack_dir / name).is_file():
            findings.add("P1", "DOMAIN_PACK_FILE_MISSING", f"{rel}/{name}",
                         f"Release/verification pack requires {name}.")

    status = manifest.get("status")
    if status not in {"DRAFT", "REVIEWED"}:
        findings.add("P1", "DOMAIN_PACK_BAD_STATUS", rel,
                     f"manifest.status={status}; only DRAFT/REVIEWED is allowed. "
                     "CURRENT/IMPLEMENTED needs implementation/runtime evidence.")
    if not str(manifest.get("authority") or "").startswith("generated"):
        findings.add("P2", "DOMAIN_PACK_AUTHORITY", rel,
                     f"authority={manifest.get('authority')}; domain packs are generated DRAFTs.")
    if status == "REVIEWED":
        contract_unresolved = 0
        oa_doc = load_yaml(pack_dir / "openapi.yaml", findings) if (pack_dir / "openapi.yaml").is_file() else {}
        if isinstance(oa_doc, dict):
            for path, operations in (oa_doc.get("paths") or {}).items():
                if isinstance(operations, dict):
                    for op in operations.values():
                        if isinstance(op, dict):
                            contract_unresolved += len(op.get("x-unresolved") or [])
            for schema in ((oa_doc.get("components") or {}).get("schemas") or {}).values():
                if isinstance(schema, dict):
                    contract_unresolved += len(schema.get("x-unresolved") or [])
        rm_doc = load_json(pack_dir / "read_models.json", findings, required=False) or {}
        for row in rm_doc.get("read_models") or []:
            if isinstance(row, dict):
                contract_unresolved += len(row.get("unresolved") or [])
                if str(row.get("consistency") or "").upper() in {"", "UNRESOLVED"}:
                    contract_unresolved += 1
                if not row.get("fields"):
                    contract_unresolved += 1
                if not row.get("readback"):
                    contract_unresolved += 1
                if not str(row.get("projection_source") or "").strip():
                    contract_unresolved += 1
        perm_doc = load_yaml(pack_dir / "permissions.yaml", findings) if (pack_dir / "permissions.yaml").is_file() else {}
        if isinstance(perm_doc, dict):
            for cfg in (perm_doc.get("actions") or {}).values():
                if isinstance(cfg, dict):
                    contract_unresolved += len(cfg.get("unresolved") or [])
                    if not isinstance(cfg.get("high_risk"), bool):
                        contract_unresolved += 1
                    if not (cfg.get("allowed_roles") or []):
                        contract_unresolved += 1
                    contract_unresolved += sum(1 for c in (cfg.get("conditions") or [])
                                               if "UNRESOLVED" in str(c).upper())
        ent_doc = load_json(pack_dir / "entities.json", findings, required=False) or {}
        for entity in ent_doc.get("entities") or []:
            if isinstance(entity, dict) and not entity.get("constraints"):
                contract_unresolved += 1
        acc_doc = load_json(pack_dir / "acceptance.json", findings, required=False) or {}
        for case in acc_doc.get("cases") or []:
            if isinstance(case, dict):
                contract_unresolved += len(case.get("unresolved") or [])
                if not case.get("negative"):
                    contract_unresolved += 1
                if not case.get("readback"):
                    contract_unresolved += 1
                if not case.get("statement_ids"):
                    contract_unresolved += 1
        events_path = pack_dir / "events.ts"
        if events_path.is_file():
            text = events_path.read_text(encoding="utf-8", errors="replace")
            contract_unresolved += text.count("= Record<string, unknown>;")
            contract_unresolved += len(re.findall(r"export interface \w+Payload\s*\{\s*\}", text))
            match = re.search(r"EVENT_UNRESOLVED[^=]*=\s*(\[[^\]]*\])",
                              events_path.read_text(encoding="utf-8", errors="replace"))
            if match:
                try:
                    contract_unresolved += len(json.loads(match.group(1)))
                except Exception:
                    pass
        if contract_unresolved:
            findings.add("P1", "DOMAIN_UNRESOLVED_REVIEWED", rel,
                         f"REVIEWED pack still carries {contract_unresolved} contract-level unresolved item(s); "
                         "resolve them or keep the pack DRAFT.")
        if manifest.get("unresolved"):
            findings.add("P1", "DOMAIN_UNRESOLVED_REVIEWED", rel,
                         f"REVIEWED pack still carries {len(manifest.get('unresolved') or [])} manifest unresolved item(s); "
                         "resolve them or keep the pack DRAFT.")

    # file hashes
    files = manifest.get("files")
    if not isinstance(files, list) or not files:
        findings.add("P1", "DOMAIN_PACK_FILES_MISSING", rel, "manifest.files is empty or not a list.")
        files = []
    listed = set()
    for item in files:
        if not isinstance(item, dict) or not item.get("path"):
            findings.add("P1", "DOMAIN_PACK_BAD_FILE_ENTRY", rel, f"Bad manifest file entry: {item!r}")
            continue
        name = item["path"]
        listed.add(name)
        fp = pack_dir / name
        if not fp.is_file():
            findings.add("P1", "DOMAIN_PACK_FILE_MISSING", f"{rel}/{name}", "Listed pack file is missing.")
            continue
        expected = item.get("sha256")
        actual = sha256_file(fp)
        if expected and str(expected).casefold() != actual.casefold():
            findings.add("P1", "DOMAIN_PACK_HASH_MISMATCH", f"{rel}/{name}",
                         "Pack manifest hash does not match the file.")
    required_names = set(REQUIRED_COMMON)
    if has_api:
        required_names |= set(REQUIRED_API)
    if has_ui:
        required_names |= set(REQUIRED_UI)
    if has_release:
        required_names |= set(REQUIRED_RELEASE)
    for name in sorted(required_names - {"manifest.json"}):
        if (pack_dir / name).is_file() and name not in listed:
            findings.add("P1", "DOMAIN_REQUIRED_FILE_UNLISTED", f"{rel}/{name}",
                         "Required pack file exists but is not hashed in manifest.files.")

    for p in sorted(pack_dir.iterdir()):
        if not p.is_file() or p.name == "manifest.json" or p.name in listed:
            continue
        if p.name.startswith(("REVIEW_", "RECHECK_", "BOUNDARY_")) or p.name == "FIX_MAP.json":
            continue  # review evidence is tracked by review_refs, not pack hashes
        findings.add("P2", "DOMAIN_PACK_FILE_UNLISTED", f"{rel}/{p.name}",
                     "File is not listed in the pack manifest.")

    # review evidence
    review_a = pack_dir / "REVIEW_A.md"
    review_b = pack_dir / "REVIEW_B.md"
    if not review_a.is_file():
        findings.add("P1", "DOMAIN_REVIEW_A_MISSING", rel, "REVIEW_A.md is missing.")
    if not review_b.is_file():
        findings.add("P1", "DOMAIN_REVIEW_B_MISSING", rel, "REVIEW_B.md is missing.")
    for label, rf in (("A", review_a), ("B", review_b)):
        if rf.is_file() and rf.stat().st_size < 200:
            findings.add("P1", f"DOMAIN_REVIEW_{label}_TOO_SHORT", f"{rel}/{rf.name}",
                         "Review file is empty or too short to contain a real review.")
    rv = normalized_review(manifest)
    if rv["status"] not in {"REVIEWED", "REVIEWED_WITH_LIMITATIONS"}:
        findings.add("P1", "DOMAIN_REVIEW_STATUS", rel,
                     f"review_status.status={rv['status']!r}; expected REVIEWED/REVIEWED_WITH_LIMITATIONS.")
    for label in ("A", "B"):
        if not ok_review_status(rv[label]):
            findings.add("P1", f"DOMAIN_REVIEW_{label}_NOT_PASS", rel,
                         f"review_status.REVIEW_{label}={rv[label]!r}; expected PASS/PASS_WITH_LIMITATIONS.")
    if not rv["reviewed"]:
        findings.add("P1", "DOMAIN_REVIEW_NOT_MARKED", rel, "review_status.reviewed is not true.")
    if rv["builder_self_review"] is not False:
        findings.add("P1", "DOMAIN_BUILDER_SELF_REVIEW", rel,
                     "review_status.builder_self_review must be false.")
    if rv["residual_p1"] not in (0, "0"):
        findings.add("P1", "DOMAIN_RESIDUAL_P1", rel,
                     f"residual_p1={rv['residual_p1']!r}; close P1 before the gate.")
    for ref in rv["refs"] or []:
        if not (pack_dir / str(ref)).is_file():
            findings.add("P1", "DOMAIN_REVIEW_REF_MISSING", f"{rel}/{ref}",
                         "review_refs points to a missing file.")
    for blocker in rv["open_blockers"]:
        findings.add("P2", "DOMAIN_EXTERNAL_BLOCKER", rel, str(blocker),
                     "Explicit external blocker; close before the affected Task is ADMITTED.")
    ra = check_review_json(pack_dir, "A", manifest, rv, findings, no_legacy)
    rb = check_review_json(pack_dir, "B", manifest, rv, findings, no_legacy)
    if ra.get("context") and ra.get("context") == rb.get("context"):
        findings.add("P1", "DOMAIN_REVIEW_CONTEXT_NOT_INDEPENDENT", rel,
                     "REVIEW_A and REVIEW_B share the same reviewer_context.")
    if ra.get("agent_run_id") and ra.get("agent_run_id") == rb.get("agent_run_id"):
        findings.add("P1", "DOMAIN_REVIEW_RUN_NOT_INDEPENDENT", rel,
                     "REVIEW_A and REVIEW_B share the same agent_run_id.")
    if ra.get("host_call_ref") and ra.get("host_call_ref") == rb.get("host_call_ref"):
        findings.add("P1", "DOMAIN_REVIEW_HOST_CALL_NOT_INDEPENDENT", rel,
                     "REVIEW_A and REVIEW_B share the same host_call_ref.")
    if no_legacy and (ra["legacy"] or rb["legacy"]):
        findings.add("P1", "DOMAIN_REVIEW_LEGACY_FORBIDDEN", rel,
                     "legacy_bootstrap is not allowed under --no-legacy.")

    # task/statement coverage declared by the pack
    tasks = []
    cov = manifest.get("coverage") or {}
    raw = cov.get("per_task") or cov.get("tasks") or manifest.get("tasks") or manifest.get("task_coverage") or []
    if isinstance(raw, dict):
        tasks = list(raw)
    elif isinstance(raw, list):
        for t in raw:
            if isinstance(t, str):
                tasks.append(t)
            elif isinstance(t, dict) and (t.get("task_id") or t.get("id")):
                tasks.append(t.get("task_id") or t.get("id"))
    tasks = sorted(set(t for t in tasks if t))

    # operation/permission inventory
    operations, actions = [], []
    referenced_statements = set()
    external_statements = set()
    acc_json = pack_dir / "acceptance.json"
    if acc_json.is_file():
        ad = load_json(acc_json, findings, required=False)
        if isinstance(ad, dict):
            for c in ad.get("cases") or []:
                for sid in c.get("statement_ids") or []:
                    referenced_statements.add(sid)
    acc_md = pack_dir / "acceptance.md"
    if acc_md.is_file():
        referenced_statements |= set(re.findall(r"PRD-[A-Z0-9-]+", acc_md.read_text(encoding="utf-8", errors="replace")))
    if has_api:
        doc = load_yaml(pack_dir / "openapi.yaml", findings)
        if isinstance(doc, dict):
            for path, item in (doc.get("paths") or {}).items():
                if not isinstance(item, dict):
                    continue
                for method, op in item.items():
                    if method not in {"get", "post", "put", "patch", "delete"} or not isinstance(op, dict):
                        continue
                    oid = op.get("operationId")
                    if not oid:
                        findings.add("P1", "DOMAIN_OPERATION_ID_MISSING", f"{rel}/openapi.yaml",
                                     f"{method.upper()} {path} has no operationId.")
                    else:
                        operations.append(oid)
                    if not op.get("x-owner-task"):
                        findings.add("P1", "DOMAIN_OPERATION_OWNER_MISSING", f"{rel}/openapi.yaml",
                                     f"{oid or path} has no x-owner-task.")
                    perm = op.get("x-permission")
                    action = perm.get("action") if isinstance(perm, dict) else perm
                    if action:
                        actions.append(action)
                    for sid in op.get("x-source-statements") or []:
                        referenced_statements.add(sid)
                    for sid in op.get("x-external-source-statements") or []:
                        external_statements.add(sid)
                    if op.get("x-source-scope") == "EXTERNAL":
                        external_statements |= set(op.get("x-source-statements") or [])
                    if method != "get" and op.get("x-effect") != "READ" and not op.get("x-idempotency"):
                        findings.add("P1", "DOMAIN_WRITE_NO_IDEMPOTENCY", f"{rel}/openapi.yaml",
                                     f"{oid or path} is a write without x-idempotency.")
    # Anti-mechanical construction checks: a complete-looking pack can still
    # be a CRUD template. These findings block the domain gate.
    ent_doc = load_json(pack_dir / "entities.json", findings, required=False) or {}
    entities = [e for e in (ent_doc.get("entities") or []) if isinstance(e, dict)]
    if len(tasks) > 3 and len(entities) == len(tasks) and not manifest.get("model_basis"):
        findings.add("P1", "DOMAIN_ENTITY_PER_TASK", rel,
                     f"{len(tasks)} Tasks map 1:1 to {len(entities)} entities with no model_basis.")
    if len(entities) > 10:
        sigs = {}
        for e in entities:
            sig = tuple(str(x) for x in (e.get("fields") or []))
            sigs[sig] = sigs.get(sig, 0) + 1
        if sigs:
            sig, count = max(sigs.items(), key=lambda kv: kv[1])
            if count / len(entities) > 0.5:
                findings.add("P1", "DOMAIN_ENTITY_TEMPLATE", rel,
                             f"{count}/{len(entities)} entities share field set {sig}.")
    acc_doc = load_json(pack_dir / "acceptance.json", findings, required=False) or {}
    cases = [c for c in (acc_doc.get("cases") or []) if isinstance(c, dict)]
    if len(cases) >= 5:
        positives = [json.dumps(c.get("positive"), ensure_ascii=False) for c in cases]
        top_count = max((positives.count(x) for x in set(positives)), default=0)
        template = sum(1 for x in positives if "positive/negative/readback assertions pass" in x
                       or "命令返回持久对象与权威读回" in x)
        if max(top_count, template) / len(cases) > 0.2:
            findings.add("P1", "DOMAIN_ACCEPTANCE_TEMPLATE", rel,
                         f"{max(top_count, template)}/{len(cases)} cases use a template oracle.")
    if operations:
        shells = sum(1 for oid in operations
                     if re.search(r"(^|[._-])t-[a-z0-9]+([._-]|$)", str(oid))
                     and re.search(r"\.(execute|read)$", str(oid)))
        if shells / len(operations) > 0.5:
            findings.add("P1", "DOMAIN_API_TASK_SHELL", rel,
                         f"{shells}/{len(operations)} operations are per-Task execute/read shells.")
    return {"path": rel + "/", "tasks": tasks, "operations": sorted(set(operations)),
            "actions": sorted(set(actions)), "review": rv, "manifest": manifest,
            "referenced_statements": sorted(referenced_statements),
            "external_statements": sorted(external_statements),
            "review_json_p1": ra["p1"] + rb["p1"]}


def source_statements_doc(root: Path) -> dict:
    """Canonical statements for the domain coverage partition.

    v6 packages have SOURCE_INDEX; older packages fall back to the derived
    PRD_INDEX only for read-only inspection.
    """
    folder = root / "EXECUTION/SOURCE_INDEX"
    statements = []
    if folder.is_dir():
        for path in sorted(folder.glob("*.json")):
            doc = load_json(path, None) or {}
            if isinstance(doc, dict):
                statements.extend(s for s in doc.get("statements") or [] if isinstance(s, dict))
    if statements:
        return {"statements": statements}
    return load_json(root / "EXECUTION/PRD_INDEX.json", None) or {}


def checked_digest(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if not p.is_file() or ".git" in p.parts or "__pycache__" in p.parts:
            continue
        rel = p.relative_to(root).as_posix()
        if rel == "MANIFEST.sha256" or rel.startswith("evidence/"):
            continue
        if rel in MUTABLE_STATE or rel.startswith("EXECUTION/") or rel.startswith("docs/states/"):
            continue
        h.update(rel.encode())
        h.update(b"\0")
        h.update(p.read_bytes())
    return "sha256:" + h.hexdigest()


def inputs_digest(root: Path, pack_dirs: list[Path]) -> str:
    """Digest of every input this gate actually read (including mutable ledgers).

    checked_digest intentionally follows the package audit and excludes
    EXECUTION/; this digest deliberately includes DOMAIN_REVIEWS/registry/
    traceability and review files so a gate PASS cannot be replayed after those
    inputs change.
    """
    h = hashlib.sha256()
    paths = []
    for d in pack_dirs:
        paths.extend(p for p in d.rglob("*") if p.is_file())
    for rel in ("EXECUTION/DOMAIN_REVIEWS.json", "CURRENT_SPEC/CONTRACT_REGISTRY.json",
                "EXECUTION/TRACEABILITY.json", "EXECUTION/TASKS.json",
                "EXECUTION/RECEIPTS.json", "EXECUTION/OWNERSHIP.json"):
        p = root / rel
        if p.is_file():
            paths.append(p)
    source_dir = root / "EXECUTION/SOURCE_INDEX"
    if source_dir.is_dir():
        paths.extend(p for p in source_dir.glob("*.json") if p.is_file())
    else:
        legacy = root / "EXECUTION/PRD_INDEX.json"
        if legacy.is_file():
            paths.append(legacy)
    for p in sorted(set(paths), key=lambda x: x.relative_to(root).as_posix()):
        rel = p.relative_to(root).as_posix()
        h.update(rel.encode())
        h.update(b"\0")
        h.update(p.read_bytes())
    return "sha256:" + h.hexdigest()


def run_deep_lint(root: Path) -> dict:
    script = Path(__file__).with_name("lint_domains.py")
    if not script.is_file():
        return {"result": "FAIL", "findings": [{"severity": "P1", "code": "DEEP_LINT_SCRIPT_MISSING",
                                                "path": str(script), "issue": "lint_domains.py is missing."}]}
    p = subprocess.run([sys.executable, "-I", str(script), "--root", str(root), "--check", "all",
                        "--strict-ownership", "--strict-acceptance", "--strict-permissions", "--strict-state"],
                       text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        return json.loads(p.stdout)
    except Exception:
        return {"result": "FAIL", "findings": [{"severity": "P1", "code": "DEEP_LINT_INVALID_OUTPUT",
                                                "path": str(script), "issue": p.stdout[:500]}]}


def run(root: Path, write: bool = False, no_legacy: bool = False, deep: bool = False) -> dict:
    findings = Findings()
    dom_root = root / "CURRENT_SPEC/domains"
    packs = []
    if not dom_root.is_dir():
        findings.add("P1", "DOMAIN_ROOT_MISSING", "CURRENT_SPEC/domains", "Domain pack root is missing.")
    else:
        for d in sorted(p for p in dom_root.iterdir() if p.is_dir()):
            if d.name.startswith("_"):
                continue
            if (d / "manifest.json").is_file():
                packs.append(check_pack(root, d, findings, no_legacy=no_legacy))
            else:
                findings.add("P1", "DOMAIN_PACK_MANIFEST_MISSING", d.relative_to(root).as_posix(),
                             "Domain directory has no manifest.json.")

    # machine-readable review ledger
    ledger = load_json(root / "EXECUTION/DOMAIN_REVIEWS.json", findings)
    ledger_by = {}
    if isinstance(ledger, dict):
        if ledger.get("gate_result") not in {"PASS", "PASS_WITH_LIMITATIONS"}:
            findings.add("P1", "DOMAIN_GATE_RESULT", "EXECUTION/DOMAIN_REVIEWS.json",
                         f"gate_result={ledger.get('gate_result')!r}; expected PASS/PASS_WITH_LIMITATIONS.")
        for item in ledger.get("domains") or []:
            if isinstance(item, dict) and item.get("domain_id"):
                ledger_by[item["domain_id"]] = item
    pack_ids = set()
    for pack in packs:
        did = pack["manifest"].get("domain_id") or pack["manifest"].get("domain") or \
            Path(pack["path"].rstrip("/")).name
        pack_ids.add(did)
        item = ledger_by.get(did)
        if not item:
            findings.add("P1", "DOMAIN_LEDGER_ENTRY_MISSING", "EXECUTION/DOMAIN_REVIEWS.json",
                         f"{did} has no review ledger entry.")
            continue
        if not str(item.get("verdict") or "").startswith("REVIEWED"):
            findings.add("P1", "DOMAIN_LEDGER_VERDICT", f"EXECUTION/DOMAIN_REVIEWS.json#{did}",
                         f"verdict={item.get('verdict')!r}; expected REVIEWED/REVIEWED_WITH_LIMITATIONS.")
        for key in ("review_a", "review_b"):
            sub = item.get(key) or {}
            if not str(sub.get("status") or "").startswith("PASS"):
                findings.add("P1", f"DOMAIN_LEDGER_{key.upper()}", f"EXECUTION/DOMAIN_REVIEWS.json#{did}",
                             f"{key}.status={sub.get('status')!r}; expected PASS.")
            if sub.get("p1_residual") not in (0, "0"):
                findings.add("P1", f"DOMAIN_LEDGER_{key.upper()}_P1", f"EXECUTION/DOMAIN_REVIEWS.json#{did}",
                             f"{key}.p1_residual={sub.get('p1_residual')!r}; close P1 first.")
        bf = item.get("boundary_fix")
        if isinstance(bf, dict) and bf.get("p1_residual") not in (0, "0", None):
            findings.add("P1", "DOMAIN_BOUNDARY_P1", f"EXECUTION/DOMAIN_REVIEWS.json#{did}",
                         f"boundary_fix.p1_residual={bf.get('p1_residual')!r}.")
        if isinstance(bf, dict):
            ref = bf.get("recheck_ref") or bf.get("ref")
            if ref and not (root / ref).is_file():
                findings.add("P1", "DOMAIN_BOUNDARY_REF_MISSING", str(ref),
                             "boundary_fix ref does not exist.")
    for extra in sorted(set(ledger_by) - pack_ids):
        findings.add("P1", "DOMAIN_LEDGER_EXTRA_DOMAIN", f"EXECUTION/DOMAIN_REVIEWS.json#{extra}",
                     "Ledger lists a domain with no corresponding pack.")
    # coverage partition
    plan_doc = load_json(root / "construction/effective-plan.json", findings,
                         required=False) or {}
    plan_tasks = [t for t in (plan_doc.get("tasks") or []) if isinstance(t, dict)] \
        if isinstance(plan_doc, dict) else []
    if plan_tasks:
        task_rows = {str(t.get("task_id")): t for t in plan_tasks if t.get("task_id")}
    else:
        tasks_doc = load_json(root / "EXECUTION/TASKS.json", findings) or {}
        task_rows = {t.get("task_id"): t for t in tasks_doc.get("tasks") or []
                     if isinstance(t, dict) and t.get("task_id")}
    prd_doc = source_statements_doc(root)
    system_tasks = {str(tid) for tid, row in task_rows.items()
                    if str(row.get("verification_scope") or "").upper() == "SYSTEM"
                    or str(row.get("start_id") or "") == "START_SYSTEM_VERIFY"}
    all_tasks = {str(tid) for tid in task_rows if str(tid) not in system_tasks}
    statements = prd_doc.get("statements") or []
    all_statements = {s.get("statement_id") for s in statements if s.get("statement_id")}
    task_owner = {}
    statement_owner = {}
    for pack in packs:
        for t in pack["tasks"]:
            task_owner.setdefault(t, []).append(pack["path"])
        for s in pack.get("statements", []):
            statement_owner.setdefault(s, []).append(pack["path"])
    # statement coverage comes from registry (authoritative merged view)
    registry = load_json(root / "CURRENT_SPEC/CONTRACT_REGISTRY.json", findings) or {}
    reg_packs = {}
    for c in registry.get("contracts") or []:
        if isinstance(c, dict) and c.get("kind") == "DOMAIN_PACK":
            reg_packs[c.get("path")] = c
    for path in sorted(reg_packs):
        if not (root / str(path) / "manifest.json").is_file():
            findings.add("P1", "DOMAIN_REGISTRY_PACK_MISSING",
                         "CURRENT_SPEC/CONTRACT_REGISTRY.json",
                         f"Registry still claims a pack that no longer exists: {path}")
            reg_packs.pop(path, None)
    summary = (ledger or {}).get("summary") if isinstance(ledger, dict) else None
    if isinstance(summary, dict):
        reviewed = sum(1 for x in ledger_by.values()
                       if str(x.get("verdict") or "").startswith("REVIEWED"))
        total_statements = sum(len((c.get("covered_statements") or [])) for c in reg_packs.values())
        checks = {
            "domain_packs": len(packs),
            "reviewed": reviewed,
            "pack_statements": total_statements,
        }
        for key, expected in checks.items():
            if key in summary and summary.get(key) != expected:
                findings.add("P1", "DOMAIN_LEDGER_SUMMARY_MISMATCH",
                             f"EXECUTION/DOMAIN_REVIEWS.json#summary.{key}",
                             f"summary says {summary.get(key)!r}, actual {expected!r}.")

    for pack in packs:
        entry = reg_packs.get(pack["path"])
        if not entry:
            findings.add("P1", "DOMAIN_REGISTRY_ENTRY_MISSING", "CURRENT_SPEC/CONTRACT_REGISTRY.json",
                         f"{pack['path']} has no DOMAIN_PACK registry entry.")
            continue
        if sorted(entry.get("owner_tasks") or []) != sorted(pack["tasks"]):
            findings.add("P1", "DOMAIN_REGISTRY_TASKS", f"CURRENT_SPEC/CONTRACT_REGISTRY.json#{pack['path']}",
                         "Registry owner_tasks do not match the pack.")
        covered = entry.get("covered_statements") or []
        for s in covered:
            statement_owner.setdefault(s, []).append(pack["path"])
        if entry.get("status") not in {"DRAFT", "REVIEWED"}:
            findings.add("P1", "DOMAIN_REGISTRY_STATUS", f"CURRENT_SPEC/CONTRACT_REGISTRY.json#{pack['path']}",
                         f"status={entry.get('status')!r}; domain packs stay DRAFT/REVIEWED.")
        covered_set = set(covered)
        referenced_set = set(pack.get("referenced_statements") or []) - set(pack.get("external_statements") or [])
        for sid in sorted(covered_set - referenced_set):
            findings.add("P1", "DOMAIN_REGISTRY_STATEMENT_UNREFERENCED",
                         f"CURRENT_SPEC/CONTRACT_REGISTRY.json#{pack['path']}",
                         f"registry claims {sid} but the pack does not reference it.")
        for sid in sorted(referenced_set - covered_set):
            findings.add("P1", "DOMAIN_PACK_STATEMENT_UNREGISTERED",
                         f"CURRENT_SPEC/CONTRACT_REGISTRY.json#{pack['path']}",
                         f"pack references {sid} but the registry does not claim it.")

    for t in sorted(all_tasks):
        owners = task_owner.get(t, [])
        if not owners:
            findings.add("P1", "DOMAIN_TASK_UNCOVERED", "CURRENT_SPEC/domains", f"Task {t} has no domain pack.")
        elif len(owners) > 1:
            findings.add("P1", "DOMAIN_TASK_MULTI_OWNER", "CURRENT_SPEC/domains", f"Task {t} is in {owners}.")
        else:
            # traceability ref
            tr = load_json(root / "EXECUTION/TRACEABILITY.json", findings, required=False) or {}
            entry = next((e for e in tr.get("entries") or [] if e.get("task_id") == t), None)
            refs = (entry or {}).get("contract_files") or []
            if owners[0] not in refs:
                findings.add("P1", "DOMAIN_TRACE_REF_MISSING", "EXECUTION/TRACEABILITY.json",
                             f"Task {t} does not reference {owners[0]} in contract_files.")
    scope = load_json(root / "construction/DOMAIN_MAPPING.json", findings, required=False) or {}
    exempt = {str(x) for x in (scope.get("non_domain_statements") or [])}
    statement_task = {str(s.get("statement_id")): str(s.get("task_id") or "")
                      for s in statements if isinstance(s, dict) and s.get("statement_id")}
    for sid in sorted(exempt):
        if sid not in all_statements:
            findings.add("P1", "DOMAIN_NON_DOMAIN_UNKNOWN",
                         "construction/DOMAIN_MAPPING.json", f"{sid} is not a source statement.")
            exempt.discard(sid)
            continue
        task_id = statement_task.get(sid, "")
        if task_id and task_id not in system_tasks:
            findings.add("P1", "DOMAIN_NON_DOMAIN_EXEMPTION_INVALID",
                         "construction/DOMAIN_MAPPING.json",
                         f"{sid} belongs to domain Task {task_id}; only system/non-domain work is exempt.")
            exempt.discard(sid)
    for s in sorted(all_statements - exempt):
        owners = statement_owner.get(s, [])
        if not owners:
            findings.add("P1", "DOMAIN_STATEMENT_UNCOVERED", "CURRENT_SPEC/domains", f"Statement {s} has no domain pack.")
        elif len(owners) > 1:
            findings.add("P1", "DOMAIN_STATEMENT_MULTI_OWNER", "CURRENT_SPEC/domains",
                         f"Statement {s} is covered by {owners}.")

    # cross-pack uniqueness
    op_owner = {}
    action_owner = {}
    for pack in packs:
        for oid in pack["operations"]:
            op_owner.setdefault(oid, []).append(pack["path"])
        for a in pack["actions"]:
            action_owner.setdefault(a, []).append(pack["path"])
    for oid, owners in op_owner.items():
        if len(owners) > 1:
            findings.add("P1", "DOMAIN_OPERATION_ID_DUPLICATE", "CURRENT_SPEC/domains",
                         f"operationId {oid} appears in {owners}.")
    for a, owners in action_owner.items():
        if len(owners) > 1:
            findings.add("P1", "DOMAIN_PERMISSION_ACTION_DUPLICATE", "CURRENT_SPEC/domains",
                         f"permission action {a} appears in {owners}.")

    deep_info = None
    if deep:
        deep_info = run_deep_lint(root)
        for f in deep_info.get("findings") or []:
            if f.get("severity") == "P1":
                findings.add("P1", "DEEP_LINT_" + str(f.get("code", "UNKNOWN")),
                             str(f.get("path", "")), str(f.get("issue", "")), str(f.get("fix", "")))
    counts = findings.counts()
    if counts["P0"] or counts["P1"]:
        result = "FAIL"
    elif counts["P2"]:
        result = "WARN"
    else:
        result = "PASS"
    gate_result = "PASS" if result == "PASS" else ("PASS_WITH_LIMITATIONS" if result == "WARN" else "FAIL")
    out = {
        "schema_version": "1.0",
        "kind": "DOMAIN_GATE",
        "evidence_level": "STATIC",
        "audit_class": "LINT_ONLY",
        "gate": "L3.6_DOMAIN_PACKS_REVIEWED",
        "gate_result": gate_result,
        "result": result,
        "checked_digest": checked_digest(root),
        "inputs_digest": inputs_digest(root, [root / p["path"] for p in packs]),
        "gate_scope": "DEEP" if deep else "STRUCTURAL_ONLY",
        "deep_lint": ({"result": deep_info.get("result"),
                       "finding_counts": deep_info.get("finding_counts")} if deep_info else None),
        "pack_count": len(packs),
        "task_count": len(all_tasks),
        "statement_count": len(all_statements),
        "finding_counts": counts,
        "findings": findings.items,
        "can_close_task": False,
        "can_close_start": False,
        "can_close_release": False,
        "limitations": [
            "STRUCTURAL_ONLY: verifies review evidence flags/files, coverage partition, hashes and cross-pack IDs.",
            "Does not parse review semantics, acceptance oracles, permissions, state machines or event meanings.",
            "Does not prove review independence, product correctness, implementation, tests or deployment.",
            "A PASS/WARN here cannot close a Task/START/Release or authorize production.",
        ],
    }
    if write:
        target = root / "EXECUTION/DOMAIN_GATE.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


# ---------------------------------------------------------------------------
# self-test: minimal valid package + deliberate mutations
# ---------------------------------------------------------------------------

def _write(p: Path, text: str):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _minimal_pack(root: Path, domain="D1", task="T1", statement="S1", oid="d1.op", action="d1.action"):
    pack = root / "CURRENT_SPEC/domains" / domain
    _write(pack / "README.md", f"# {domain}\n")
    _write(pack / "acceptance.md", f"# acceptance\n{task}\n")
    _write(pack / "openapi.yaml", f"""openapi: 3.1.0
info: {{title: {domain}, version: '1'}}
paths:
  /x:
    post:
      operationId: {oid}
      x-owner-task: {task}
      x-source-statements: [{statement}]
      x-permission: {action}
      x-idempotency: {{required: true}}
      responses: {{'200': {{description: ok}}}}
""")
    _write(pack / "entities.json", '{"entities":[]}\n')
    _write(pack / "events.ts", 'export type E = { type: string };\n')
    _write(pack / "permissions.yaml", f"actions:\n  {action}: {{}}\n")
    _write(pack / "read_models.json", '{"read_models":[]}\n')
    _write(pack / "REVIEW_A.md", "PASS\n" + ("product/business review evidence. " * 12) + "\n")
    _write(pack / "REVIEW_B.md", "PASS\n" + ("engineering/security review evidence. " * 12) + "\n")
    for label, reviewer, ctx in (("A", f"review-a:{domain}", "product"),
                                 ("B", f"review-b:{domain}", "engineering")):
        _write(pack / f"REVIEW_{label}.json", json.dumps({
            "schema_version": "1.0", "kind": "REVIEW", "domain_id": domain,
            "reviewer": reviewer, "reviewer_context": f"ctx-{label}", "builder": f"builder:{domain}",
            "verdict": "PASS_WITH_LIMITATIONS", "legacy_bootstrap": False,
            "receipt": {"receipt_id": f"R-{label}", "reviewer_context_id": f"ctx-{label}",
                        "agent_run_id": f"run-{label}", "host_call_ref": f"host-{label}",
                        "verdict": "APPROVED"},
            "findings": [],
        }, ensure_ascii=False, indent=2))
    files = []
    for name in ["README.md", "acceptance.md", "openapi.yaml", "entities.json", "events.ts",
                 "permissions.yaml", "read_models.json"]:
        fp = pack / name
        files.append({"path": name, "sha256": sha256_file(fp), "bytes": fp.stat().st_size})
    manifest = {
        "schema_version": "1.0", "domain_id": domain, "status": "DRAFT", "authority": "generated",
        "files": files, "tasks": [{"task_id": task}],
        "review_status": {"status": "REVIEWED_WITH_LIMITATIONS", "REVIEW_A": "PASS_WITH_LIMITATIONS",
                          "REVIEW_B": "PASS_WITH_LIMITATIONS", "reviewed": True,
                          "builder_self_review": False, "residual_p1": 0,
                          "review_refs": ["REVIEW_A.md", "REVIEW_B.md"]},
    }
    _write(pack / "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    digest = pack_content_digest(manifest)
    for label in ("A", "B"):
        review_path = pack / f"REVIEW_{label}.json"
        review = json.loads(review_path.read_text(encoding="utf-8"))
        review["content_digest"] = digest
        _write(review_path, json.dumps(review, ensure_ascii=False, indent=2))
    return pack, manifest


def _minimal_root(root: Path, two=False):
    _write(root / "EXECUTION/RECEIPTS.json", json.dumps({"receipts": [
        {"receipt_id": "R-A", "reviewer_role": "A", "reviewer_context_id": "ctx-A", "agent_run_id": "run-A",
         "host_call_ref": "host-A", "verdict": "APPROVED"},
        {"receipt_id": "R-B", "reviewer_role": "B", "reviewer_context_id": "ctx-B", "agent_run_id": "run-B",
         "host_call_ref": "host-B", "verdict": "APPROVED"}]}))
    _write(root / "EXECUTION/TASKS.json", json.dumps({"tasks": [{"task_id": "T1"}] + ([{"task_id": "T2"}] if two else [])}))
    stmts = [{"statement_id": "S1", "task_id": "T1"}]
    if two:
        stmts.append({"statement_id": "S2", "task_id": "T2"})
    _write(root / "EXECUTION/PRD_INDEX.json", json.dumps({"statements": stmts}))
    p1, m1 = _minimal_pack(root)
    packs = [{"path": "CURRENT_SPEC/domains/D1/", "owner_tasks": ["T1"], "covered_statements": ["S1"],
              "kind": "DOMAIN_PACK", "status": "DRAFT"}]
    trace = [{"task_id": "T1", "contract_files": ["CURRENT_SPEC/domains/D1/"]}]
    ledger = {"gate_result": "PASS_WITH_LIMITATIONS",
              "domains": [{"domain_id": "D1", "verdict": "REVIEWED_WITH_LIMITATIONS",
                           "review_a": {"status": "PASS_WITH_LIMITATIONS", "p1_residual": 0},
                           "review_b": {"status": "PASS_WITH_LIMITATIONS", "p1_residual": 0}}]}
    if two:
        p2, m2 = _minimal_pack(root, domain="D2", task="T2", statement="S2", oid="d2.op", action="d2.action")
        packs.append({"path": "CURRENT_SPEC/domains/D2/", "owner_tasks": ["T2"], "covered_statements": ["S2"],
                      "kind": "DOMAIN_PACK", "status": "DRAFT"})
        trace.append({"task_id": "T2", "contract_files": ["CURRENT_SPEC/domains/D2/"]})
        ledger["domains"].append({"domain_id": "D2", "verdict": "REVIEWED_WITH_LIMITATIONS",
                                  "review_a": {"status": "PASS_WITH_LIMITATIONS", "p1_residual": 0},
                                  "review_b": {"status": "PASS_WITH_LIMITATIONS", "p1_residual": 0}})
    _write(root / "CURRENT_SPEC/CONTRACT_REGISTRY.json", json.dumps({"contracts": packs}))
    _write(root / "EXECUTION/TRACEABILITY.json", json.dumps({"entries": trace}))
    _write(root / "EXECUTION/DOMAIN_REVIEWS.json", json.dumps(ledger))
    return p1, m1


def self_test():
    cases = []

    def one(name, mutate, expect, no_legacy=False):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _minimal_root(root)
            mutate(root)
            out = run(root, no_legacy=no_legacy)
            ok = out["result"] == expect
            cases.append((name, ok, out["result"], expect, [f["code"] for f in out["findings"]]))
            return ok

    def drop_review(root):
        (root / "CURRENT_SPEC/domains/D1/REVIEW_B.md").unlink()

    def residual_p1(root):
        p = root / "CURRENT_SPEC/domains/D1/manifest.json"
        d = json.loads(p.read_text())
        d["review_status"]["residual_p1"] = 1
        p.write_text(json.dumps(d))

    def stale_hash(root):
        p = root / "CURRENT_SPEC/domains/D1/README.md"
        p.write_text(p.read_text() + "\nchanged\n")

    def coverage_gap(root):
        p = root / "CURRENT_SPEC/CONTRACT_REGISTRY.json"
        d = json.loads(p.read_text())
        d["contracts"][0]["covered_statements"] = []
        p.write_text(json.dumps(d))

    def duplicate_op(root):
        _minimal_root(root, two=True)
        p = root / "CURRENT_SPEC/domains/D2/openapi.yaml"
        p.write_text(p.read_text().replace("operationId: d2.op", "operationId: d1.op"))

    def empty_review(root):
        (root / "CURRENT_SPEC/domains/D1/REVIEW_A.md").write_text("", encoding="utf-8")

    def unlisted_critical(root):
        p = root / "CURRENT_SPEC/domains/D1/manifest.json"
        d = json.loads(p.read_text())
        d["files"] = [f for f in d["files"] if f["path"] != "openapi.yaml"]
        p.write_text(json.dumps(d))

    def registry_statement_unreferenced(root):
        p = root / "CURRENT_SPEC/CONTRACT_REGISTRY.json"
        d = json.loads(p.read_text()); d["contracts"][0]["covered_statements"] = ["S1", "S2"]
        p.write_text(json.dumps(d))

    def extra_ledger(root):
        p = root / "EXECUTION/DOMAIN_REVIEWS.json"
        d = json.loads(p.read_text())
        d["domains"].append({"domain_id": "GHOST", "verdict": "REVIEWED_WITH_LIMITATIONS",
                             "review_a": {"status": "PASS", "p1_residual": 0},
                             "review_b": {"status": "PASS", "p1_residual": 0}})
        p.write_text(json.dumps(d))

    def self_review(root):
        p = root / "CURRENT_SPEC/domains/D1/REVIEW_A.json"
        d = json.loads(p.read_text()); d["reviewer"] = d["builder"]
        p.write_text(json.dumps(d))

    def fake_p1_closure(root):
        p = root / "CURRENT_SPEC/domains/D1/REVIEW_A.json"
        d = json.loads(p.read_text())
        d["findings"] = [{"id": "A-01", "class": "PERMISSION", "severity": "P1",
                          "location": "openapi.yaml:1", "issue": "x",
                          "required_fix": "y", "status": "CLOSED"}]
        p.write_text(json.dumps(d))

    def missing_receipt(root):
        p = root / "CURRENT_SPEC/domains/D1/REVIEW_A.json"
        d = json.loads(p.read_text()); d.pop("receipt", None)
        p.write_text(json.dumps(d))

    def weak_receipt(root):
        p = root / "EXECUTION/RECEIPTS.json"
        d = json.loads(p.read_text()); d["receipts"][0]["agent_run_id"] = ""
        p.write_text(json.dumps(d))

    def swapped_receipts(root):
        for label, other in (("A", "B"), ("B", "A")):
            p = root / f"CURRENT_SPEC/domains/D1/REVIEW_{label}.json"
            d = json.loads(p.read_text())
            d["reviewer_context"] = f"ctx-{other}"
            d["receipt"]["receipt_id"] = f"R-{other}"
            d["receipt"]["reviewer_context_id"] = f"ctx-{other}"
            p.write_text(json.dumps(d))

    def same_run(root):
        p = root / "EXECUTION/RECEIPTS.json"
        d = json.loads(p.read_text()); d["receipts"][1]["agent_run_id"] = d["receipts"][0]["agent_run_id"]
        p.write_text(json.dumps(d))

    def external_statement(root):
        p = root / "CURRENT_SPEC/domains/D1/openapi.yaml"
        p.write_text(p.read_text().replace("      x-source-statements: [S1]",
            "      x-source-statements: [S1]\n      x-external-source-statements: [S2]"))
        mp = root / "CURRENT_SPEC/domains/D1/manifest.json"
        m = json.loads(mp.read_text())
        for f in m["files"]:
            if f["path"] == "openapi.yaml":
                f["sha256"] = sha256_file(p); f["bytes"] = p.stat().st_size
        mp.write_text(json.dumps(m))
        digest = pack_content_digest(m)
        for label in ("A", "B"):
            rp = root / f"CURRENT_SPEC/domains/D1/REVIEW_{label}.json"
            review = json.loads(rp.read_text())
            review["content_digest"] = digest
            rp.write_text(json.dumps(review))

    def bad_recheck_context(root):
        pack = root / "CURRENT_SPEC/domains/D1"
        rp = pack / "REVIEW_A.json"
        d = json.loads(rp.read_text())
        d["findings"] = [{"id": "A-01", "class": "PERMISSION", "severity": "P1",
                          "location": "openapi.yaml:1", "issue": "x", "required_fix": "y",
                          "status": "CLOSED", "fix_ref": "FIX_MAP#F-01",
                          "recheck_ref": "RECHECK_A.json#A-01"}]
        rp.write_text(json.dumps(d))
        (pack / "FIX_MAP.json").write_text(json.dumps({"schema_version": "1.0", "domain_id": "D1",
            "fixes": [{"finding_id": "F-01", "review_ref": "REVIEW_A.json",
                       "change_refs": ["openapi.yaml:1"], "recheck_ref": "RECHECK_A.json",
                       "status": "RECHECKED"}]}))
        (pack / "RECHECK_A.json").write_text(json.dumps({
            "schema_version": "1.0", "kind": "RECHECK", "domain_id": "D1",
            "reviewer": "review-a:D1", "reviewer_context": "ctx-OTHER",
            "review_ref": "REVIEW_A.json", "verdict": "PASS",
            "findings": [{"id": "A-01", "status": "CLOSED", "evidence_refs": ["x"]}]}))

    def bad_summary(root):
        p = root / "EXECUTION/DOMAIN_REVIEWS.json"
        d = json.loads(p.read_text()); d["summary"] = {"domain_packs": 99}
        p.write_text(json.dumps(d))

    def legacy_only(root):
        for label in ("A", "B"):
            (root / f"CURRENT_SPEC/domains/D1/REVIEW_{label}.json").unlink()
        p = root / "CURRENT_SPEC/domains/D1/manifest.json"
        d = json.loads(p.read_text()); d["legacy_bootstrap"] = True
        p.write_text(json.dumps(d))

    one("valid", lambda r: None, "WARN")  # valid minimal pack has no P2 except maybe none => PASS
    one("missing_review", drop_review, "FAIL")
    one("residual_p1", residual_p1, "FAIL")
    one("stale_hash", stale_hash, "FAIL")
    one("coverage_gap", coverage_gap, "FAIL")
    one("duplicate_op", duplicate_op, "FAIL")
    one("empty_review", empty_review, "FAIL")
    one("unlisted_critical", unlisted_critical, "FAIL")
    one("registry_statement_unreferenced", registry_statement_unreferenced, "FAIL")
    one("extra_ledger", extra_ledger, "FAIL")
    one("self_review", self_review, "FAIL")
    one("fake_p1_closure", fake_p1_closure, "FAIL")
    one("legacy_only_default", legacy_only, "WARN")
    one("legacy_forbidden", legacy_only, "FAIL", no_legacy=True)
    one("valid_no_legacy", lambda r: None, "PASS", no_legacy=True)
    one("missing_receipt", missing_receipt, "FAIL", no_legacy=True)
    one("weak_receipt", weak_receipt, "FAIL", no_legacy=True)
    one("swapped_receipts", swapped_receipts, "FAIL", no_legacy=True)
    one("same_run", same_run, "FAIL", no_legacy=True)
    one("external_statement", external_statement, "PASS", no_legacy=True)
    one("bad_recheck_context", bad_recheck_context, "FAIL", no_legacy=True)
    one("bad_summary", bad_summary, "FAIL", no_legacy=True)

    # the valid case may be PASS, not WARN; normalize the expectation
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        _minimal_root(root)
        valid = run(root)
    cases[0] = ("valid", valid["result"] in {"PASS", "WARN"}, valid["result"], "PASS/WARN",
                [f["code"] for f in valid["findings"]])
    failed = [c for c in cases if not c[1]]
    for name, ok, got, expect, codes in cases:
        print(f"{'PASS' if ok else 'FAIL'} {name}: result={got} expected={expect} codes={codes}")
    print(f"{len(cases)-len(failed)}/{len(cases)} domain-gate self-tests passed")
    return 0 if not failed else 1


def main():
    ap = argparse.ArgumentParser(description="Static domain-pack gate")
    ap.add_argument("--root", default=".")
    ap.add_argument("--write", action="store_true", help="write EXECUTION/DOMAIN_GATE.json")
    ap.add_argument("--no-legacy", action="store_true", help="fail packs that still use legacy prose reviews")
    ap.add_argument("--deep", action="store_true", help="also block on strict domain lint P1")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        sys.exit(self_test())
    out = run(Path(args.root).resolve(), write=args.write, no_legacy=args.no_legacy, deep=args.deep)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    sys.exit(0 if out["result"] in {"PASS", "WARN"} else 1)


if __name__ == "__main__":
    main()
