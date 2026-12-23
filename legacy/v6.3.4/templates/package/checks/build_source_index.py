#!/usr/bin/env python3
"""Build the single v6 SOURCE_INDEX for a source.

M1-1/M1-2: the canonical index is EXECUTION/SOURCE_INDEX/<source_id>.json.
This module reuses the existing Markdown parser (build_prd_index.build) but
normalizes its output to the v6 SOURCE_INDEX contract. PRD/TECH_DESIGN are not
special-cased: they go through the same source index path.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_prd_index  # noqa: E402
import path_safety  # noqa: E402

SCHEMA_VERSION = "6.0"
HEX = re.compile(r"^sha256:[0-9a-f]{64}$")
UNNORMALIZED_SUFFIXES = {".pdf", ".doc", ".docx", ".html", ".htm",
                         ".xls", ".xlsx"}


def index_path(root: Path, source_id: str) -> Path:
    return root / "EXECUTION/SOURCE_INDEX" / f"{source_id}.json"


def resolve(root: Path, source_id: str) -> dict:
    path = index_path(root, source_id)
    if not path.is_file():
        raise ValueError(f"SOURCE_INDEX_MISSING: {source_id}:{path.relative_to(root)}")
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise ValueError(f"SOURCE_INDEX_INVALID: {source_id}")
    return doc


def _review_errors(review: dict) -> list[str]:
    if not isinstance(review, dict):
        return ["SOURCE_REVIEW_INVALID"]
    errors = []
    if not str(review.get("reviewer") or "").strip():
        errors.append("SOURCE_REVIEW_REVIEWER_MISSING")
    if str(review.get("review_mode") or "").upper() not in {"HUMAN", "INDEPENDENT_AGENT"}:
        errors.append("SOURCE_REVIEW_MODE_INVALID")
    if str(review.get("verdict") or "").upper() not in {"PASS", "PASS_WITH_LIMITATIONS", "REJECT"}:
        errors.append("SOURCE_REVIEW_VERDICT_INVALID")
    if not HEX.fullmatch(str(review.get("content_digest") or "")):
        errors.append("SOURCE_REVIEW_DIGEST_INVALID")
    return errors


def _statement_view(row: dict) -> dict:
    task_id = str(row.get("task_id") or "")
    if task_id == "UNASSIGNED":
        task_id = None
    case_ids = [str(x) for x in (row.get("case_ids") or []) if str(x)]
    if task_id and case_ids:
        coverage = "COVERED"
    elif task_id:
        coverage = "PARTIAL"
    else:
        coverage = "UNCOVERED"
    out = {
        "statement_id": str(row.get("statement_id") or ""),
        "block_id": str(row.get("block_id") or ""),
        "section_id": str(row.get("section_id") or ""),
        "class": str(row.get("class") or "UNCLASSIFIED"),
        "classification": str(row.get("classification") or ""),
        "text": str(row.get("text") or ""),
        "text_truncated": bool(row.get("text_truncated")),
        "source_locator": str(row.get("source_locator") or ""),
        "line_start": int(row.get("line_start") or 1),
        "line_end": int(row.get("line_end") or 1),
        "obligation_index": int(row.get("obligation_index") or 0),
        "obligation_count": int(row.get("obligation_count") or 1),
        "text_span": list(row.get("text_span") or []),
        "task_id": task_id,
        "case_ids": case_ids,
        "coverage": coverage,
        "text_sha256": str(row.get("text_sha256") or ""),
    }
    if row.get("table_columns") is not None:
        out["table_columns"] = list(row.get("table_columns") or [])
    if row.get("table_row") is not None:
        out["table_row"] = dict(row.get("table_row") or {})
    return out


def _block_view(row: dict) -> dict:
    out = {
        "block_id": str(row.get("block_id") or ""),
        "section_id": str(row.get("section_id") or ""),
        "line_start": int(row.get("line_start") or 1),
        "line_end": int(row.get("line_end") or 1),
        "text": str(row.get("text") or ""),
        "text_truncated": bool(row.get("text_truncated")),
        "text_sha256": str(row.get("text_sha256") or ""),
        "digest": str(row.get("text_sha256") or ""),
        "source_locator": str(row.get("source_locator") or ""),
        "disposition": str(row.get("disposition") or ""),
        "classes": [str(x) for x in (row.get("classes") or [])],
        "classification": str(row.get("classification") or ""),
    }
    # Parser-excluded blocks (tables, fences, comments, rules) deliberately
    # carry no live class/obligation_count. Coercing them to UNCLASSIFIED/1
    # makes the canonical ledger disagree with its own source parse and
    # triggers PRD_BLOCK_EXCLUDED_LIVE / PRD_BLOCK_SOURCE_MISMATCH.
    if row.get("obligation_count") is not None:
        out["obligation_count"] = int(row["obligation_count"])
    if row.get("class") is not None:
        out["class"] = str(row["class"])
    for key in ("statement_id", "exclude_reason", "excluded_by", "exclusion_owner",
                "exclusion_decision", "original_class"):
        if row.get(key) is not None:
            out[key] = str(row.get(key) or "")
    for key in ("statement_ids", "original_statement_ids"):
        if row.get(key) is not None:
            out[key] = [str(x) for x in (row.get(key) or [])]
    if row.get("was_normative") is not None:
        out["was_normative"] = bool(row.get("was_normative"))
    return out


def _section_view(row: dict) -> dict:
    out = {
        "section_id": str(row.get("section_id") or ""),
        "title": str(row.get("title") or ""),
        "start_line": int(row.get("start_line") or 1),
        "end_line": int(row.get("end_line") or 1),
        "digest": str(row.get("sha256") or ""),
        "status": str(row.get("status") or "EXTRACTED"),
    }
    for key in ("block_ids", "statement_ids"):
        if row.get(key) is not None:
            out[key] = [str(x) for x in (row.get(key) or [])]
    return out


def _coverage_view(row: dict) -> dict:
    out = {}
    for key in ("must_total", "must_assigned", "must_with_case", "should_total",
                "could_total", "non_goal_total", "open_total", "unclassified",
                "orphan", "blocks_total", "blocks_statements", "blocks_excluded",
                "blocks_unclassified", "blocks_unaccounted",
                "excluded_without_reason", "adjudicated_total",
                "blocks_unreviewed"):
        if key in row:
            out[key] = int(row.get(key) or 0)
    if "coverage_percent" in row:
        out["coverage_percent"] = float(row.get("coverage_percent") or 0.0)
    return out


def from_ledger(raw: dict, source_id: str, *, kind: str, review_ref: str,
                review: dict) -> dict:
    """Normalize one parser ledger into the canonical v6 SOURCE_INDEX.

    The canonical index keeps the complete block/statement ledger, not a
    summary: build_plan and the package gates must be able to prove that the
    reviewed index is the deterministic parse of its source.
    """
    errors = _review_errors(review)
    if errors:
        raise ValueError("; ".join(errors))
    if not source_id or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", source_id):
        raise ValueError(f"SOURCE_ID_INVALID: {source_id!r}")
    if not str(review_ref or "").strip():
        raise ValueError("SOURCE_REVIEW_REF_MISSING")
    input_errors = [str(x) for x in (raw.get("input_errors") or [])]
    if input_errors:
        raise ValueError("; ".join(input_errors))
    meta = raw.get(source_id) if isinstance(raw.get(source_id), dict) else {}
    source_digest = str(meta.get("digest") or "")
    source_path = str(meta.get("path") or "")
    if not HEX.fullmatch(source_digest):
        raise ValueError(f"SOURCE_DIGEST_INVALID: {source_id}")
    if not source_path:
        raise ValueError(f"SOURCE_PATH_MISSING: {source_id}")
    if Path(source_path).suffix.lower() in UNNORMALIZED_SUFFIXES:
        raise ValueError(
            f"SOURCE_CONVERSION_REQUIRED: {source_path}; normalize with source_conversion.py")

    doc = {
        "schema_version": SCHEMA_VERSION,
        "source_id": source_id,
        "kind": str(kind or "PRD").upper(),
        "source_path": source_path,
        "source_digest": source_digest,
        "source_lines": int(meta.get("lines") or 0),
        "block_schema_version": str(raw.get("schema_version") or ""),
        "block_parser": str(raw.get("block_parser") or ""),
        "sections": [_section_view(s) for s in raw.get("sections") or [] if isinstance(s, dict)],
        "blocks": [_block_view(b) for b in raw.get("blocks") or [] if isinstance(b, dict)],
        "processed_ranges": [dict(r) for r in raw.get("processed_ranges") or [] if isinstance(r, dict)],
        "statements": [_statement_view(s) for s in raw.get("statements") or [] if isinstance(s, dict)],
        "coverage": _coverage_view(raw.get("coverage") if isinstance(raw.get("coverage"), dict) else {}),
        "review_ref": str(review_ref),
        "review": dict(review),
    }
    if raw.get("empty_review") is not None:
        doc["empty_review"] = raw.get("empty_review")
    return doc


def plan_view(doc: dict, kind: str | None = None) -> dict:
    """Project a SOURCE_INDEX into the plan ledger shape in memory.

    This is a derived, read-only view. It exists so existing plan gates can
    verify the same bytes without a second on-disk index; it never writes.
    """
    source_kind = str(kind or doc.get("kind") or "PRD").upper()
    meta_key = "tech_design" if source_kind == "TECH_DESIGN" else "prd"
    index_kind = "TECH_DESIGN_INDEX" if source_kind == "TECH_DESIGN" else "PRD_INDEX"
    sections = []
    for row in doc.get("sections") or []:
        if not isinstance(row, dict):
            continue
        out = dict(row)
        out["sha256"] = str(row.get("sha256") or row.get("digest") or "")
        sections.append(out)
    blocks = []
    for row in doc.get("blocks") or []:
        if not isinstance(row, dict):
            continue
        out = dict(row)
        out["text_sha256"] = str(row.get("text_sha256") or row.get("digest") or "")
        blocks.append(out)
    statements = [dict(s) for s in doc.get("statements") or [] if isinstance(s, dict)]
    view = {
        "schema_version": str(doc.get("block_schema_version") or "1.2"),
        "kind": index_kind,
        "block_parser": str(doc.get("block_parser") or ""),
        meta_key: {
            "path": str(doc.get("source_path") or ""),
            "digest": str(doc.get("source_digest") or ""),
            "sha256": str(doc.get("source_digest") or ""),
            "lines": int(doc.get("source_lines") or 0),
        },
        "sections": sections,
        "statements": statements,
        "blocks": blocks,
        "processed_ranges": [dict(r) for r in doc.get("processed_ranges") or [] if isinstance(r, dict)],
        "coverage": dict(doc.get("coverage") or {}),
        "summary": dict(doc.get("coverage") or {}),
        "review": dict(doc.get("review") or {}),
    }
    if doc.get("empty_review") is not None:
        view["empty_review"] = doc.get("empty_review")
    return view


def build(root: Path, source_id: str, path: Path, *, kind: str = "PRD",
          review_ref: str, review: dict, assignments: Path | None = None,
          allow_outside: bool = False, write: bool = False) -> dict:
    root = root.resolve()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", source_id or ""):
        raise ValueError(f"SOURCE_ID_INVALID: {source_id!r}")
    if path.suffix.lower() in UNNORMALIZED_SUFFIXES:
        raise ValueError(
            f"SOURCE_CONVERSION_REQUIRED: {path}; normalize with source_conversion.py")
    raw = build_prd_index.build(
        root, path, assignments, allow_outside,
        kind="SOURCE_INDEX", meta_key=source_id, source_label=kind,
    )
    doc = from_ledger(raw, source_id, kind=kind, review_ref=review_ref, review=review)
    if write:
        path_safety.write_text(root, index_path(root, source_id),
                               json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
    return doc


def review_problems(doc: dict) -> list[str]:
    """The embedded source review must bind the reviewed index content."""
    if not isinstance(doc, dict):
        return ["SOURCE_REVIEW_INVALID"]
    review = doc.get("review") if isinstance(doc.get("review"), dict) else {}
    errors: list[str] = []
    if str(review.get("verdict") or "").upper() not in {"PASS", "PASS_WITH_LIMITATIONS"}:
        errors.append("SOURCE_REVIEW_PENDING")
    reviewer = str(review.get("reviewer") or "").strip()
    if not reviewer:
        errors.append("SOURCE_REVIEWER_MISSING")
    elif (reviewer.startswith("<") and reviewer.endswith(">")) or reviewer.lower() in {
            "independent reviewer", "reviewer", "todo", "tbd"}:
        errors.append("SOURCE_REVIEWER_PLACEHOLDER")
    declared = str(review.get("content_digest") or "")
    if declared != content_digest(doc):
        errors.append("SOURCE_REVIEW_DRIFT")
    return errors


def content_digest(doc: dict) -> str:
    """Digest the reviewed content, excluding the review receipt itself."""
    payload = {key: value for key, value in doc.items()
               if key not in {"review", "review_ref"}}
    return "sha256:" + hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True,
                   separators=(",", ":")).encode("utf-8")).hexdigest()


def check(root: Path, source_id: str, path: Path, assignments: Path | None = None,
          allow_outside: bool = False) -> list[str]:
    """M3A-1: compare a frozen SOURCE_INDEX with a fresh parse.

    The review receipt is retained, not regenerated. Only source content,
    statements, sections and digests decide staleness.
    """
    existing = resolve(root, source_id)
    review = existing.get("review") if isinstance(existing.get("review"), dict) else {}
    review_ref = str(existing.get("review_ref") or "")
    fresh = build(root, source_id, path, kind=str(existing.get("kind") or "PRD"),
                  review_ref=review_ref, review=review, assignments=assignments,
                  allow_outside=allow_outside, write=False)
    errors = []
    if str(existing.get("source_digest") or "") != str(fresh.get("source_digest") or ""):
        errors.append("SOURCE_INDEX_STALE: source digest changed")
    if content_digest(existing) != content_digest(fresh):
        errors.append("SOURCE_INDEX_STALE: reviewed content changed")
    return errors


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--source-id", required=True)
    ap.add_argument("--kind", default="PRD")
    ap.add_argument("--path", required=True)
    ap.add_argument("--review-ref")
    ap.add_argument("--review")
    ap.add_argument("--assignments")
    ap.add_argument("--allow-outside", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--print-digest", action="store_true",
                    help="Print the canonical reviewed-content digest and exit; no review file or write is needed.")
    ap.add_argument("--print-review-template", action="store_true",
                    help="Print the 4-field source review JSON for the current content and exit.")
    ap.add_argument("--print-assignments", action="store_true",
                    help="Print an assignments template for every statement and exit.")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    if args.check and args.write:
        print(json.dumps({"result": "FAIL", "error": "CHECK_WRITE_CONFLICT"},
                         ensure_ascii=False))
        return 1
    assignments = (root / args.assignments).resolve() if args.assignments else None
    if args.print_digest:
        probe = {
            "reviewer": "digest-probe", "review_mode": "INDEPENDENT_AGENT",
            "verdict": "PASS", "content_digest": "sha256:" + "0" * 64,
        }
        try:
            doc = build(root, args.source_id, (root / args.path).resolve(),
                        kind=args.kind, review_ref="EXECUTION/INTAKE_REVIEWS/print-digest",
                        review=probe, assignments=assignments,
                        allow_outside=args.allow_outside, write=False)
        except ValueError as exc:
            print(json.dumps({"result": "FAIL", "error": str(exc)}, ensure_ascii=False))
            return 1
        print(json.dumps({"result": "DIGEST", "source_id": args.source_id,
                          "content_digest": content_digest(doc)}, ensure_ascii=False))
        return 0
    if args.print_review_template or args.print_assignments:
        probe = {
            "reviewer": "template-probe", "review_mode": "INDEPENDENT_AGENT",
            "verdict": "PASS", "content_digest": "sha256:" + "0" * 64,
        }
        try:
            doc = build(root, args.source_id, (root / args.path).resolve(),
                        kind=args.kind, review_ref="EXECUTION/INTAKE_REVIEWS/template",
                        review=probe, assignments=assignments,
                        allow_outside=args.allow_outside, write=False)
        except ValueError as exc:
            print(json.dumps({"result": "FAIL", "error": str(exc)}, ensure_ascii=False))
            return 1
        if args.print_review_template:
            print(json.dumps({
                "reviewer": "<independent reviewer>",
                "review_mode": "INDEPENDENT_AGENT",
                "verdict": "PASS",
                "content_digest": content_digest(doc),
            }, ensure_ascii=False, indent=2))
            return 0
        statements = doc.get("statements") if isinstance(doc.get("statements"), list) else []
        template = {"statements": {
            str(row.get("statement_id")): {"class": str(row.get("class") or ""),
                                           "task_id": "", "case_ids": []}
            for row in statements if isinstance(row, dict)
        }}
        if not template["statements"]:
            template = {"empty_review": {"owner": "<independent reviewer>",
                                         "reason": "<why the source has no statements>"},
                        "statements": {}}
        print(json.dumps(template, ensure_ascii=False, indent=2))
        return 0
    if not args.review_ref or not args.review:
        print(json.dumps({"result": "FAIL", "error": "SOURCE_REVIEW_REQUIRED"},
                         ensure_ascii=False))
        return 1
    review_path = (root / args.review).resolve()
    try:
        review_path.relative_to(root)
    except ValueError:
        print(json.dumps({"result": "FAIL", "error": "SOURCE_REVIEW_OUTSIDE"}, ensure_ascii=False))
        return 1
    try:
        review = json.loads(review_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(json.dumps({"result": "FAIL", "error": "SOURCE_REVIEW_FILE_MISSING",
                          "review": args.review,
                          "fix": "Write the review JSON (use --print-review-template) or pass an existing --review path."},
                         ensure_ascii=False))
        return 1
    except (OSError, ValueError) as exc:
        print(json.dumps({"result": "FAIL", "error": "SOURCE_REVIEW_FILE_INVALID",
                          "review": args.review, "detail": str(exc)},
                         ensure_ascii=False))
        return 1
    if args.check:
        try:
            problems = check(root, args.source_id, (root / args.path).resolve(),
                             assignments=assignments, allow_outside=args.allow_outside)
        except ValueError as exc:
            print(json.dumps({"result": "FAIL", "error": str(exc)}, ensure_ascii=False))
            return 1
        print(json.dumps({"result": "ALIGNED" if not problems else "STALE",
                          "errors": problems}, ensure_ascii=False))
        return 0 if not problems else 1
    try:
        doc = build(
            root, args.source_id, (root / args.path).resolve(), kind=args.kind,
            review_ref=args.review_ref, review=review,
            assignments=assignments, allow_outside=args.allow_outside,
            write=False,
        )
        if args.write:
            problems = review_problems(doc)
            if problems:
                print(json.dumps({"result": "FAIL", "errors": problems,
                                  "fix": "Recompute the review content_digest after any "
                                         "assignment/parse change; a REJECT review cannot be frozen."},
                                 ensure_ascii=False))
                return 1
            target = index_path(root, args.source_id)
            path_safety.write_text(root, target,
                                   json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
    except ValueError as exc:
        print(json.dumps({"result": "FAIL", "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps({"result": "PASS", "source_id": doc["source_id"],
                      "statements": len(doc["statements"]),
                      "written": bool(args.write)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
