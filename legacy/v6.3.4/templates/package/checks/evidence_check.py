#!/usr/bin/env python3
"""Validate native evidence records at execution time.

This is NOT the package gate. It is the optional execution/evidence check for
07.1/07.3: run IDs, source tree, command/exit, assertions, artifacts and
business Oracle readback. A package may have zero records (NOT_RUN); it must
not claim PASS from empty/forged evidence.

The same validator is imported by onepack.py so `run task-done` and
`run close` consume one evidence implementation instead of a second copy.

Usage:
  python3 -I checks/evidence_check.py verify --root .
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import artifact_check  # noqa: E402


def load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def load_records(root: Path) -> tuple[list[dict], list[str]]:
    """Load evidence records plus file-level errors (malformed index)."""
    path = Path(root) / "EXECUTION/EVIDENCE_INDEX.json"
    errors: list[str] = []
    if not path.is_file():
        return [], errors
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return [], ["EXECUTION/EVIDENCE_INDEX.json is not valid JSON"]
    if not isinstance(doc, dict):
        return [], ["EXECUTION/EVIDENCE_INDEX.json is not an object"]
    raw = doc.get("records")
    if raw is None:
        return [], errors
    if not isinstance(raw, list):
        return [], errors + ["EXECUTION/EVIDENCE_INDEX.json: records is not a list"]
    rows = [r for r in raw if isinstance(r, dict)]
    if len(rows) != len(raw):
        errors.append("EXECUTION/EVIDENCE_INDEX.json: records contains non-object entries")
    return rows, errors


def _path_like(value: str) -> bool:
    return "/" in value or re.search(r"\.[A-Za-z0-9]{1,8}$", value) is not None


def acceptance_commands(root: Path) -> dict[str, str]:
    path = root / "EXECUTION/ACCEPTANCE.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(doc, dict):
        return {}
    out = {}
    for gate in doc.get("gates") or doc.get("acceptance") or []:
        if not isinstance(gate, dict):
            continue
        gid = str(gate.get("gate_id") or gate.get("acceptance_id") or "")
        command = str(gate.get("command") or "").strip()
        if gid and command:
            out[gid] = command
    return out


def validate_records(records: list[dict], root: Path | None = None,
                     strict: bool = False,
                     expected_commands: dict[str, str] | None = None) -> list[str]:
    """Return record-consistency errors; an empty list means the records are coherent.

    ``strict`` is the non-legacy policy: a PASS record must come from the host
    adapter (real invocation, real output/artifact hashes) and match the
    acceptance command. A hand-written declaration can never become PASS there.
    """
    errors: list[str] = []
    expected = expected_commands or (acceptance_commands(root) if root is not None else {})
    plan_digest = ""
    spec_digest = ""
    if root is not None:
        try:
            plan_digest = str((json.loads((root / "construction/effective-plan.json").read_text(
                encoding="utf-8-sig")) or {}).get("plan_digest") or "")
        except Exception:
            plan_digest = ""
        try:
            spec_digest = str((json.loads((root / "EXECUTION/GATES/SPEC.json").read_text(
                encoding="utf-8-sig")) or {}).get("spec_digest") or "")
        except Exception:
            spec_digest = ""
    for r in records:
        origin = str(r.get("evidence_origin") or "")
        if origin and origin not in {"PRODUCT", "FIXTURE", "SPEC_CHECK", "REFERENCE"}:
            errors.append(f"{r.get('evidence_id') or '<record>'}: EVIDENCE_ORIGIN_INVALID {origin!r}")
        declared_plan = str(r.get("plan_digest") or "")
        if declared_plan and plan_digest and declared_plan != plan_digest:
            errors.append(f"{r.get('evidence_id') or '<record>'}: EVIDENCE_STALE plan_digest")
        declared_spec = str(r.get("spec_digest") or "")
        if declared_spec and spec_digest and declared_spec != spec_digest:
            errors.append(f"{r.get('evidence_id') or '<record>'}: EVIDENCE_STALE spec_digest")

        rid = r.get("evidence_id") or "<record>"
        is_tdd = (str(r.get("kind") or "").upper() == "TDD"
                  or bool(r.get("red")) or bool(r.get("green")))
        for key in ["evidence_id", "task_id", "case_id", "result", "source_tree", "run_id",
                    "command", "expected", "observed", "artifacts"]:
            if key not in r:
                errors.append(f"{rid}: missing {key}")
        result = str(r.get("result") or "").upper()
        if result == "PASS":
            if strict:
                if str(r.get("evidence_level") or "").upper() != "HOST_VERIFIED":
                    errors.append(f"{rid}: PASS is not HOST_VERIFIED")
                for key in ("invocation_id", "command_sha256", "stdout_sha256",
                            "stderr_sha256", "started_at", "finished_at", "cwd",
                            "candidate_tree"):
                    if not r.get(key):
                        errors.append(f"{rid}: HOST_VERIFIED missing {key}")
                case = str(r.get("case_id") or r.get("gate_id") or "")
                if case in expected and str(r.get("command") or "").strip() != expected[case]:
                    errors.append(f"{rid}: command does not match acceptance {case}")
            if not r.get("run_id") and r.get("evidence_level") != "HOST_VERIFIED":
                errors.append(f"{rid}: PASS without run_id")
            if not r.get("source_tree") and not r.get("candidate_tree"):
                errors.append(f"{rid}: PASS without source_tree")
            if not r.get("command"):
                errors.append(f"{rid}: PASS without command")
            if r.get("exit_code") not in {0, "0"}:
                errors.append(f"{rid}: PASS with exit_code={r.get('exit_code')!r}")
            if not r.get("artifacts"):
                errors.append(f"{rid}: PASS without artifacts")
            elif strict and not (isinstance(r.get("artifacts"), list)
                                 and any(isinstance(x, dict) for x in r.get("artifacts"))):
                errors.append(f"{rid}: strict PASS artifacts are names, not host path rows")
            elif root is not None:
                artifacts = r.get("artifacts")
                if isinstance(artifacts, list) and any(isinstance(x, dict) for x in artifacts):
                    for row in artifacts:
                        if not isinstance(row, dict):
                            errors.append(f"{rid}: artifact entry is not an object")
                            continue
                        artifact = str(row.get("path") or "")
                        path = (Path(root) / artifact).resolve()
                        try:
                            path.relative_to(Path(root).resolve())
                        except ValueError:
                            errors.append(f"{rid}: artifact path escapes the package: {artifact}")
                            continue
                        if not path.is_file():
                            errors.append(f"{rid}: artifact file is missing: {artifact}")
                            continue
                        digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
                        declared = str(row.get("sha256") or "")
                        if strict and not declared:
                            errors.append(f"{rid}: artifact row has no sha256: {artifact}")
                        elif declared and declared != digest:
                            errors.append(f"{rid}: artifact hash mismatch: {artifact}")
                        if strict:
                            if row.get("exists") is not True:
                                errors.append(f"{rid}: artifact row is not marked exists=true: {artifact}")
                            try:
                                declared_bytes = int(row.get("bytes"))
                            except (TypeError, ValueError):
                                declared_bytes = None
                            if declared_bytes is None:
                                errors.append(f"{rid}: artifact row has no byte size: {artifact}")
                            elif declared_bytes != path.stat().st_size:
                                errors.append(f"{rid}: artifact size mismatch: {artifact}")
                            errors.extend(f"{rid}: {problem}" for problem in
                                          artifact_check.validate_artifact(root, artifact, str(r.get("command") or "")))
                else:
                    names = artifacts if isinstance(artifacts, list) else list(artifacts.keys()) if isinstance(artifacts, dict) else []
                    for artifact in names:
                        if not isinstance(artifact, str) or not _path_like(artifact):
                            continue
                        path = (Path(root) / artifact).resolve()
                        try:
                            path.relative_to(Path(root).resolve())
                        except ValueError:
                            errors.append(f"{rid}: artifact path escapes the package: {artifact}")
                            continue
                        if not path.is_file():
                            errors.append(f"{rid}: artifact file is missing: {artifact}")
            if r.get("evidence_level") == "LIVE" and not r.get("provider_live"):
                errors.append(f"{rid}: LIVE without provider_live proof")
        elif result in {"", "NOT_RUN"}:
            # Valid package-stage state; not a PASS.
            pass
        else:
            # FAIL/BLOCKED/etc. are honest but do not close a gate.
            pass
        if str(r.get("oracle_type") or "").upper() == "BUSINESS_ORACLE":
            if not r.get("object_id") or not r.get("postcondition") or not r.get("readback"):
                errors.append(f"{rid}: business oracle without object_id/postcondition/readback")
        if (str(r.get("kind") or "").upper() == "TDD" or r.get("red")
                or r.get("green") or r.get("refactor") or r.get("baseline")):
            red = r.get("red") if isinstance(r.get("red"), dict) else {}
            green = r.get("green") if isinstance(r.get("green"), dict) else {}
            refactor = r.get("refactor") if isinstance(r.get("refactor"), dict) else {}
            baseline = r.get("baseline") if isinstance(r.get("baseline"), dict) else {}
            if baseline and not red:
                candidate = str(r.get("candidate_tree") or "")
                for key in ("run_id", "command", "candidate_tree", "test_code_sha256",
                            "baseline_reason"):
                    if not baseline.get(key):
                        errors.append(f"{rid}: BASELINE without {key}")
                if strict:
                    for key in ("invocation_id", "command_sha256", "stdout_sha256",
                                "stderr_sha256", "started_at", "finished_at", "cwd",
                                "evidence_id"):
                        if not baseline.get(key):
                            errors.append(f"{rid}: BASELINE missing host field {key}")
                    if str(baseline.get("evidence_level") or "").upper() != "HOST_VERIFIED":
                        errors.append(f"{rid}: BASELINE is not HOST_VERIFIED")
                if str(baseline.get("exit_code")) != "0":
                    errors.append(f"{rid}: BASELINE did not pass")
                if candidate and str(baseline.get("candidate_tree") or "") != candidate:
                    errors.append(f"{rid}: BASELINE candidate differs from record")
                continue
            if r.get("equivalent_check"):
                if not r.get("equivalent_reason"):
                    errors.append(f"{rid}: equivalent_check without reason")
                review = r.get("equivalent_review") if isinstance(r.get("equivalent_review"), dict) else {}
                if not str(review.get("reviewer") or "").strip():
                    errors.append(f"{rid}: equivalent_check without an independent reviewer")
                if not str(review.get("host_call_ref") or "").strip() and not str(review.get("context_id") or "").strip():
                    errors.append(f"{rid}: equivalent review has no host/context binding")
                if not review.get("candidate_digest"):
                    errors.append(f"{rid}: equivalent_check without candidate binding")
            else:
                candidate = r.get("candidate_tree")
                if not candidate:
                    errors.append(f"{rid}: TDD without candidate_tree")
                for label, run in (("red", red), ("green", green)):
                    for key in ("run_id", "command", "assertion", "candidate_tree", "test_data"):
                        if not run.get(key):
                            errors.append(f"{rid}: TDD {label} without {key}")
                    if strict:
                        if str(run.get("evidence_level") or "").upper() != "HOST_VERIFIED":
                            errors.append(f"{rid}: TDD {label} is not HOST_VERIFIED")
                        for key in ("invocation_id", "command_sha256", "stdout_sha256",
                                    "stderr_sha256", "started_at", "finished_at", "cwd",
                                    "test_code_sha256", "evidence_id"):
                            if not run.get(key):
                                errors.append(f"{rid}: TDD {label} missing host field {key}")
                if not red.get("failure_type") or not red.get("failure_message"):
                    errors.append(f"{rid}: TDD red without failure_type/failure_message")
                elif str(red.get("failure_type")).upper() not in {"ASSERTION", "EXPECTED_FAILURE", "NOT_IMPLEMENTED"}:
                    errors.append(f"{rid}: TDD red failure_type={red.get('failure_type')!r} is not a behavior failure")
                if str(red.get("exit_code")) in {"0", "None"}:
                    errors.append(f"{rid}: TDD red did not fail")
                if str(green.get("exit_code")) not in {"0"}:
                    errors.append(f"{rid}: TDD green did not pass")
                if red.get("run_id") and red.get("run_id") == green.get("run_id"):
                    errors.append(f"{rid}: TDD red/green share run_id")
                if refactor:
                    for key in ("run_id", "command", "assertion", "candidate_tree", "test_data"):
                        if not refactor.get(key):
                            errors.append(f"{rid}: TDD refactor without {key}")
                    if str(refactor.get("exit_code")) not in {"0"}:
                        errors.append(f"{rid}: TDD refactor did not keep tests green")
                    if refactor.get("run_id") in {red.get("run_id"), green.get("run_id")}:
                        errors.append(f"{rid}: TDD refactor shares a red/green run_id")
                    if candidate and refactor.get("candidate_tree") and refactor.get("candidate_tree") != candidate:
                        errors.append(f"{rid}: TDD refactor candidate != record candidate")
                else:
                    if not r.get("refactor_reason"):
                        errors.append(f"{rid}: TDD without refactor or refactor_reason")
                    elif candidate and green.get("candidate_tree") and candidate != green.get("candidate_tree"):
                        errors.append(f"{rid}: TDD no-refactor candidate != green candidate")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["verify"])
    ap.add_argument("--root", default=".")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    records, errors = load_records(root)
    errors.extend(validate_records(records, root, strict=args.strict))
    print(json.dumps({
        "schema_version": "1.0", "kind": "EVIDENCE_CHECK",
        "evidence_level": "STATIC", "audit_class": "LINT_ONLY",
        "gate_eligible": False, "can_close_task": False, "can_close_start": False, "can_close_release": False,
        "records": len(records), "result": "FAIL" if errors else ("PASS" if records else "NOT_RUN"),
        "errors": errors,
        "limitations": ["Does not run tests or verify that a run_id belongs to a real process; use a trusted Runner/Git/Provider for that."],
    }, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
