#!/usr/bin/env python3
"""G-SPEC: prove that the current source rounds, semantics and plan may start.

This is a cross-layer admission gate, not a second source parser. It binds the
admitted intake round, source registry/indexes, reviews, derivation, bindings
and the current plan into one digest, writes EXECUTION/GATES/SPEC.json, and
lets onepack refuse a missing/stale/failed gate.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import intake_rounds  # noqa: E402
import path_safety  # noqa: E402
import source_registry_v6  # noqa: E402

GATE_REL = "EXECUTION/GATES/SPEC.json"
SCHEMA_VERSION = "1.0"


def _load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def _sha(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


def _canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value) -> str:
    return "sha256:" + hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _applicable(root: Path) -> tuple[dict, dict, Path] | None:
    registry = _load(root / "EXECUTION/SOURCE_REGISTRY.json", {}) or {}
    if not isinstance(registry, dict) or not registry:
        return None
    round_id = str(registry.get("current_round") or "").strip()
    if not round_id or round_id == "R0":
        return None
    path = root / "EXECUTION/INTAKE_ROUNDS" / f"{round_id}.json"
    if not path.is_file():
        return registry, {}, path
    return registry, _load(path, {}) or {}, path


def _source_material(root: Path, registry: dict) -> tuple[dict[str, str], list[dict]]:
    indexes = {}
    findings = []
    for source in registry.get("sources") or []:
        if not isinstance(source, dict) or str(source.get("status") or "").upper() != "PRESENT":
            continue
        sid = str(source.get("id") or "")
        kind = str(source.get("kind") or "").upper()
        path = root / "EXECUTION/SOURCE_INDEX" / f"{sid}.json"
        if not path.is_file() and kind in {"PRD", "TECH_DESIGN"}:
            path = root / "EXECUTION" / ("PRD_INDEX.json" if kind == "PRD" else "TECH_DESIGN_INDEX.json")
        if not path.is_file():
            findings.append({"code": "GSPEC_SOURCE_UNREAD", "where": sid,
                             "message": "PRESENT source has no readable index"})
            continue
        indexes[sid] = _sha(path)
        doc = _load(path, {}) or {}
        if isinstance(doc, dict):
            import build_source_index  # local import: gspec stays importable alone
            for problem in build_source_index.review_problems(doc):
                findings.append({"code": "GSPEC_SOURCE_REVIEW", "where": sid,
                                 "message": problem})
        for statement in doc.get("statements") or []:
            if not isinstance(statement, dict):
                continue
            label = str(statement.get("classification") or statement.get("class") or "").upper()
            if label in {"UNREAD", "UNCLASSIFIED"}:
                findings.append({
                    "code": "GSPEC_SOURCE_UNREAD",
                    "where": f"{sid}:{statement.get('statement_id')}",
                    "message": f"source statement is {label}",
                })
    return indexes, findings


def build(root: Path, plan_override: dict | None = None) -> dict:
    root = root.resolve()
    applicability = _applicable(root)
    if applicability is None:
        return {"schema_version": SCHEMA_VERSION, "gate_id": "G-SPEC", "status": "SKIP",
                "reason": "NO_SOURCE_ROUND", "findings": []}
    registry, round_doc, round_path = applicability
    round_id = str(registry.get("current_round") or "")
    findings = []
    if not round_path.is_file():
        findings.append({"code": "GSPEC_ROUND_NOT_ADMITTED", "where": round_id,
                         "message": "current source round file is missing"})
    else:
        if str(round_doc.get("status") or "").upper() != "ADMITTED":
            findings.append({"code": "GSPEC_ROUND_NOT_ADMITTED", "where": round_id,
                             "message": f"round status is {round_doc.get('status')!r}"})
        for error in intake_rounds.round_coverage_problems(root, round_doc, registry):
            code = ("GSPEC_ROUND_COVERAGE"
                    if error.startswith("SOURCE_ROUND_") else
                    "GSPEC_ROUND_NOT_ADMITTED")
            findings.append({"code": code, "where": round_id,
                             "message": error})
    registry_errors = source_registry_v6.validate(root, registry)
    for error in registry_errors:
        code = "GSPEC_SOURCE_UNREAD" if error.startswith("SOURCE_CONFLICT") else "GSPEC_SOURCE_REGISTRY"
        findings.append({"code": code, "where": "EXECUTION/SOURCE_REGISTRY.json",
                         "message": error})
    indexes, source_findings = _source_material(root, registry)
    findings.extend(source_findings)
    review_refs = sorted(str(x) for x in (round_doc.get("review_refs") or []))
    source_reviews = []
    for ref in review_refs:
        path = root / ref
        if not path.is_file():
            findings.append({"code": "GSPEC_REVIEW_MISSING", "where": ref,
                             "message": "intake review is missing"})
            continue
        source_reviews.append(_sha(path))
        review = _load(path, {}) or {}
        mode = str(review.get("review_mode") or "").upper()
        if "SELF" in mode or mode not in {"HUMAN", "INDEPENDENT_AGENT"}:
            findings.append({"code": "GSPEC_SELF_REVIEW_FORBIDDEN", "where": ref,
                             "message": f"review_mode={mode!r}"})
    derivation_path = root / "construction/PRD_DERIVATION.json"
    derivation_digest = _sha(derivation_path)
    plan = (plan_override if isinstance(plan_override, dict) and plan_override else
            _load(root / "construction/effective-plan.json", {}) or _load(
                root / "ONEPACK_PLAN.json", {}) or {})
    builder = str(plan.get("builder_context") or plan.get("profile") or "").strip().casefold()
    if derivation_path.is_file():
        derivation_doc = _load(derivation_path, {}) or {}
        status = str(derivation_doc.get("status") or "").upper()
        review = derivation_doc.get("review") if isinstance(derivation_doc.get("review"), dict) else {}
        reviewer = str(review.get("reviewer") or "").strip()
        if status not in {"REVIEWED", "APPROVED"} or str(review.get("verdict") or "").upper() not in {
                "PASS", "PASS_WITH_LIMITATIONS"}:
            findings.append({"code": "GSPEC_REVIEW_MISSING", "where": str(derivation_path),
                             "message": "derivation is not independently reviewed"})
        if not reviewer:
            findings.append({"code": "GSPEC_REVIEW_MISSING", "where": str(derivation_path),
                             "message": "derivation reviewer is missing"})
        elif builder and reviewer.casefold() == builder:
            findings.append({"code": "GSPEC_SELF_REVIEW_FORBIDDEN", "where": str(derivation_path),
                             "message": "derivation reviewer equals the builder"})
    elif plan.get("derivation_required") is True:
        findings.append({"code": "GSPEC_REVIEW_MISSING", "where": str(derivation_path),
                         "message": "derivation is required but missing"})
    bindings_path = root / "EXECUTION/SOURCE_BINDINGS.json"
    bindings_digest = _sha(bindings_path)
    conflicts = [row for row in registry.get("conflicts") or []
                 if isinstance(row, dict) and str(row.get("status") or "OPEN").upper() == "OPEN"]
    material = {
        "schema_version": "1.0", "round": round_id,
        "plan_sha256": _digest(plan),
        "source_registry_sha256": _sha(root / "EXECUTION/SOURCE_REGISTRY.json"),
        "source_round_sha256": _sha(round_path),
        "source_indexes": indexes, "source_reviews": source_reviews,
        "derivation_sha256": derivation_digest,
        "source_bindings_sha256": bindings_digest,
        "conflicts": conflicts,
    }
    spec_digest = _digest(material)
    compiler = plan.get("compiler") if isinstance(plan.get("compiler"), dict) else {}
    for key, value in (("source_registry_sha256", material["source_registry_sha256"]),
                       ("derivation_sha256", material["derivation_sha256"]),
                       ("source_bindings_sha256", material["source_bindings_sha256"])):
        declared = str(compiler.get(key) or "")
        if declared and value and declared != value:
            findings.append({"code": "GSPEC_STALE", "where": f"compiler.{key}",
                             "message": f"{declared} != {value}"})
    declared_indexes = compiler.get("source_index_digests")
    if isinstance(declared_indexes, dict):
        for sid, value in indexes.items():
            declared = str(declared_indexes.get(sid) or "")
            if declared and declared != value:
                findings.append({"code": "GSPEC_STALE", "where": f"compiler.source_index_digests.{sid}",
                                 "message": f"{declared} != {value}"})
    status = "FAIL" if findings else "PASS"
    return {
        "schema_version": SCHEMA_VERSION, "gate_id": "G-SPEC", "status": status,
        "round_id": round_id,
        "source_registry_sha256": material["source_registry_sha256"],
        "source_index_digests": indexes,
        "derivation_sha256": derivation_digest,
        "source_bindings_sha256": bindings_digest,
        "plan_digest": str(plan.get("plan_digest") or ""),
        "plan_sha256": material["plan_sha256"],
        "spec_digest": spec_digest,
        "review_refs": review_refs,
        "findings": findings,
    }


def legal_problem(root: Path) -> str | None:
    """Return the onepack legal-gate error, or None when not applicable/passing."""
    root = root.resolve()
    plan = _load(root / "construction/effective-plan.json", {}) or _load(
        root / "ONEPACK_PLAN.json", {}) or {}
    compiler = plan.get("compiler") if isinstance(plan, dict) else None
    if isinstance(compiler, dict) and compiler and plan.get("legacy") is not True:
        registry = _load(root / "EXECUTION/SOURCE_REGISTRY.json", {}) or {}
        round_id = str(registry.get("current_round") or "").strip() if isinstance(registry, dict) else ""
        if not round_id or round_id == "R0":
            # A compiled package cannot switch the admission gate off by
            # clearing the round. R0 is a pre-admission state, not an exemption.
            return "GSPEC_ROUND_MISSING"
    if _applicable(root) is None:
        return None
    path = root / GATE_REL
    if not path.is_file():
        return "GSPEC_MISSING"
    gate = _load(path, {}) or {}
    if str(gate.get("gate_id")) != "G-SPEC":
        return "GSPEC_MISSING"
    if str(gate.get("status") or "").upper() == "SKIP":
        return "GSPEC_BYPASS"
    fresh = build(root)
    if str(gate.get("spec_digest") or "") != str(fresh.get("spec_digest") or ""):
        return "GSPEC_STALE"
    if str(gate.get("plan_digest") or "") != str(fresh.get("plan_digest") or ""):
        return "GSPEC_STALE"
    if str(gate.get("status") or "").upper() != str(fresh.get("status") or "").upper():
        return "GSPEC_STALE"
    if str(fresh.get("status") or "").upper() == "FAIL":
        first = next((f.get("code") for f in fresh.get("findings") or []
                      if isinstance(f, dict)), "GSPEC_FAILED")
        return str(first or "GSPEC_FAILED")
    if str(gate.get("status") or "").upper() not in {"PASS", "PASS_WITH_LIMITATIONS", "SKIP"}:
        first = next((f.get("code") for f in gate.get("findings") or []
                      if isinstance(f, dict)), "GSPEC_FAILED")
        return str(first or "GSPEC_FAILED")
    return None


def check(root: Path) -> list[str]:
    problem = legal_problem(root)
    return [problem] if problem else []


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="command", required=True)
    check_p = sub.add_parser("check")
    check_p.add_argument("--root", default=".")
    write_p = sub.add_parser("write")
    write_p.add_argument("--root", default=".")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    if args.command == "check":
        errors = check(root)
        print(json.dumps({"result": "PASS" if not errors else "FAIL", "errors": errors},
                         ensure_ascii=False, indent=2))
        return 0 if not errors else 1
    gate = build(root)
    path = root / GATE_REL
    path_safety.write_text(root, path,
                           json.dumps(gate, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"result": gate["status"], "path": GATE_REL,
                      "spec_digest": gate.get("spec_digest")}, ensure_ascii=False, indent=2))
    return 0 if gate["status"] in {"PASS", "PASS_WITH_LIMITATIONS", "SKIP"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
