#!/usr/bin/env python3
"""Clean-cut SOURCE_REGISTRY v6.

This is the v6 source registry. It intentionally has no v2/v3 compatibility
branch. The old source_registry.py remains only until M1 consumer migration is
complete; new code must import this module.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import path_safety  # noqa: E402

SCHEMA_VERSION = "6.0"
MODES = {"PRD_ONLY", "TECH_DESIGN_ONLY", "DUAL", "MULTI_SOURCE"}
SCOPES = {"FULL", "PRODUCT_ACCEPTANCE", "TECHNICAL_CONSTRUCTION"}
KINDS = {"PRD", "TECH_DESIGN", "UX", "ADR", "API", "SPEC", "INTERVIEW", "LEGACY_DOC"}
ROLES = {"PRODUCT", "SYSTEM", "UX", "REFERENCE"}
STATUSES = {"PRESENT", "ABSENT", "DERIVED", "BLOCKED", "SUPERSEDED", "UNSUPPORTED"}
AUTHORITIES = {"AUTHORITATIVE", "SUPPORTING", "REFERENCE"}
RETENTIONS = {"RETAINED", "NOT_RETAINED", "EXTERNAL_REF", "NOT_PROVIDED"}
DIMENSIONS = ("product", "ux", "system", "data", "api",
              "permissions_state", "operations_security", "release")
DIMENSION_STATES = {"SOURCED", "DERIVED", "ABSENT", "BLOCKED"}
HEX = re.compile(r"^sha256:[0-9a-f]{64}$")


def derive_mode(present_kinds) -> str:
    """The one canonical mode derivation for a presented source set.

    TD-only packages may carry extra technical sources (API/ADR); a package
    with a PRD is PRD_ONLY/DUAL/MULTI; a PRD-less set without TD has no truth
    source and is invalid.
    """
    kinds = {str(kind or "").upper() for kind in present_kinds if str(kind or "").strip()}
    if not kinds:
        return ""
    if "PRD" in kinds:
        if kinds == {"PRD"}:
            return "PRD_ONLY"
        if kinds == {"PRD", "TECH_DESIGN"}:
            return "DUAL"
        return "MULTI_SOURCE"
    if "TECH_DESIGN" in kinds:
        return "TECH_DESIGN_ONLY"
    return ""


def load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def sha256_file(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_text(registry: dict) -> str:
    return json.dumps(registry, ensure_ascii=False, indent=2) + "\n"


def digest_text(registry: dict) -> str:
    return "sha256:" + hashlib.sha256(canonical_text(registry).encode("utf-8")).hexdigest()


def file_digest(path: Path) -> str:
    return sha256_file(path) if path.is_file() else ""


def registry_digest(root: Path, registry: dict) -> str:
    path = root / "EXECUTION/SOURCE_REGISTRY.json"
    return file_digest(path) if path.is_file() else digest_text(registry)


def _path_digest(root: Path, rel: str) -> str:
    p = Path(rel)
    p = p if p.is_absolute() else root / p
    if not p.is_file():
        return ""
    try:
        text = p.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return sha256_file(p)
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _source_index(root: Path, source_id: str) -> dict:
    return load(root / "EXECUTION/SOURCE_INDEX" / f"{source_id}.json", {}) or {}


ROLE_BY_KIND = {"PRD": "PRODUCT", "TECH_DESIGN": "SYSTEM", "UX": "UX"}


def _index_documents(root: Path, source_index: dict | None) -> list[tuple[Path | None, dict]]:
    if isinstance(source_index, dict):
        return [(None, source_index)]
    folder = root / "EXECUTION/SOURCE_INDEX"
    rows: list[tuple[Path | None, dict]] = []
    if folder.is_dir():
        for path in sorted(folder.glob("*.json")):
            doc = load(path, {})
            if isinstance(doc, dict):
                rows.append((path, doc))
    return rows


def synthesize(root: Path, source_index: dict | None = None,
               skipped: list[str] | None = None) -> dict:
    """Build the v6 registry from every canonical SOURCE_INDEX.

    There is one registry shape and one mode derivation. An index is
    authoritative; a plain docs/prd/PRD.md is only the bootstrap for a package
    that has no SOURCE_INDEX yet.
    """
    rows = _index_documents(root, source_index)
    if not rows:
        legacy = "docs/prd/PRD.md"
        if (root / legacy).is_file():
            rows = [(None, {
                "source_id": "prd", "kind": "PRD", "source_path": legacy,
                "source_digest": _path_digest(root, legacy),
            })]
    sources = []
    for path, index in rows:
        if path is not None and not str(index.get("source_id") or "").strip():
            if skipped is not None:
                skipped.append(f"{path.relative_to(root).as_posix()}:source_id_missing")
            continue
        sid = str(index.get("source_id") or (path.stem if path else "prd"))
        kind = str(index.get("kind") or "PRD").upper()
        source_path = str(index.get("source_path") or "")
        if not source_path and kind == "PRD" and (root / "docs/prd/PRD.md").is_file():
            source_path = "docs/prd/PRD.md"
        digest = str(index.get("source_digest") or "")
        if not digest and source_path:
            digest = _path_digest(root, source_path)
        if not (source_path and digest and HEX.fullmatch(digest)
                and (root / source_path).is_file()):
            if skipped is not None:
                rel = (path.relative_to(root).as_posix() if path else sid)
                reason = ("source_path_missing" if not source_path else
                          "source_digest_invalid" if not HEX.fullmatch(str(digest or "")) else
                          "source_file_missing")
                skipped.append(f"{rel}:{reason}")
            continue
        index_ref = (path.relative_to(root).as_posix() if path
                     else f"EXECUTION/SOURCE_INDEX/{sid}.json")
        sources.append({
            "id": sid,
            "kind": kind,
            "role": ROLE_BY_KIND.get(kind, "REFERENCE"),
            "status": "PRESENT",
            "path": source_path,
            "digest": digest,
            "version": "1.0",
            "authority": "AUTHORITATIVE",
            "supersedes": None,
            "retention": "RETAINED",
            "index_ref": index_ref,
        })
    present_kinds = {str(s.get("kind") or "").upper() for s in sources}
    mode = derive_mode(present_kinds) or "PRD_ONLY"
    scope = ("TECHNICAL_CONSTRUCTION" if mode == "TECH_DESIGN_ONLY"
             else "PRODUCT_ACCEPTANCE" if mode == "PRD_ONLY" else "FULL")
    return {
        "schema_version": SCHEMA_VERSION,
        "mode": mode,
        "package_scope": scope,
        "sources": sources,
        "dimensions": derive_dimensions(sources),
        "current_round": "R0",
        "round_refs": [],
        "conflicts": [],
    }


def derive_dimensions(sources: list[dict]) -> dict:
    """Dimensions are derived from the PRESENT source set only."""
    present = [s for s in sources if isinstance(s, dict)
               and str(s.get("status") or "").upper() == "PRESENT"]
    product_id = next((str(s.get("id")) for s in present
                       if str(s.get("kind") or "").upper() == "PRD"), "")
    system_id = next((str(s.get("id")) for s in present
                      if str(s.get("kind") or "").upper() == "TECH_DESIGN"), "")
    ux_id = next((str(s.get("id")) for s in present
                  if str(s.get("kind") or "").upper() == "UX"), "")
    any_id = product_id or system_id
    dimensions = {
        "product": {"state": "SOURCED" if product_id else "ABSENT",
                    "source": product_id or "none", "reason": ""},
        "ux": ({"state": "SOURCED", "source": ux_id, "reason": ""} if ux_id
               else {"state": "DERIVED", "source": product_id, "reason": "PRD + model"} if product_id
               else {"state": "ABSENT", "source": "none", "reason": "no UX source"}),
        "system": ({"state": "SOURCED", "source": system_id, "reason": ""} if system_id
                   else {"state": "DERIVED", "source": product_id,
                         "reason": "derived contract review required"} if product_id
                   else {"state": "ABSENT", "source": "none", "reason": "no system source"}),
        "release": {"state": "ABSENT", "source": "none",
                    "reason": "authorization and host evidence required"},
    }
    for dim in ("data", "api", "permissions_state", "operations_security"):
        dimensions[dim] = ({"state": "DERIVED", "source": any_id,
                            "reason": "derived contract review required"} if any_id
                           else {"state": "ABSENT", "source": "none",
                                 "reason": "no product/system source"})
    return dimensions


def merge_admitted(registry: dict, existing: dict) -> dict:
    """Keep admitted per-source decisions across a registry refresh.

    ``--write`` re-derives which index files exist. It must not turn a retired
    or supporting source back into a fresh authoritative PRESENT row, and it
    must not silently replace the dimension decisions an intake round admitted.
    """
    if not isinstance(existing, dict) or not isinstance(registry, dict):
        return registry
    old_rows = {str(s.get("id")): s for s in existing.get("sources") or []
                if isinstance(s, dict)}
    seen = set()
    for row in registry.get("sources") or []:
        if not isinstance(row, dict):
            continue
        sid = str(row.get("id") or "")
        seen.add(sid)
        old = old_rows.get(sid)
        if not isinstance(old, dict):
            continue
        old_status = str(old.get("status") or "").upper()
        if old_status and old_status != "PRESENT":
            row["status"] = old_status
        for key in ("version", "authority", "retention", "supersedes", "conversion"):
            if key in old:
                row[key] = old[key]
    for sid, old in old_rows.items():
        if sid in seen:
            continue
        status = str(old.get("status") or "").upper()
        if status and status != "PRESENT":
            registry.setdefault("sources", []).append(dict(old))
    # A source-set change is a new admission. Recompute mode/scope/dimensions
    # from the final PRESENT set; otherwise a restored SUPERSEDED row can leave
    # mode=DUAL with only one PRESENT truth source. Same-mode refreshes still
    # preserve admitted per-dimension decisions.
    final_sources = registry.get("sources") or []
    final_present = {str(s.get("id")) for s in final_sources if isinstance(s, dict)
                     and str(s.get("status") or "").upper() == "PRESENT"}
    old_present = {sid for sid, old in old_rows.items()
                   if str(old.get("status") or "").upper() == "PRESENT"}
    final_mode = derive_mode({str(s.get("kind") or "").upper() for s in final_sources
                              if isinstance(s, dict)
                              and str(s.get("status") or "").upper() == "PRESENT"}) or "PRD_ONLY"
    if (final_mode != str(existing.get("mode") or "")
            or final_present != old_present):
        registry["mode"] = final_mode
        registry["package_scope"] = ("TECHNICAL_CONSTRUCTION" if final_mode == "TECH_DESIGN_ONLY"
                                     else "PRODUCT_ACCEPTANCE" if final_mode == "PRD_ONLY"
                                     else "FULL")
        registry["dimensions"] = derive_dimensions(final_sources)
        return registry
    old_dims = existing.get("dimensions") if isinstance(existing.get("dimensions"), dict) else {}
    dims = registry.get("dimensions") if isinstance(registry.get("dimensions"), dict) else {}
    for dim in DIMENSIONS:
        if isinstance(old_dims.get(dim), dict):
            dims[dim] = dict(old_dims[dim])
    registry["dimensions"] = dims
    return registry


def validate(root: Path, registry: dict) -> list[str]:
    errors: list[str] = []
    if not isinstance(registry, dict):
        return ["SOURCE_REGISTRY_INVALID"]
    if str(registry.get("schema_version")) != SCHEMA_VERSION:
        errors.append(f"SOURCE_REGISTRY_VERSION: {registry.get('schema_version')!r}")
    mode = str(registry.get("mode") or "").upper()
    if mode not in MODES:
        errors.append(f"SOURCE_MODE_INVALID: {mode!r}")
    scope = str(registry.get("package_scope") or "").upper()
    if scope not in SCOPES:
        errors.append(f"PACKAGE_SCOPE_INVALID: {scope!r}")
    if mode == "TECH_DESIGN_ONLY" and scope in {"PRODUCT_ACCEPTANCE", "FULL"}:
        errors.append("PACKAGE_SCOPE_INVALID: TECH_DESIGN_ONLY cannot claim product/full scope")
    current_round = str(registry.get("current_round") or "")
    if not current_round:
        errors.append("SOURCE_ROUND_MISSING")
    if not isinstance(registry.get("round_refs"), list):
        errors.append("SOURCE_ROUND_REFS_INVALID")
    conflicts = registry.get("conflicts")
    if not isinstance(conflicts, list):
        errors.append("SOURCE_CONFLICTS_INVALID")
        conflicts = []
    for conflict in conflicts:
        if not isinstance(conflict, dict):
            errors.append("SOURCE_CONFLICT_INVALID")
            continue
        cid = str(conflict.get("conflict_id") or "")
        if not cid:
            errors.append("SOURCE_CONFLICT_ID_INVALID")
        if not all(str(conflict.get(k) or "").strip() for k in ("winner", "resolution", "owner", "adjudicator")):
            errors.append(f"SOURCE_CONFLICT_INCOMPLETE: {cid}")
        if str(conflict.get("status") or "").upper() == "OPEN":
            errors.append(f"SOURCE_CONFLICT_OPEN: {cid}")
    sources = registry.get("sources")
    if not isinstance(sources, list) or not sources:
        errors.append("SOURCE_REGISTRY_NO_SOURCES")
        sources = []
    ids: set[str] = set()
    active_kinds: dict[str, str] = {}
    for src in sources:
        if not isinstance(src, dict):
            errors.append("SOURCE_INVALID")
            continue
        sid = str(src.get("id") or "")
        kind = str(src.get("kind") or "").upper()
        role = str(src.get("role") or "").upper()
        status = str(src.get("status") or "").upper()
        if not sid or sid in ids or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", sid):
            errors.append(f"SOURCE_ID_INVALID: {sid!r}")
        ids.add(sid)
        if kind not in KINDS:
            errors.append(f"SOURCE_KIND_INVALID: {sid}:{kind}")
        if role not in ROLES:
            errors.append(f"SOURCE_ROLE_INVALID: {sid}:{role}")
        if status not in STATUSES:
            errors.append(f"SOURCE_STATUS_INVALID: {sid}:{status}")
        if status == "PRESENT":
            previous = active_kinds.get(kind)
            if previous:
                errors.append(f"SOURCE_MULTI_ACTIVE: {kind}:{previous},{sid}")
            active_kinds[kind] = sid
        if str(src.get("authority") or "").upper() not in AUTHORITIES:
            errors.append(f"SOURCE_AUTHORITY_INVALID: {sid}")
        if str(src.get("retention") or "").upper() not in RETENTIONS:
            errors.append(f"SOURCE_RETENTION_INVALID: {sid}")
        conversion = src.get("conversion")
        if conversion is not None:
            if not isinstance(conversion, dict) or not str(
                    conversion.get("receipt") or conversion.get("path") or "").strip():
                errors.append(f"SOURCE_CONVERSION_REF_INVALID: {sid}")
        if not str(src.get("version") or "").strip():
            errors.append(f"SOURCE_VERSION_MISSING: {sid}")
        if "supersedes" not in src:
            errors.append(f"SOURCE_SUPERSEDES_MISSING: {sid}")
        rel = str(src.get("path") or "")
        if status == "PRESENT":
            if not rel or not (root / rel).is_file():
                errors.append(f"SOURCE_FILE_MISSING: {sid}:{rel}")
                continue
            try:
                (root / rel).resolve().relative_to(root.resolve())
            except ValueError:
                errors.append(f"SOURCE_OUTSIDE: {sid}:{rel}")
            digest = str(src.get("digest") or "")
            if not HEX.fullmatch(digest):
                errors.append(f"SOURCE_DIGEST_INVALID: {sid}")
            elif digest != _path_digest(root, rel):
                errors.append(f"SOURCE_DIGEST_MISMATCH: {sid}")
    present_kinds = {str(s.get("kind") or "").upper() for s in sources
                     if isinstance(s, dict) and str(s.get("status") or "").upper() == "PRESENT"}
    derived = derive_mode(present_kinds)
    if not derived:
        errors.append(
            "SOURCE_MODE_SOURCE_MISMATCH: no PRD/TECH_DESIGN truth source")
    elif mode != derived:
        errors.append(
            f"SOURCE_MODE_SOURCE_MISMATCH: mode={mode!r} but sources require {derived!r}")
    if mode == "MULTI_SOURCE" and "PRD" not in present_kinds:
        errors.append("SOURCE_MODE_SOURCE_MISMATCH: MULTI_SOURCE requires a PRESENT PRD")
    if mode == "PRD_ONLY" and scope != "PRODUCT_ACCEPTANCE":
        errors.append("PACKAGE_SCOPE_INVALID: PRD_ONLY must use PRODUCT_ACCEPTANCE")
    if mode == "DUAL" and scope not in {"FULL", "PRODUCT_ACCEPTANCE"}:
        errors.append("PACKAGE_SCOPE_INVALID: DUAL must use FULL or PRODUCT_ACCEPTANCE")
    if mode == "TECH_DESIGN_ONLY" and scope != "TECHNICAL_CONSTRUCTION":
        errors.append("PACKAGE_SCOPE_INVALID: TECH_DESIGN_ONLY must use TECHNICAL_CONSTRUCTION")
    dims = registry.get("dimensions") if isinstance(registry.get("dimensions"), dict) else {}
    present_ids = {str(s.get("id")) for s in sources
                   if isinstance(s, dict) and str(s.get("status") or "").upper() == "PRESENT"}
    for dim in DIMENSIONS:
        row = dims.get(dim)
        if not isinstance(row, dict):
            errors.append(f"SOURCE_DIMENSION_MISSING: {dim}")
            continue
        state = str(row.get("state") or "").upper()
        if state not in DIMENSION_STATES:
            errors.append(f"SOURCE_DIMENSION_INVALID: {dim}")
        source = str(row.get("source") or "none")
        if state == "SOURCED" and source not in present_ids:
            errors.append(f"SOURCE_DIMENSION_UNKNOWN_SOURCE: {dim}:{source!r}")
    all_ids = {str(s.get("id")) for s in sources if isinstance(s, dict)}
    for conflict in conflicts:
        if not isinstance(conflict, dict):
            continue
        cid = str(conflict.get("conflict_id") or "")
        status = str(conflict.get("status") or "OPEN").upper()
        if status not in {"OPEN", "RESOLVED", "REJECTED"}:
            errors.append(f"SOURCE_CONFLICT_STATUS: {cid}")
        refs = conflict.get("sources")
        refs = [str(x) for x in refs] if isinstance(refs, list) else []
        if len(refs) < 2 or len(set(refs)) != len(refs):
            errors.append(f"SOURCE_CONFLICT_SOURCES: {cid}")
        unknown = sorted(set(refs) - present_ids)
        if unknown:
            errors.append(f"SOURCE_CONFLICT_UNKNOWN_SOURCE: {cid}:{unknown}")
        winner = str(conflict.get("winner") or "")
        if winner and winner not in refs:
            errors.append(f"SOURCE_CONFLICT_WINNER: {cid}:{winner}")
    for src in sources:
        if not isinstance(src, dict):
            continue
        conversion = src.get("conversion")
        if not isinstance(conversion, dict):
            continue
        sid = str(src.get("id") or "")
        ref = str(conversion.get("receipt") or conversion.get("path") or "")
        receipt_path = (Path(ref) if Path(ref).is_absolute() else root / ref)
        if not ref or not receipt_path.is_file():
            errors.append(f"SOURCE_CONVERSION_RECEIPT_MISSING: {sid}")
            continue
        receipt = load(receipt_path, {}) or {}
        if not isinstance(receipt, dict):
            errors.append(f"SOURCE_CONVERSION_RECEIPT_INVALID: {sid}")
            continue
        if str(receipt.get("source_id") or "") != sid:
            errors.append(f"SOURCE_CONVERSION_SOURCE_MISMATCH: {sid}")
        if str(receipt.get("output_path") or "") != str(src.get("path") or ""):
            errors.append(f"SOURCE_CONVERSION_OUTPUT_MISMATCH: {sid}")
        if str(receipt.get("output_digest") or "") != str(src.get("digest") or ""):
            errors.append(f"SOURCE_CONVERSION_DIGEST_MISMATCH: {sid}")
    kind_by_id = {str(s.get("id")): str(s.get("kind") or "").upper()
                  for s in sources if isinstance(s, dict)}
    product = dims.get("product") if isinstance(dims.get("product"), dict) else {}
    system = dims.get("system") if isinstance(dims.get("system"), dict) else {}
    if product.get("state") == "SOURCED" and kind_by_id.get(str(product.get("source"))) != "PRD":
        errors.append("SOURCE_SCOPE_CLAIM: product dimension must be sourced from PRD")
    if system.get("state") == "SOURCED" and kind_by_id.get(str(system.get("source"))) != "TECH_DESIGN":
        errors.append("SOURCE_SCOPE_CLAIM: system dimension must be sourced from TECH_DESIGN")
    if mode == "PRD_ONLY" and product.get("state") != "SOURCED":
        errors.append("SOURCE_SCOPE_CLAIM: PRD_ONLY product dimension must be SOURCED")
    if mode == "DUAL" and (product.get("state") != "SOURCED" or system.get("state") != "SOURCED"):
        errors.append("SOURCE_SCOPE_CLAIM: DUAL product and system dimensions must be SOURCED")
    if mode == "TECH_DESIGN_ONLY" and product.get("state") not in {"ABSENT", "BLOCKED"}:
        errors.append("SOURCE_SCOPE_CLAIM: TECH_DESIGN_ONLY product dimension must be ABSENT/BLOCKED")
    ux = dims.get("ux") if isinstance(dims.get("ux"), dict) else {}
    if mode == "TECH_DESIGN_ONLY" and ux.get("state") not in {"ABSENT", "BLOCKED"}:
        errors.append("SOURCE_SCOPE_CLAIM: TECH_DESIGN_ONLY ux dimension must be ABSENT/BLOCKED")
    if mode == "TECH_DESIGN_ONLY" and system.get("state") != "SOURCED":
        errors.append("SOURCE_SCOPE_CLAIM: TECH_DESIGN_ONLY system dimension must be SOURCED")
    # A PRESENT source whose frozen index carries a stale/REJECT review is not
    # admitted, even if the registry file itself was written earlier. Checking
    # only at build_plan time let an ADMITTED round point at an invalid source.
    try:
        import build_source_index
    except Exception:  # pragma: no cover - import guard for standalone use
        build_source_index = None
    if build_source_index is not None:
        for source in sources:
            if str(source.get("status") or "").upper() != "PRESENT":
                continue
            sid = str(source.get("id") or "")
            index_path = root / "EXECUTION/SOURCE_INDEX" / f"{sid}.json"
            if not index_path.is_file():
                continue
            try:
                index_doc = json.loads(index_path.read_text(encoding="utf-8-sig"))
            except Exception:
                continue
            for problem in build_source_index.review_problems(index_doc):
                errors.append(f"{problem}: {sid}")
    return errors


def admission_problems(root: Path, registry: dict) -> list[str]:
    """The current round must exist and be ADMITTED for the registry to admit."""
    round_id = str(registry.get("current_round") or "").strip()
    if not round_id:
        return ["SOURCE_ROUND_NOT_ADMITTED: current_round is missing"]
    path = root / "EXECUTION/INTAKE_ROUNDS" / f"{round_id}.json"
    if not path.is_file():
        return [f"SOURCE_ROUND_NOT_ADMITTED: {round_id} has no round document"]
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return [f"SOURCE_ROUND_NOT_ADMITTED: {round_id} is unreadable"]
    if not isinstance(doc, dict) or str(doc.get("status") or "").upper() != "ADMITTED":
        return [f"SOURCE_ROUND_NOT_ADMITTED: {round_id} status="
                f"{(doc or {}).get('status') if isinstance(doc, dict) else 'INVALID'!r}"]
    return []


def present_kinds(registry: dict) -> set[str]:
    return {str(s.get("kind") or "").upper() for s in registry.get("sources") or []
            if isinstance(s, dict)
            and str(s.get("status") or "").upper() == "PRESENT"}


def requires_bindings(registry: dict) -> bool:
    """Any package carrying both truth sources needs reviewed bindings."""
    return {"PRD", "TECH_DESIGN"} <= present_kinds(registry)


def source_digests(registry: dict) -> dict:
    return {str(s.get("id")): str(s.get("digest") or "")
            for s in registry.get("sources") or [] if isinstance(s, dict)}


def main() -> int:
    ap = argparse.ArgumentParser(description="Build or validate the v6 SOURCE_REGISTRY.")
    ap.add_argument("--root", default=".")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    path = root / "EXECUTION/SOURCE_REGISTRY.json"
    if args.write:
        existing = load(path, {}) if path.is_file() else {}
        skipped: list[str] = []
        registry = synthesize(root, skipped=skipped)
        # A registry is an admitted input, not a cache. Re-running --write
        # must not silently drop a PRESENT source (which would remove its MUST
        # statements) or reset the admitted round/conflict adjudications.
        if isinstance(existing, dict):
            old_present = [s for s in existing.get("sources") or []
                           if isinstance(s, dict)
                           and str(s.get("status") or "").upper() == "PRESENT"]
            new_ids = {str(s.get("id")) for s in registry.get("sources") or []
                       if isinstance(s, dict)}
            missing = sorted(str(s.get("id")) for s in old_present
                             if str(s.get("id")) not in new_ids)
            if missing:
                print(json.dumps({
                    "result": "FAIL",
                    "error": "SOURCE_PRESENT_BUT_MISSING",
                    "sources": missing,
                    "fix": "Restore the source/index, or edit the registry explicitly; --write never drops a PRESENT source.",
                }, ensure_ascii=False, indent=2))
                return 1
            if skipped:
                print(json.dumps({
                    "result": "FAIL",
                    "error": "SOURCE_INDEX_INVALID",
                    "indexes": skipped[:20],
                    "fix": "Every EXECUTION/SOURCE_INDEX/*.json must carry source_id/kind/source_path/source_digest and a present source file; a malformed index must not silently disappear.",
                }, ensure_ascii=False, indent=2))
                return 1
            registry = merge_admitted(registry, existing)
            for key in ("current_round", "round_refs", "conflicts"):
                if key in existing:
                    registry[key] = existing[key]
        elif skipped:
            print(json.dumps({
                "result": "FAIL",
                "error": "SOURCE_INDEX_INVALID",
                "indexes": skipped[:20],
            }, ensure_ascii=False, indent=2))
            return 1
        errors = validate(root, registry)
        if errors:
            print(json.dumps({"result": "FAIL", "errors": errors[:20]},
                             ensure_ascii=False, indent=2))
            return 1
        path_safety.write_text(root, path, canonical_text(registry))
        print(json.dumps({"result": "WROTE", "mode": registry.get("mode"),
                          "sources": [s.get("id") for s in registry.get("sources") or []],
                          "digest": digest_text(registry)},
                         ensure_ascii=False, indent=2))
        return 0
    registry = load(path, {})
    errors = validate(root, registry) if registry else ["SOURCE_REGISTRY_MISSING"]
    if registry and not errors:
        errors.extend(admission_problems(root, registry))
    print(json.dumps({"result": "PASS" if not errors else "FAIL", "errors": errors[:20]},
                     ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
