#!/usr/bin/env python3
"""M1-4: one intake review ledger and one round ledger.

Every accepted source index belongs to a numbered intake round. A round is
admitted only when each PRESENT source has a non-self review whose
content_digest matches the current SOURCE_INDEX and whose verdict is PASS or
PASS_WITH_LIMITATIONS. The round digest is the epoch input for later execution
rounds.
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
import source_registry_v6  # noqa: E402
import path_safety  # noqa: E402

SCHEMA_VERSION = "1.0"
ROUND_DIR = "EXECUTION/INTAKE_ROUNDS"
REVIEW_DIR = "EXECUTION/INTAKE_REVIEWS"
ROUND_ID = re.compile(r"^R[0-9]+$")
SOURCE_ID = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
HEX = re.compile(r"^sha256:[0-9a-f]{64}$")
REVIEW_MODES = {"HUMAN", "INDEPENDENT_AGENT"}
VERDICTS = {"PASS", "PASS_WITH_LIMITATIONS", "REJECT"}


def _load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def _digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_text(doc: dict) -> str:
    return json.dumps(doc, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def round_digest(doc: dict) -> str:
    return "sha256:" + hashlib.sha256(canonical_text(doc).encode("utf-8")).hexdigest()


def review_path(root: Path, review_id: str) -> Path:
    return root / REVIEW_DIR / f"{review_id}.json"


def round_path(root: Path, round_id: str) -> Path:
    return root / ROUND_DIR / f"{round_id}.json"


def source_index_path(root: Path, source_id: str) -> Path:
    return root / "EXECUTION/SOURCE_INDEX" / f"{source_id}.json"


def _findings_problems(findings, verdict: str | None = None) -> list[str]:
    problems = []
    if not isinstance(findings, list):
        return ["findings must be an array"]
    passing = str(verdict or "").upper() in {"PASS", "PASS_WITH_LIMITATIONS"}
    for index, row in enumerate(findings):
        if not isinstance(row, dict):
            problems.append(f"finding[{index}] must be an object")
            continue
        for key in ("finding_id", "severity", "code", "owner", "status"):
            if not str(row.get(key) or "").strip():
                problems.append(f"finding[{index}].{key} is missing")
        severity = str(row.get("severity") or "").upper()
        status = str(row.get("status") or "").upper()
        if severity not in {"P0", "P1", "P2", "P3", "INFO"}:
            problems.append(f"finding[{index}].severity is invalid")
        if status not in {"OPEN", "CLOSED", "WAIVED"}:
            problems.append(f"finding[{index}].status is invalid")
        if passing and severity in {"P0", "P1"} and status == "OPEN":
            problems.append(
                f"finding[{index}]: INTAKE_REVIEW_BLOCKING_FINDING_OPEN: "
                f"{row.get('finding_id')}:{severity}")
        if severity in {"P0", "P1"} and status == "CLOSED":
            for key in ("fix_ref", "recheck_ref"):
                if not str(row.get(key) or "").strip():
                    problems.append(
                        f"finding[{index}]: INTAKE_REVIEW_CLOSED_WITHOUT_{key.upper()}: "
                        f"{row.get('finding_id')}")
        if severity in {"P0", "P1"} and status == "WAIVED":
            if not str(row.get("waiver_owner") or "").strip() \
                    or not str(row.get("waiver_reason") or "").strip():
                problems.append(
                    f"finding[{index}]: INTAKE_REVIEW_WAIVER_INCOMPLETE: "
                    f"{row.get('finding_id')}")
    return problems


def validate_review(root: Path, doc: dict) -> list[str]:
    errors = []
    if not isinstance(doc, dict):
        return ["INTAKE_REVIEW_INVALID"]
    for key in ("review_id", "round_id", "source_id", "reviewer",
                "review_mode", "verdict", "content_digest"):
        if not str(doc.get(key) or "").strip():
            errors.append(f"INTAKE_REVIEW_FIELD_MISSING: {key}")
    reviewer = str(doc.get("reviewer") or "").strip()
    if reviewer and ((reviewer.startswith("<") and reviewer.endswith(">"))
                     or reviewer.lower() in {"independent reviewer", "reviewer", "todo", "tbd"}):
        errors.append("INTAKE_REVIEW_REVIEWER_PLACEHOLDER")
    if not ROUND_ID.fullmatch(str(doc.get("round_id") or "")):
        errors.append(f"INTAKE_ROUND_ID_INVALID: {doc.get('round_id')!r}")
    if not SOURCE_ID.fullmatch(str(doc.get("source_id") or "")):
        errors.append(f"INTAKE_SOURCE_ID_INVALID: {doc.get('source_id')!r}")
    if str(doc.get("review_mode") or "").upper() not in REVIEW_MODES:
        errors.append(f"INTAKE_REVIEW_MODE_INVALID: {doc.get('review_mode')!r}")
    if str(doc.get("verdict") or "").upper() not in VERDICTS:
        errors.append(f"INTAKE_REVIEW_VERDICT_INVALID: {doc.get('verdict')!r}")
    if not HEX.fullmatch(str(doc.get("content_digest") or "")):
        errors.append("INTAKE_REVIEW_DIGEST_INVALID")
    index = source_index_path(root, str(doc.get("source_id") or ""))
    if not index.is_file():
        errors.append("INTAKE_SOURCE_INDEX_MISSING")
    elif _digest(index) != str(doc.get("content_digest")):
        errors.append("INTAKE_REVIEW_STALE")
    errors.extend(_findings_problems(doc.get("findings"),
                                     str(doc.get("verdict") or "")))
    return errors


def build_review(root: Path, round_id: str, source_id: str, *, reviewer: str,
                 review_mode: str, verdict: str, findings: list | None = None,
                 content_digest: str | None = None) -> dict:
    root = root.resolve()
    if not ROUND_ID.fullmatch(round_id or ""):
        raise ValueError(f"INTAKE_ROUND_ID_INVALID: {round_id!r}")
    if not SOURCE_ID.fullmatch(source_id or ""):
        raise ValueError(f"INTAKE_SOURCE_ID_INVALID: {source_id!r}")
    if str(review_mode or "").upper() not in REVIEW_MODES:
        raise ValueError(f"INTAKE_REVIEW_MODE_INVALID: {review_mode!r}")
    if str(verdict or "").upper() not in VERDICTS:
        raise ValueError(f"INTAKE_REVIEW_VERDICT_INVALID: {verdict!r}")
    if not str(reviewer or "").strip():
        raise ValueError("INTAKE_REVIEW_REVIEWER_MISSING")
    index = source_index_path(root, source_id)
    if not index.is_file():
        raise ValueError(f"INTAKE_SOURCE_INDEX_MISSING: {source_id}")
    digest = content_digest or _digest(index)
    if not HEX.fullmatch(digest):
        raise ValueError(f"INTAKE_REVIEW_DIGEST_INVALID: {digest!r}")
    findings = findings if isinstance(findings, list) else []
    problems = _findings_problems(findings, verdict)
    if problems:
        raise ValueError("; ".join(problems))
    return {
        "review_id": f"{round_id}-{source_id}",
        "round_id": round_id,
        "source_id": source_id,
        "reviewer": reviewer,
        "review_mode": str(review_mode).upper(),
        "verdict": str(verdict).upper(),
        "content_digest": digest,
        "findings": findings,
    }


def write_review(root: Path, doc: dict) -> Path:
    target = review_path(root, str(doc.get("review_id") or ""))
    path_safety.write_text(root, target,
                           json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
    return target


def build_round(root: Path, round_id: str, supersedes: str | None = None) -> dict:
    root = root.resolve()
    if not ROUND_ID.fullmatch(round_id or ""):
        raise ValueError(f"INTAKE_ROUND_ID_INVALID: {round_id!r}")
    if round_path(root, round_id).is_file():
        raise ValueError(f"INTAKE_ROUND_ID_REUSED: {round_id}; create a new round id "
                         f"for a changed source set or review")
    registry = source_registry_v6.load(root / "EXECUTION/SOURCE_REGISTRY.json", {}) or {}
    problems = source_registry_v6.validate(root, registry)
    if problems:
        raise ValueError("; ".join(problems[:8]))
    sources = [s for s in registry.get("sources") or []
               if isinstance(s, dict) and str(s.get("status") or "").upper() == "PRESENT"]
    if not sources:
        raise ValueError("INTAKE_ROUND_NO_PRESENT_SOURCES")
    source_digests = {}
    index_digests = {}
    review_refs = []
    rejected = False
    for source in sources:
        sid = str(source.get("id") or "")
        index = source_index_path(root, sid)
        if not index.is_file():
            raise ValueError(f"INTAKE_SOURCE_INDEX_MISSING: {sid}")
        review_file = review_path(root, f"{round_id}-{sid}")
        review = _load(review_file, {})
        errors = validate_review(root, review if isinstance(review, dict) else {})
        if errors:
            raise ValueError(f"{sid}: " + "; ".join(errors[:6]))
        if str(review.get("round_id")) != round_id:
            raise ValueError(f"INTAKE_REVIEW_ROUND_MISMATCH: {sid}")
        if str(review.get("source_id")) != sid:
            raise ValueError(f"INTAKE_REVIEW_SOURCE_MISMATCH: {sid}:{review.get('source_id')}")
        if str(review.get("verdict")).upper() == "REJECT":
            rejected = True
        source_digests[sid] = str(source.get("digest") or "")
        index_digests[sid] = _digest(index)
        review_refs.append(review_file.relative_to(root).as_posix())
    conflicts = [c for c in registry.get("conflicts") or [] if isinstance(c, dict)]
    open_conflicts = [str(c.get("conflict_id")) for c in conflicts
                      if str(c.get("status") or "").upper() == "OPEN"]
    status = "REJECTED" if rejected or open_conflicts else "ADMITTED"
    return {
        "round_id": round_id,
        "supersedes": supersedes,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sources": [str(s.get("id")) for s in sources],
        "source_digests": source_digests,
        "index_digests": index_digests,
        "review_refs": review_refs,
        "status": status,
        "open_questions": [],
        "conflict_ids": open_conflicts,
    }


def write_round(root: Path, doc: dict) -> Path:
    round_id = str(doc.get("round_id") or "")
    if not ROUND_ID.fullmatch(round_id):
        raise ValueError(f"INTAKE_ROUND_ID_INVALID: {round_id!r}")
    target = round_path(root, round_id)
    if target.exists():
        raise ValueError(f"INTAKE_ROUND_ID_REUSED: {round_id}")
    path_safety.write_text(root, target,
                           json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
    registry_path = root / "EXECUTION/SOURCE_REGISTRY.json"
    registry = source_registry_v6.load(registry_path, {}) or {}
    if isinstance(registry, dict):
        rel = target.relative_to(root).as_posix()
        registry["current_round"] = str(doc.get("round_id"))
        refs = [str(x) for x in (registry.get("round_refs") or [])]
        if rel not in refs:
            refs.append(rel)
        registry["round_refs"] = refs
        path_safety.write_text(root, registry_path,
                               json.dumps(registry, ensure_ascii=False, indent=2) + "\n")
    return target


def validate_round(root: Path, doc: dict) -> list[str]:
    if not isinstance(doc, dict):
        return ["INTAKE_ROUND_INVALID: expected a JSON object"]
    errors = []
    if not isinstance(doc, dict):
        return ["INTAKE_ROUND_INVALID"]
    round_id = str(doc.get("round_id") or "")
    if not ROUND_ID.fullmatch(round_id):
        errors.append(f"INTAKE_ROUND_ID_INVALID: {round_id!r}")
    if "supersedes" not in doc:
        errors.append("INTAKE_ROUND_SUPERSEDES_MISSING")
    sources = doc.get("sources")
    if not isinstance(sources, list) or not sources:
        errors.append("INTAKE_ROUND_SOURCES_MISSING")
        sources = []
    if any(not SOURCE_ID.fullmatch(str(sid)) for sid in sources):
        errors.append("INTAKE_ROUND_SOURCE_ID_INVALID")
    if len({str(sid) for sid in sources}) != len(sources):
        errors.append("INTAKE_ROUND_SOURCE_DUPLICATE")
    source_digests = doc.get("source_digests")
    if not isinstance(source_digests, dict) or not source_digests:
        errors.append("INTAKE_ROUND_SOURCE_DIGESTS_MISSING")
        source_digests = {}
    index_digests = doc.get("index_digests")
    if not isinstance(index_digests, dict) or not index_digests:
        errors.append("INTAKE_ROUND_INDEX_DIGESTS_MISSING")
        index_digests = {}
    source_set = {str(sid) for sid in sources}
    if set(map(str, source_digests)) != source_set:
        errors.append("INTAKE_ROUND_SOURCE_DIGEST_COVERAGE")
    if set(map(str, index_digests)) != source_set:
        errors.append("INTAKE_ROUND_INDEX_DIGEST_COVERAGE")
    for sid, declared in source_digests.items():
        if not HEX.fullmatch(str(declared or "")):
            errors.append(f"INTAKE_ROUND_SOURCE_DIGEST_INVALID: {sid}")
            continue
        index = source_index_path(root, str(sid))
        if index.is_file():
            index_doc = _load(index, {}) or {}
            source_rel = str(index_doc.get("source_path") or "")
            source_path = root / source_rel if source_rel else None
            if source_path is not None and source_path.is_file():
                # The registry and the parser hash canonical UTF-8 text
                # (BOM stripped, universal newlines). Hashing raw bytes here
                # rejects a valid CRLF/BOM PRD as stale.
                actual = source_registry_v6._path_digest(root, source_rel)
                if actual != str(declared):
                    errors.append(f"INTAKE_ROUND_SOURCE_STALE: {sid}")
    refs = doc.get("review_refs")
    if not isinstance(refs, list) or not refs:
        errors.append("INTAKE_ROUND_REVIEW_REFS_MISSING")
        refs = []
    if len({str(ref) for ref in refs}) != len(refs):
        errors.append("INTAKE_ROUND_REVIEW_DUPLICATE")
    if str(doc.get("status") or "").upper() not in {"ADMITTED", "REJECTED", "SUPERSEDED"}:
        errors.append("INTAKE_ROUND_STATUS_INVALID")
    for sid, declared in index_digests.items():
        index = source_index_path(root, str(sid))
        if not index.is_file():
            errors.append(f"INTAKE_SOURCE_INDEX_MISSING: {sid}")
        elif _digest(index) != str(declared):
            errors.append(f"INTAKE_ROUND_STALE: {sid}")
    review_sources: list[str] = []
    for ref in refs:
        path = root / str(ref)
        review = _load(path, {})
        errors.extend(f"{ref}: {e}" for e in validate_review(root, review if isinstance(review, dict) else {}))
        if isinstance(review, dict):
            if str(review.get("round_id")) != round_id:
                errors.append(f"{ref}: INTAKE_REVIEW_ROUND_MISMATCH")
            review_source = str(review.get("source_id") or "")
            review_sources.append(review_source)
            if review_source not in source_set:
                errors.append(f"{ref}: INTAKE_REVIEW_SOURCE_MISMATCH: {review_source}")
    if sorted(review_sources) != sorted(source_set):
        errors.append("INTAKE_ROUND_REVIEW_SOURCE_COVERAGE")
    if str(doc.get("status") or "").upper() == "ADMITTED":
        for ref in refs:
            review = _load(root / str(ref), {})
            if isinstance(review, dict) and str(review.get("verdict")).upper() == "REJECT":
                errors.append(f"{ref}: INTAKE_ROUND_ADMITTED_WITH_REJECT")
    return errors


def round_coverage_problems(root: Path, doc: dict, registry: dict) -> list[str]:
    """The current round must admit exactly the registry's PRESENT sources.

    A round is evidence for one source set. Adding or removing a source after
    admission must force a new round; otherwise the new source compiles without
    any intake review, or a reviewed source disappears without adjudication.
    """
    if not isinstance(doc, dict) or not isinstance(registry, dict):
        return ["INTAKE_ROUND_COVERAGE_INVALID"]
    errors = list(validate_round(root, doc))
    declared = {str(sid) for sid in (doc.get("sources") or [])}
    present = {str(s.get("id")) for s in registry.get("sources") or []
               if isinstance(s, dict)
               and str(s.get("status") or "").upper() == "PRESENT"}
    if declared != present:
        errors.append(
            "SOURCE_ROUND_COVERAGE_MISMATCH: round="
            f"{sorted(declared)} registry={sorted(present)}")
    rows = {str(s.get("id")): s for s in registry.get("sources") or []
            if isinstance(s, dict)}
    source_digests = doc.get("source_digests")
    source_digests = source_digests if isinstance(source_digests, dict) else {}
    for sid in sorted(declared & present):
        row = rows.get(sid) or {}
        if str(source_digests.get(sid) or "") != str(row.get("digest") or ""):
            errors.append(f"SOURCE_ROUND_SOURCE_DIGEST_MISMATCH: {sid}")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="command", required=True)
    review = sub.add_parser("review")
    review.add_argument("--root", default=".")
    review.add_argument("--round", required=True)
    review.add_argument("--source", required=True)
    review.add_argument("--reviewer", required=True)
    review.add_argument("--review-mode", required=True)
    review.add_argument("--verdict", required=True)
    review.add_argument("--findings", default="[]")
    review.add_argument("--content-digest")
    review.add_argument("--write", action="store_true")
    create = sub.add_parser("create")
    create.add_argument("--root", default=".")
    create.add_argument("--round", required=True)
    create.add_argument("--supersedes")
    create.add_argument("--write", action="store_true")
    verify = sub.add_parser("verify")
    verify.add_argument("--root", default=".")
    verify.add_argument("--round", required=True)
    digest = sub.add_parser("digest")
    digest.add_argument("--root", default=".")
    digest.add_argument("--round", required=True)
    args = ap.parse_args()
    root = Path(args.root).resolve()
    try:
        if args.command == "review":
            findings = json.loads(args.findings)
            doc = build_review(root, args.round, args.source,
                               reviewer=args.reviewer, review_mode=args.review_mode,
                               verdict=args.verdict, findings=findings,
                               content_digest=args.content_digest)
            errors = validate_review(root, doc)
            if errors:
                print(json.dumps({"result": "FAIL", "errors": errors}, ensure_ascii=False))
                return 1
            if args.write:
                target = write_review(root, doc)
                print(json.dumps({"result": "WRITTEN",
                                  "path": target.relative_to(root).as_posix()},
                                 ensure_ascii=False))
            else:
                print(json.dumps(doc, ensure_ascii=False, indent=2))
            return 0
        if args.command == "create":
            doc = build_round(root, args.round, args.supersedes)
            errors = validate_round(root, doc)
            if errors:
                print(json.dumps({"result": "FAIL", "errors": errors}, ensure_ascii=False))
                return 1
            if args.write:
                target = write_round(root, doc)
                print(json.dumps({"result": "WRITTEN",
                                  "path": target.relative_to(root).as_posix(),
                                  "status": doc["status"]}, ensure_ascii=False))
            else:
                print(json.dumps(doc, ensure_ascii=False, indent=2))
            return 0
        doc = _load(round_path(root, args.round), {})
        if not isinstance(doc, dict):
            print(json.dumps({"result": "FAIL", "error": "ROUND_MISSING"},
                             ensure_ascii=False))
            return 1
        if args.command == "verify":
            errors = validate_round(root, doc)
            if str(doc.get("status") or "").upper() != "ADMITTED":
                errors.append(f"INTAKE_ROUND_NOT_ADMITTED: {doc.get('status')!r}")
            print(json.dumps({"result": "PASS" if not errors else "FAIL",
                              "errors": errors[:20]}, ensure_ascii=False))
            return 0 if not errors else 1
        print(json.dumps({"result": "PASS", "round_digest": round_digest(doc)},
                         ensure_ascii=False))
        return 0
    except ValueError as exc:
        print(json.dumps({"result": "FAIL", "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
