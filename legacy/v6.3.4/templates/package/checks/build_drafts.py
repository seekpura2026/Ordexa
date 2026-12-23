#!/usr/bin/env python3
"""M2: source-backed semantic drafts, independent review and promotion.

A draft is a skeleton, not a decision. It may quote source statements and list
what is missing, but it may not invent a business object, page, owner Task,
command, oracle or decision. An Agent fills those fields, an independent
reviewer binds a verdict to the exact draft digest, and only then may the
payload be promoted into the construction inputs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_source_index  # noqa: E402
import derivation  # noqa: E402
import path_safety  # noqa: E402
import source_registry_v6  # noqa: E402

DRAFT_DIR = "construction/DRAFTS"
ARCHIVE_DIR = "construction/DRAFT_ARCHIVE"
REVIEW_DIR = "EXECUTION/SEMANTIC_REVIEWS"
PROMOTION_LEDGER = "EXECUTION/SEMANTIC_PROMOTIONS.json"
DRAFT_KINDS = ("PRD_DERIVATION", "MODEL", "PLAN_MAPPING",
               "SEMANTIC_OWNERS", "PLAN_DECISIONS")
DRAFT_BY_KIND = {
    "PRD_DERIVATION": "prd-derivation",
    "MODEL": "model",
    "PLAN_MAPPING": "plan-mapping",
    "SEMANTIC_OWNERS": "semantic-owners",
    "PLAN_DECISIONS": "plan-decisions",
}
REVIEW_MODES = {"HUMAN", "INDEPENDENT_AGENT"}
VERDICTS = {"PASS", "PASS_WITH_LIMITATIONS", "REJECT"}
HEX = re.compile(r"^sha256:[0-9a-f]{64}$")
MODEL_FILES = ("objects.json", "transactions.json", "roles.json", "journeys.json",
               "pages.json", "providers.json", "ledger.json", "APPLICABILITY.json")


def _load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def _write(path: Path, data, root: Path | None = None) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if root is not None:
        path_safety.write_text(root, path, text)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _digest(data) -> str:
    text = json.dumps(data, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(text).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def draft_path(root: Path, draft_id: str) -> Path:
    return root / DRAFT_DIR / f"{draft_id}.json"


def missing_path(root: Path, draft_id: str) -> Path:
    return root / DRAFT_DIR / f"{draft_id}.missing.json"


def review_path(root: Path, draft_id: str) -> Path:
    return root / REVIEW_DIR / f"{draft_id}.json"


def draft_digest(doc: dict) -> str:
    return _digest(doc)


def _source_indexes(root: Path) -> list[tuple[str, str, dict]]:
    rows = []
    folder = root / "EXECUTION/SOURCE_INDEX"
    if not folder.is_dir():
        return rows
    for path in sorted(folder.glob("*.json")):
        doc = _load(path, {})
        if isinstance(doc, dict):
            rows.append((str(doc.get("source_id") or path.stem),
                         str(doc.get("kind") or "PRD").upper(), doc))
    return rows


def _missing(draft_id: str, items: list[dict]) -> dict:
    return {
        "draft": draft_id,
        "status": "DRAFT",
        "missing": items,
        "placeholders": [str(x.get("path")) for x in items if x.get("path")],
    }


def _draft(draft_id: str, kind: str, payload: dict, placeholders: list[str],
           source_refs: list[str], missing_ref: str) -> dict:
    return {
        "draft_id": draft_id,
        "draft_kind": kind,
        "status": "DRAFT",
        "placeholders": placeholders,
        "review_state": "PENDING",
        "builder_context": "build_drafts:semantic-drafts",
        "payload": payload,
        "missing_inputs_ref": missing_ref,
        "source_refs": source_refs,
        "created_at": _now(),
    }


def _source_ref(kind: str, doc: dict) -> str:
    return str(doc.get("source_path") or doc.get("source_id") or kind)


def _write_draft(root: Path, draft_id: str, kind: str, payload: dict,
                 placeholders: list[str], source_refs: list[str],
                 missing: list[dict]) -> dict:
    miss = _missing(draft_id, missing)
    miss_rel = missing_path(root, draft_id).relative_to(root).as_posix()
    _write(root / miss_rel, miss, root)
    doc = _draft(draft_id, kind, payload, placeholders, source_refs, miss_rel)
    _write(draft_path(root, draft_id), doc, root)
    return doc


def init(root: Path, *, force: bool = False) -> dict:
    """Create the five DRAFT skeletons from the canonical source indexes."""
    root = root.resolve()
    sources = _source_indexes(root)
    if not sources:
        raise ValueError("DRAFT_SOURCES_MISSING")
    existing = [path for path in (root / DRAFT_DIR).glob("*.json")
                if not path.name.endswith(".missing.json")] if (root / DRAFT_DIR).is_dir() else []
    if existing and not force:
        raise ValueError("DRAFT_ALREADY_EXISTS: use --force to regenerate")
    source_refs = [f"EXECUTION/SOURCE_INDEX/{sid}.json" for sid, _kind, _doc in sources]
    prd_doc = next((build_source_index.plan_view(doc, "PRD")
                    for sid, kind, doc in sources if kind == "PRD"), {})
    mapping_placeholder = {}
    prd_derivation = derivation.draft(root, prd_doc, mapping_placeholder)
    derivation_missing = []
    for row in prd_derivation.get("obligations") or []:
        sid = str(row.get("derivation_id") or "")
        for key in ("actor", "object", "oracle"):
            if not str(row.get(key) or "").strip():
                derivation_missing.append({
                    "path": f"PRD_DERIVATION.obligations.{sid}.{key}",
                    "reason": "semantic field is empty in the source-backed draft",
                    "severity": "P1", "owner": "planner",
                    "source": str((row.get("source_locators") or [""])[0]),
                })
    _write_draft(root, "prd-derivation", "PRD_DERIVATION", prd_derivation,
                 [x["path"] for x in derivation_missing], source_refs,
                 derivation_missing)

    model_missing = [
        {"path": f"MODEL.{name}", "reason": "model semantics must be supplied by the planner",
         "severity": "P0", "owner": "planner", "source": ", ".join(source_refs)}
        for name in MODEL_FILES
    ]
    model_payload = {
        "files": {
            "objects.json": {"schema_version": "1.0", "objects": []},
            "transactions.json": {"schema_version": "1.0", "transactions": []},
            "roles.json": {"schema_version": "1.0", "roles": []},
            "journeys.json": {"schema_version": "1.0", "journeys": []},
            "pages.json": {"schema_version": "1.0", "pages": []},
            "providers.json": {"schema_version": "1.0", "providers": []},
            "ledger.json": {"schema_version": "1.0", "accounts": [], "entry_types": [],
                            "reversal": [], "reconciliation": [], "invariants": []},
            "APPLICABILITY.json": {"schema_version": "1.0", "model_decision": "REQUIRED",
                                    "sections": {}, "review": {"verdict": "PENDING",
                                                               "reviewer": ""}},
        }
    }
    _write_draft(root, "model", "MODEL", model_payload,
                 [x["path"] for x in model_missing], source_refs, model_missing)

    mapping_missing = [
        {"path": f"PLAN_MAPPING.{name}", "reason": "plan semantics must be supplied by the planner",
         "severity": "P0", "owner": "planner", "source": ", ".join(source_refs)}
        for name in ("profile", "starts", "tasks", "acceptance")
    ]
    mapping_payload = {
        "package": {"name": "DRAFT", "version": "v0.1"},
        "profile": "",
        "hardening": False,
        "runtime_data_policy": {
            "mode": "REAL_ONLY", "runtime_mock": "FORBIDDEN",
            "demo_fallback": "FORBIDDEN", "final_commit": "NO_DEMO_RECORDS",
            "test_fixtures": "TESTS_ONLY_ISOLATED", "seed_data": "REFERENCE_ONLY",
            "external_unconfigured": "FAIL_CLOSED",
        },
        "starts": [], "tasks": [], "acceptance": [],
        "discovery": {
            "product": {"source": next((_source_ref(k, d) for _s, k, d in sources
                                        if k == "PRD"), "")},
            "system": {"source": next((_source_ref(k, d) for _s, k, d in sources
                                       if k in {"TECH_DESIGN", "API", "SPEC"}), "")},
            "merged": [],
        },
        "delta": {"mode": "GREENFIELD", "baseline": "ABSENT_GREENFIELD"},
    }
    _write_draft(root, "plan-mapping", "PLAN_MAPPING", mapping_payload,
                 [x["path"] for x in mapping_missing], source_refs, mapping_missing)

    entries = []
    owner_missing = []
    for sid, kind, doc in sources:
        for statement in doc.get("statements") or []:
            if not isinstance(statement, dict):
                continue
            stmt_id = str(statement.get("statement_id") or "")
            entries.append({"statement_id": stmt_id, "source_key": sid,
                            "source_kind": kind, "task_id": "", "rationale": "",
                            "status": "DRAFT"})
            owner_missing.append({
                "path": f"SEMANTIC_OWNERS.entries.{stmt_id}.task_id",
                "reason": "owner Task is not decided", "severity": "P1",
                "owner": "planner", "source": str(statement.get("source_locator") or ""),
            })
    owners_payload = {
        "schema_version": "1.0", "status": "DRAFT",
        "review": {"verdict": "PENDING", "reviewer": ""},
        "plan_digest": "", "entries": entries,
    }
    _write_draft(root, "semantic-owners", "SEMANTIC_OWNERS", owners_payload,
                 [x["path"] for x in owner_missing], source_refs, owner_missing)

    decisions_missing = [{
        "path": "PLAN_DECISIONS.decisions", "reason": "plan decisions must be recorded",
        "severity": "P1", "owner": "planner", "source": ", ".join(source_refs)}]
    decisions_payload = {
        "markdown": "# Plan decisions\n\n- [DRAFT] Record the real decisions, alternatives and evidence.\n"
    }
    _write_draft(root, "plan-decisions", "PLAN_DECISIONS", decisions_payload,
                 [x["path"] for x in decisions_missing], source_refs, decisions_missing)
    return {
        "result": "WRITTEN", "drafts": list(DRAFT_BY_KIND.values()),
        "missing": sum(len(_load(missing_path(root, d), {}).get("missing") or [])
                       for d in DRAFT_BY_KIND.values()),
    }


def _review_errors(root: Path, draft: dict, review: dict) -> list[str]:
    errors = []
    if not isinstance(review, dict):
        return ["SEMANTIC_REVIEW_MISSING"]
    for key in ("reviewer", "review_mode", "verdict", "content_digest"):
        if not str(review.get(key) or "").strip():
            errors.append(f"SEMANTIC_REVIEW_FIELD_MISSING: {key}")
    if str(review.get("review_mode") or "").upper() not in REVIEW_MODES:
        errors.append(f"SEMANTIC_REVIEW_MODE_INVALID: {review.get('review_mode')!r}")
    if str(review.get("verdict") or "").upper() not in VERDICTS:
        errors.append(f"SEMANTIC_REVIEW_VERDICT_INVALID: {review.get('verdict')!r}")
    if str(review.get("draft_id") or "") != str(draft.get("draft_id") or ""):
        errors.append("SEMANTIC_REVIEW_DRAFT_MISMATCH")
    reviewer_context = str(review.get("reviewer_context") or "").strip()
    builder_context = str(draft.get("builder_context") or "").strip()
    if not reviewer_context:
        errors.append("SEMANTIC_REVIEW_CONTEXT_MISSING")
    elif builder_context and reviewer_context == builder_context:
        errors.append("SEMANTIC_REVIEW_SELF_FORBIDDEN")
    if not HEX.fullmatch(str(review.get("content_digest") or "")):
        errors.append("SEMANTIC_REVIEW_DIGEST_INVALID")
    elif str(review.get("content_digest")) != draft_digest(draft):
        errors.append("SEMANTIC_REVIEW_STALE")
    return errors


def review(root: Path, draft_id: str, *, reviewer: str, review_mode: str,
           verdict: str, findings: list | None = None,
           reviewer_context: str = "") -> dict:
    root = root.resolve()
    draft = _load(draft_path(root, draft_id), None)
    if not isinstance(draft, dict):
        raise ValueError(f"DRAFT_MISSING: {draft_id}")
    if str(review_mode or "").upper() not in REVIEW_MODES:
        raise ValueError(f"SEMANTIC_REVIEW_MODE_INVALID: {review_mode!r}")
    if str(verdict or "").upper() not in VERDICTS:
        raise ValueError(f"SEMANTIC_REVIEW_VERDICT_INVALID: {verdict!r}")
    if not str(reviewer or "").strip():
        raise ValueError("SEMANTIC_REVIEW_REVIEWER_MISSING")
    reviewer_context = str(reviewer_context or f"{reviewer}-context").strip()
    builder_context = str(draft.get("builder_context") or "").strip()
    if not reviewer_context or reviewer_context == builder_context:
        raise ValueError("SEMANTIC_REVIEW_SELF_FORBIDDEN: reviewer context equals builder context")
    return {
        "review_id": draft_id,
        "draft_id": draft_id,
        "reviewer": reviewer,
        "reviewer_context": reviewer_context,
        "review_mode": str(review_mode).upper(),
        "verdict": str(verdict).upper(),
        "content_digest": draft_digest(draft),
        "findings": findings if isinstance(findings, list) else [],
        "reviewed_at": _now(),
    }


def write_review(root: Path, review_doc: dict) -> Path:
    target = review_path(root, str(review_doc.get("draft_id") or ""))
    _write(target, review_doc, root)
    return target


def _unresolved(value) -> bool:
    if isinstance(value, str):
        upper = value.upper()
        return any(token in upper for token in ("TBD", "PLACEHOLDER", "AUTO-DRAFT"))
    if isinstance(value, list):
        return any(_unresolved(x) for x in value)
    if isinstance(value, dict):
        return any(_unresolved(x) for x in value.values())
    return False


def _promotion_targets(draft: dict) -> dict[str, str]:
    kind = str(draft.get("draft_kind") or "")
    if kind == "PRD_DERIVATION":
        return {"construction/PRD_DERIVATION.json": "json"}
    if kind == "PLAN_MAPPING":
        return {"construction/PLAN_MAPPING.json": "json"}
    if kind == "SEMANTIC_OWNERS":
        return {"EXECUTION/SEMANTIC_OWNERS.json": "json"}
    if kind == "PLAN_DECISIONS":
        return {"PLAN_DECISIONS.md": "markdown"}
    if kind == "MODEL":
        files = (draft.get("payload") or {}).get("files") or {}
        if not isinstance(files, dict):
            return {}
        targets = {}
        for name in files:
            if name not in MODEL_FILES:
                continue
            targets[f"MODEL/{name}"] = "json"
        return targets
    return {}


def promote(root: Path, draft_id: str) -> dict:
    root = root.resolve()
    draft = _load(draft_path(root, draft_id), None)
    if not isinstance(draft, dict):
        raise ValueError(f"DRAFT_MISSING: {draft_id}")
    review_doc = _load(review_path(root, draft_id), {})
    errors = _review_errors(root, draft, review_doc)
    if errors:
        raise ValueError("; ".join(errors[:8]))
    if str(review_doc.get("verdict")).upper() == "REJECT":
        raise ValueError("SEMANTIC_REVIEW_REJECTED")
    if draft.get("placeholders"):
        raise ValueError("SEMANTIC_DRAFT_INCOMPLETE: placeholders remain")
    missing = _load(root / str(draft.get("missing_inputs_ref") or ""), {})
    if isinstance(missing, dict) and missing.get("missing"):
        raise ValueError("SEMANTIC_DRAFT_INCOMPLETE: missing semantic inputs remain")
    if _unresolved(draft.get("payload")):
        raise ValueError("SEMANTIC_DRAFT_PLACEHOLDER: TBD/PLACEHOLDER/AUTO-DRAFT remains")
    targets = _promotion_targets(draft)
    if not targets:
        raise ValueError("SEMANTIC_DRAFT_NO_TARGET")
    payload = draft.get("payload") if isinstance(draft.get("payload"), dict) else {}
    for rel, kind in targets.items():
        if kind == "markdown":
            text = str(payload.get("markdown") or "")
            if not text.strip():
                raise ValueError(f"SEMANTIC_DRAFT_EMPTY: {rel}")
            target = root / rel
            path_safety.write_text(root, target,
                                   text if text.endswith("\n") else text + "\n")
        else:
            if rel.startswith("MODEL/"):
                value = (payload.get("files") or {}).get(rel.split("/", 1)[1])
            else:
                value = payload
            if not isinstance(value, dict):
                raise ValueError(f"SEMANTIC_DRAFT_EMPTY: {rel}")
            _write(root / rel, value, root)
    ledger_path = root / PROMOTION_LEDGER
    ledger = _load(ledger_path, {}) or {}
    rows = [x for x in ledger.get("promotions") or [] if isinstance(x, dict)]
    target_digests = {}
    for rel in targets:
        target = root / rel
        target_digests[rel] = ("sha256:" + hashlib.sha256(target.read_bytes()).hexdigest()
                               if target.is_file() else "")
    rows.append({
        "draft_id": draft_id, "draft_kind": draft.get("draft_kind"),
        "draft_digest": draft_digest(draft),
        "review_ref": review_path(root, draft_id).relative_to(root).as_posix(),
        "targets": targets, "target_digests": target_digests, "promoted_at": _now(),
    })
    _write(ledger_path, {"schema_version": "1.0", "promotions": rows}, root)
    archive = root / ARCHIVE_DIR
    archive.mkdir(parents=True, exist_ok=True)
    draft_path(root, draft_id).replace(archive / draft_path(root, draft_id).name)
    missing_file = root / str(draft.get("missing_inputs_ref") or "")
    if missing_file.is_file():
        missing_file.replace(archive / missing_file.name)
    return {"result": "PROMOTED", "draft_id": draft_id, "targets": sorted(targets)}


def draft_errors(root: Path) -> list[str]:
    errors = []
    folder = root / DRAFT_DIR
    if folder.is_dir():
        for path in sorted(folder.rglob("*.json")):
            doc = _load(path, {})
            if not isinstance(doc, dict):
                continue
            if str(doc.get("status") or "").upper() == "DRAFT":
                errors.append(f"PLAN_DRAFT_REJECTED: {path.relative_to(root).as_posix()}")
    mapping = _load(root / "construction/PLAN_MAPPING.json", {})
    if isinstance(mapping, dict) and str(mapping.get("status") or "").upper() == "DRAFT":
        errors.append("PLAN_DRAFT_REJECTED: construction/PLAN_MAPPING.json")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="command", required=True)
    init_p = sub.add_parser("init")
    init_p.add_argument("--root", default=".")
    init_p.add_argument("--force", action="store_true")
    rev_p = sub.add_parser("review")
    rev_p.add_argument("--root", default=".")
    rev_p.add_argument("--draft", required=True)
    rev_p.add_argument("--reviewer", required=True)
    rev_p.add_argument("--reviewer-context", default="")
    rev_p.add_argument("--review-mode", required=True)
    rev_p.add_argument("--verdict", required=True)
    rev_p.add_argument("--findings", default="[]")
    rev_p.add_argument("--write", action="store_true")
    pro_p = sub.add_parser("promote")
    pro_p.add_argument("--root", default=".")
    pro_p.add_argument("--draft", required=True)
    check = sub.add_parser("check")
    check.add_argument("--root", default=".")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    try:
        if args.command == "init":
            print(json.dumps(init(root, force=args.force), ensure_ascii=False))
            return 0
        if args.command == "review":
            findings = json.loads(args.findings)
            doc = review(root, args.draft, reviewer=args.reviewer,
                         review_mode=args.review_mode, verdict=args.verdict,
                         findings=findings,
                         reviewer_context=args.reviewer_context)
            if args.write:
                target = write_review(root, doc)
                print(json.dumps({"result": "WRITTEN",
                                  "path": target.relative_to(root).as_posix(),
                                  "content_digest": doc["content_digest"]},
                                 ensure_ascii=False))
            else:
                print(json.dumps(doc, ensure_ascii=False, indent=2))
            return 0
        if args.command == "promote":
            print(json.dumps(promote(root, args.draft), ensure_ascii=False))
            return 0
        errors = draft_errors(root)
        print(json.dumps({"result": "PASS" if not errors else "FAIL",
                          "errors": errors[:20]}, ensure_ascii=False))
        return 0 if not errors else 1
    except ValueError as exc:
        print(json.dumps({"result": "FAIL", "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
