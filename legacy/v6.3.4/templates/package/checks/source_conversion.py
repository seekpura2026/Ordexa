#!/usr/bin/env python3
"""M1-3: normalize an external source and record a conversion receipt.

The canonical SOURCE_INDEX is Markdown-shaped. PDF/DOCX/HTML/XLSX are never
read directly: a host adapter converts them to a normalized text/Markdown file,
and this module records the original digest, output digest, converter identity
and locator map. A missing or stale receipt is a hard intake failure.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

SCHEMA_VERSION = "1.0"
RECEIPT_DIR = "EXECUTION/SOURCE_CONVERSIONS"
HEX = re.compile(r"^sha256:[0-9a-f]{64}$")
SOURCE_ID = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
NORMALIZED_SUFFIXES = {".md", ".markdown", ".txt"}
LOCATOR_KEYS = {"normalized_line", "original_page", "original_line", "heading"}


def receipt_path(root: Path, source_id: str) -> Path:
    return root / RECEIPT_DIR / f"{source_id}.json"


def _load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def _digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _inside(root: Path, path: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _locator_problems(locator_map) -> list[str]:
    problems = []
    if not isinstance(locator_map, list):
        return ["locator_map must be an array"]
    previous = 0
    for index, row in enumerate(locator_map):
        if not isinstance(row, dict) or set(row) != LOCATOR_KEYS:
            problems.append(f"locator[{index}] must contain {sorted(LOCATOR_KEYS)}")
            continue
        for key in ("normalized_line", "original_page", "original_line"):
            value = row.get(key)
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                problems.append(f"locator[{index}].{key} must be a positive integer")
        if not isinstance(row.get("heading"), str):
            problems.append(f"locator[{index}].heading must be a string")
        line = row.get("normalized_line")
        if isinstance(line, int) and not isinstance(line, bool):
            if line < previous:
                problems.append(f"locator[{index}].normalized_line is not monotonic")
            previous = max(previous, line)
    return problems


def build(root: Path, source_id: str, original_path: Path, output_path: Path, *,
          converter: str, converter_version: str, locator_map: list,
          warnings: list | None = None) -> dict:
    root = root.resolve()
    if not SOURCE_ID.fullmatch(source_id or ""):
        raise ValueError(f"SOURCE_ID_INVALID: {source_id!r}")
    if output_path.suffix.lower() not in NORMALIZED_SUFFIXES:
        raise ValueError(
            f"SOURCE_CONVERSION_FORMAT_UNSUPPORTED: {output_path.suffix or '<none>'}; "
            f"normalize to one of {sorted(NORMALIZED_SUFFIXES)}")
    if not _inside(root, output_path) or not output_path.is_file():
        raise ValueError(f"SOURCE_CONVERSION_OUTPUT_MISSING: {output_path}")
    if not str(converter or "").strip() or not str(converter_version or "").strip():
        raise ValueError("SOURCE_CONVERSION_CONVERTER_MISSING")
    problems = _locator_problems(locator_map)
    if problems:
        raise ValueError("; ".join(problems))
    original_abs = original_path if original_path.is_absolute() else root / original_path
    original_rel = (original_abs.resolve().relative_to(root).as_posix()
                    if _inside(root, original_abs) else str(original_abs.resolve()))
    warnings = [str(x) for x in (warnings or [])]
    if not locator_map:
        warnings.append("locator map is empty; original page/line provenance is unavailable")
    status = "WARN" if warnings else "PASS"
    doc = {
        "schema_version": SCHEMA_VERSION,
        "source_id": source_id,
        "original_path": original_rel,
        "original_digest": _digest(original_abs) if original_abs.is_file() else "",
        "output_path": output_path.resolve().relative_to(root).as_posix(),
        "output_digest": _digest(output_path),
        "converter": converter,
        "converter_version": converter_version,
        "locator_map": locator_map,
        "warnings": warnings,
        "status": status,
    }
    if not HEX.fullmatch(doc["original_digest"]):
        raise ValueError(f"SOURCE_CONVERSION_ORIGINAL_MISSING: {original_path}")
    return doc


def write(root: Path, doc: dict) -> Path:
    target = receipt_path(root, str(doc.get("source_id") or ""))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def validate(root: Path, doc: dict) -> list[str]:
    root = root.resolve()
    errors: list[str] = []
    if not isinstance(doc, dict):
        return ["SOURCE_CONVERSION_INVALID"]
    if str(doc.get("schema_version")) != SCHEMA_VERSION:
        errors.append(f"SOURCE_CONVERSION_VERSION: {doc.get('schema_version')!r}")
    source_id = str(doc.get("source_id") or "")
    if not SOURCE_ID.fullmatch(source_id):
        errors.append(f"SOURCE_CONVERSION_SOURCE_ID: {source_id!r}")
    for key in ("original_path", "original_digest", "output_path", "output_digest",
                "converter", "converter_version", "status"):
        if not str(doc.get(key) or "").strip():
            errors.append(f"SOURCE_CONVERSION_FIELD_MISSING: {key}")
    for key in ("original_digest", "output_digest"):
        if str(doc.get(key) or "") and not HEX.fullmatch(str(doc.get(key))):
            errors.append(f"SOURCE_CONVERSION_DIGEST_INVALID: {key}")
    if not str(doc.get("original_path") or "").strip():
        errors.append("SOURCE_CONVERSION_ORIGINAL_MISSING")
    else:
        original = Path(str(doc.get("original_path")))
        original_abs = original if original.is_absolute() else root / original
        if original_abs.is_file() and _inside(root, original_abs):
            if _digest(original_abs) != str(doc.get("original_digest")):
                errors.append("SOURCE_CONVERSION_ORIGINAL_DRIFT")
    output = Path(str(doc.get("output_path") or ""))
    output_abs = output if output.is_absolute() else root / output
    if not _inside(root, output_abs) or not output_abs.is_file():
        errors.append("SOURCE_CONVERSION_OUTPUT_MISSING")
    else:
        if output_abs.suffix.lower() not in NORMALIZED_SUFFIXES:
            errors.append("SOURCE_CONVERSION_FORMAT_UNSUPPORTED")
        if _digest(output_abs) != str(doc.get("output_digest")):
            errors.append("SOURCE_CONVERSION_OUTPUT_DRIFT")
    warnings = doc.get("warnings")
    if not isinstance(warnings, list) or any(not isinstance(x, str) for x in warnings):
        errors.append("SOURCE_CONVERSION_WARNINGS_INVALID")
    errors.extend(_locator_problems(doc.get("locator_map")))
    status = str(doc.get("status") or "").upper()
    if status not in {"PASS", "WARN", "FAIL"}:
        errors.append(f"SOURCE_CONVERSION_STATUS_INVALID: {status!r}")
    if status == "FAIL":
        errors.append("SOURCE_CONVERSION_FAILED")
    if status == "WARN" and not (warnings or []):
        errors.append("SOURCE_CONVERSION_WARN_WITHOUT_WARNING")
    if status == "PASS" and warnings:
        errors.append("SOURCE_CONVERSION_PASS_WITH_WARNINGS")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--source-id", required=True)
    ap.add_argument("--original", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--converter", required=True)
    ap.add_argument("--converter-version", required=True)
    ap.add_argument("--locator-map", required=True,
                    help="JSON file or inline JSON array")
    ap.add_argument("--warnings", default="[]")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    original = Path(args.original)
    output = Path(args.output)
    locator_arg = Path(args.locator_map)
    try:
        locator_map = json.loads(
            locator_arg.read_text(encoding="utf-8") if locator_arg.is_file()
            else args.locator_map)
        warnings = json.loads(args.warnings)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"result": "FAIL", "error": f"JSON_INVALID: {exc}"},
                         ensure_ascii=False))
        return 1
    try:
        doc = build(root, args.source_id, original,
                    output if output.is_absolute() else root / output,
                    converter=args.converter, converter_version=args.converter_version,
                    locator_map=locator_map, warnings=warnings)
    except ValueError as exc:
        print(json.dumps({"result": "FAIL", "error": str(exc)}, ensure_ascii=False))
        return 1
    errors = validate(root, doc)
    if errors:
        print(json.dumps({"result": "FAIL", "errors": errors}, ensure_ascii=False))
        return 1
    if args.write:
        target = write(root, doc)
        print(json.dumps({"result": "WRITTEN", "path": target.relative_to(root).as_posix()},
                         ensure_ascii=False))
    else:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
