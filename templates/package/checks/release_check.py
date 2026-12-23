#!/usr/bin/env python3
"""Positive Release-record check for the execution layer.

It verifies the recorded GO/NO-GO identity, not that production actually ran.
A package-stage package has no release record and reports NOT_RUN.

Usage:
  python3 -I checks/release_check.py verify --root .
  python3 -I checks/release_check.py verify --root . --release evidence/RELEASE.json
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

PLACEHOLDERS = {
    "absent", "not-a-hash", "not a hash", "not executed", "not run", "todo",
    "tbd", "placeholder", "none", "n/a", "na", "fake", "missing",
}


def load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def placeholder(value) -> bool:
    if isinstance(value, (dict, list)):
        return False
    low = str(value or "").strip().lower()
    return low in PLACEHOLDERS or "not executed" in low or "not-a-hash" in low


def digest_shape(value) -> bool:
    text = str(value or "").strip()
    if not text or placeholder(text) or re.search(r"\s", text):
        return False
    if text.startswith("sha256:"):
        return bool(re.fullmatch(r"sha256:[0-9a-fA-F]{64}", text))
    return bool(re.fullmatch(r"[0-9a-fA-F]{40,64}", text))


def canonical_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def resolve_receipt(root: Path, ref):
    """Resolve a release/RC receipt to a package file or evidence-index record.

    An inline object is a self-declared receipt: it has no frozen bytes, no
    file hash and no evidence identity, so it cannot support a GO record.
    """
    if isinstance(ref, dict):
        return None, "rc_receipt must resolve to a package file or evidence record, not an inline object"
    text = str(ref or "").strip()
    if not text:
        return None, ""
    path = (root / text).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        return None, f"rc_receipt {text!r} escapes the package root"
    if path.is_file():
        doc = load(path, None)
        if not isinstance(doc, dict):
            return None, f"rc_receipt {text!r} is not a JSON object"
        return doc, ""
    index = load(root / "EXECUTION/EVIDENCE_INDEX.json", {}) or {}
    for record in index.get("records") or []:
        if not isinstance(record, dict):
            continue
        if str(record.get("evidence_id") or record.get("id") or "") != text:
            continue
        rel = str(record.get("path") or record.get("record_path") or "")
        if not rel:
            continue
        rec_path = (root / rel).resolve()
        try:
            rec_path.relative_to(root.resolve())
        except ValueError:
            return None, f"rc_receipt evidence {text!r} path escapes the package root"
        doc = load(rec_path, None) if rec_path.is_file() else None
        if isinstance(doc, dict):
            return doc, ""
        return None, f"rc_receipt evidence {text!r} has no readable record"
    return None, f"rc_receipt {text!r} does not resolve to a package file or evidence record"


def _playwright_rows(doc: dict) -> list[dict]:
    """Read the Playwright JSON reporter's nested suites/specs/tests/results.

    One matrix case may run several times (retries); the native rows are the
    runner's own attempts, so retries are ``len(results)-1``, a skipped final
    attempt is counted, and first-run facts come from the first result. A
    journey id and a negative-assertion marker may be carried as annotations.
    """
    def annotations(values) -> dict:
        found = {}
        for item in values or []:
            if isinstance(item, dict) and item.get("type"):
                found[str(item["type"])] = item.get("description")
        return found

    rows: list[dict] = []

    def walk(suite: dict) -> None:
        for spec in suite.get("specs") or []:
            if not isinstance(spec, dict):
                continue
            title = str(spec.get("title") or "")
            for test in spec.get("tests") or []:
                if not isinstance(test, dict):
                    continue
                props = annotations(test.get("annotations"))
                results = [row for row in (test.get("results") or []) if isinstance(row, dict)]
                for result in results:
                    props.update(annotations(result.get("annotations")))
                statuses = [str(row.get("status") or "").lower() for row in results]
                final = statuses[-1] if statuses else str(test.get("status") or "").lower()
                skipped = final == "skipped"
                passed = final in {"passed", "expected"} and str(test.get("status") or "expected") in {
                    "expected", "flaky"}
                rows.append({
                    "journey_id": props.get("journey_id") or title,
                    "test_name": title,
                    "browser": str(test.get("projectName") or ""),
                    "result": "SKIPPED" if skipped else ("PASS" if passed else "FAIL"),
                    "first_run_status": ("PASS" if statuses and statuses[0] == "passed"
                                         else "FAIL"),
                    "retries": max(0, len(results) - 1),
                    "attempts": len(results),
                    "flaky": "true" if len(results) > 1 and "passed" in statuses[:-1] else "false",
                    "skipped": 1 if skipped else 0,
                    "negative_assertions": True if "negative_assertions" in props else None,
                    "negative_cases": props.get("negative_cases"),
                })
        for child in suite.get("suites") or []:
            if isinstance(child, dict):
                walk(child)

    for suite in doc.get("suites") or []:
        if isinstance(suite, dict):
            walk(suite)
    return rows


def _native_rc_rows(path: Path) -> list[dict]:
    """Read first-run facts from the native RC report itself.

    JUnit XML and JSON are accepted. A matrix row may repeat what the runner
    said, but the facts must exist in the runner's own output; the release gate
    must not accept retry/skip/negative-assertion counts supplied only by the
    outer matrix.
    """
    if path.suffix.lower() == ".xml":
        try:
            tree = ET.parse(path)
        except Exception:
            return []
        rows: list[dict] = []

        def properties(node) -> dict:
            return {p.get("name"): p.get("value")
                    for p in node.findall("./properties/property")}

        def walk(node, inherited: dict) -> None:
            # Suite properties apply only to that suite's testcases. A sibling
            # suite (or another testcase's properties) must not leak in.
            props = dict(inherited)
            props.update(properties(node))
            if node.tag == "testcase":
                failure = node.find("failure") is not None or node.find("error") is not None
                skipped = (node.find("skipped") is not None
                           or str(node.get("skipped") or "").lower() == "true")
                rows.append({
                    "journey_id": props.get("journey_id") or node.get("classname") or node.get("name") or "",
                    "test_name": node.get("name") or node.get("classname") or "",
                    "browser": props.get("browser") or "",
                    "result": "SKIPPED" if skipped else ("FAIL" if failure else "PASS"),
                    "first_run_status": props.get("first_run_status") or ("PASS" if not failure and not skipped else "FAIL"),
                    "retries": props.get("retries"),
                    "attempts": props.get("attempts"),
                    "flaky": props.get("flaky"),
                    "skipped": 1 if skipped else 0,
                    "negative_assertions": props.get("negative_assertions"),
                    "negative_cases": props.get("negative_cases"),
                })
                return
            for child in node:
                if child.tag in {"testsuite", "testsuites", "testcase"}:
                    walk(child, props)

        walk(tree.getroot(), {})
        return rows
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if isinstance(doc, list):
        return [row for row in doc if isinstance(row, dict)]
    if not isinstance(doc, dict):
        return []
    if isinstance(doc.get("suites"), list):
        return _playwright_rows(doc)
    if any(key in doc for key in ("cases", "tests", "journey_cases")):
        rows = doc.get("cases") if "cases" in doc else doc.get("tests") if "tests" in doc \
            else doc.get("journey_cases")
        if isinstance(rows, dict):
            keyed = []
            for key, row in rows.items():
                if not isinstance(row, dict):
                    continue
                item = dict(row)
                item.setdefault("journey_id", str(key))
                keyed.append(item)
            return keyed
        if isinstance(rows, list):
            return [row for row in rows if isinstance(row, dict)]
        return []
    if any(key in doc for key in ("journey_id", "case_id", "name")) \
            and any(key in doc for key in ("result", "status")):
        return [doc]
    return []


def _int_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _native_rc_errors(case: dict, key: tuple[str, str], rows: list[dict]) -> list[str]:
    """Reconcile one matrix row with every matching native report row."""
    journey, browser = key
    label = f"{journey}/{browser or '*'}"
    if not rows:
        return [f"RC_NATIVE_REPORT_INCOMPLETE: {label} native report has no readable case rows"]
    matches = []
    for row in rows:
        row_journey = str(row.get("journey_id") or row.get("case_id") or row.get("name") or "")
        row_browser = str(row.get("browser") or "")
        if row_journey == journey and (not browser or not row_browser or row_browser == browser):
            matches.append(row)
    if not matches:
        return [f"RC_NATIVE_CASE_MISMATCH: {label} native report does not contain this journey/browser"]
    errors: list[str] = []
    first_runs = [row for row in matches
                  if _int_or_none(row.get("attempts")) in (None, 1)]
    if len(first_runs) > 1:
        identities = [str(row.get("test_name") or row.get("name")
                          or row.get("node") or row.get("file") or "").strip()
                      for row in first_runs]
        distinct = all(identities) and len(set(identities)) == len(identities)
        if not distinct:
            errors.append(
                f"RC_NATIVE_MULTIPLE_FIRST_RUNS: {label} has {len(first_runs)} first-run rows "
                "without distinct subtest names")
    for match in matches:
        native_browser = str(match.get("browser") or "")
        if browser and not native_browser:
            errors.append(f"RC_NATIVE_REPORT_INCOMPLETE: {label} native report has no browser")
        elif browser and native_browser != browser:
            errors.append(f"RC_NATIVE_CASE_MISMATCH: {label} native browser={native_browser!r}")
        result = str(match.get("result") or match.get("status") or "").upper()
        if result != "PASS":
            errors.append(f"RC_NATIVE_RESULT_MISMATCH: {label} native result={result or 'MISSING'}")
        first = str(match.get("first_run_status") or "").upper()
        if first and first != "PASS":
            errors.append(f"RC_NATIVE_FIRST_RUN_MISMATCH: {label} native first_run={first}")
        if str(match.get("flaky") or "").lower() == "true":
            errors.append(f"RC_NATIVE_FLAKY_MISMATCH: {label} native report marks the case flaky")
    attempts_values = [_int_or_none(row.get("attempts")) for row in matches]
    retries_values = [_int_or_none(row.get("retries")) for row in matches]
    attempts = max([x for x in attempts_values if x is not None], default=None)
    retries = max([x for x in retries_values if x is not None], default=None)
    if retries is None and attempts is not None:
        retries = max(0, attempts - 1)
    if attempts is None and retries is not None:
        attempts = retries + 1
    native_skipped_values = [_int_or_none(row.get("skipped")) for row in matches]
    native_skipped = None if any(x is None for x in native_skipped_values) \
        else sum(native_skipped_values)
    if retries is None:
        errors.append(f"RC_NATIVE_REPORT_INCOMPLETE: {label} native report has no attempts/retries")
    elif attempts is None or attempts < 1:
        errors.append(f"RC_NATIVE_REPORT_INCOMPLETE: {label} native attempts={attempts!r}")
    elif retries != _int_or_none(case.get("retries")):
        errors.append(f"RC_NATIVE_RETRY_MISMATCH: {label} native retries={retries} matrix={case.get('retries')!r}")
    elif _int_or_none(case.get("retries")) == 0 and attempts != 1:
        errors.append(f"RC_NATIVE_RETRY_MISMATCH: {label} native attempts={attempts} with matrix retries=0")
    if native_skipped is None:
        errors.append(f"RC_NATIVE_REPORT_INCOMPLETE: {label} native report has no skipped count")
    elif native_skipped != _int_or_none(case.get("skipped")):
        errors.append(f"RC_NATIVE_SKIP_MISMATCH: {label} native skipped={native_skipped} matrix={case.get('skipped')!r}")
    observed_negative = all(
        row.get("negative_assertions") is True
        or str(row.get("negative_assertions")).lower() == "true"
        or (isinstance(row.get("negative_cases"), (list, int)) and row.get("negative_cases"))
        for row in matches)
    if not observed_negative:
        errors.append(f"RC_NATIVE_REPORT_INCOMPLETE: {label} every matched row needs a negative assertion")
    return errors


def rc_journey_matrix_errors(root: Path, plan: dict, receipt: dict) -> list[str]:
    """RC must replay every P0 journey/browser as a native first-run PASS."""
    journeys = [j for j in (plan.get("journey_registry") or []) if isinstance(j, dict)
                and str(j.get("priority") or "").upper() == "P0"]
    if not journeys:
        return []
    cases = receipt.get("journey_cases")
    if not isinstance(cases, list) or not cases:
        return ["rc_receipt has no journey_cases for the P0 journeys"]
    expected = set()
    for journey in journeys:
        jid = str(journey.get("journey_id") or "")
        browsers = [str(b) for b in (journey.get("browsers") or []) if str(b)]
        if not browsers:
            browsers = [""]
        for browser in browsers:
            expected.add((jid, browser))
    errors: list[str] = []
    actual = set()
    for case in cases:
        if not isinstance(case, dict):
            errors.append("RC_CASE_NOT_NATIVE_FIRST_RUN_PASS: case is not an object")
            continue
        key = (str(case.get("journey_id") or ""), str(case.get("browser") or ""))
        actual.add(key)
        if key not in expected:
            errors.append(f"RC_CASE_UNKNOWN_JOURNEY_BROWSER: {key}")
            continue
        if (str(case.get("status") or "").upper() != "PASS"
                or str(case.get("first_run_status") or "").upper() != "PASS"):
            errors.append(f"RC_CASE_NOT_NATIVE_FIRST_RUN_PASS: {key}")
        for field in ("retries", "skipped", "flaky"):
            if case.get(field) != 0:
                errors.append(f"RC_CASE_NOT_NATIVE_FIRST_RUN_PASS: {key} {field}={case.get(field)!r}")
        if case.get("negative_assertions") is not True:
            errors.append(f"RC_CASE_NOT_NATIVE_FIRST_RUN_PASS: {key} lacks negative_assertions")
        digest = str(case.get("native_report_sha256") or "")
        if not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
            errors.append(f"RC_CASE_NOT_NATIVE_FIRST_RUN_PASS: {key} lacks native_report_sha256")
        else:
            rel = str(case.get("native_report_path") or "").strip()
            if not rel:
                errors.append(f"RC_CASE_NOT_NATIVE_FIRST_RUN_PASS: {key} lacks native_report_path")
            else:
                path = (root / rel).resolve()
                try:
                    path.relative_to(root.resolve())
                except ValueError:
                    errors.append(f"RC_CASE_NOT_NATIVE_FIRST_RUN_PASS: {key} native report escapes the package")
                else:
                    if not path.is_file():
                        errors.append(f"RC_CASE_NOT_NATIVE_FIRST_RUN_PASS: {key} native report missing")
                    elif hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                        errors.append(f"RC_CASE_NOT_NATIVE_FIRST_RUN_PASS: {key} native report sha256 mismatch")
                    else:
                        errors.extend(_native_rc_errors(case, key, _native_rc_rows(path)))
    missing = sorted(expected - actual)
    if missing:
        errors.append(f"RC_JOURNEY_MATRIX_INCOMPLETE: {missing[:6]}")
    return errors


def _canonical_digest(value) -> str:
    return "sha256:" + hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True,
                   separators=(",", ":")).encode("utf-8")).hexdigest()


def start_close_receipt_errors(root: Path, start: dict) -> list[str]:
    sid = str(start.get("start_id") or "?")
    gate = start.get("close_gate")
    if not isinstance(gate, dict) or not (gate.get("path") and gate.get("digest")
                                          and gate.get("file_sha256")):
        return [f"START_CLOSE_RECEIPT_MISSING: {sid}"]
    path = (root / str(gate.get("path"))).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        return [f"START_CLOSE_RECEIPT_TAMPERED: {sid} path escapes"]
    if not path.is_file():
        return [f"START_CLOSE_RECEIPT_MISSING: {sid} file"]
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    declared = str(gate.get("file_sha256") or "").strip()
    if declared.startswith("sha256:"):
        declared = declared[len("sha256:"):]
    if actual != declared:
        return [f"START_CLOSE_RECEIPT_TAMPERED: {sid} file_sha256"]
    receipt = load(path, None)
    if not isinstance(receipt, dict):
        return [f"START_CLOSE_RECEIPT_TAMPERED: {sid} unreadable"]
    if str(receipt.get("receipt_digest") or "") != str(gate.get("digest")):
        return [f"START_CLOSE_RECEIPT_TAMPERED: {sid} digest"]
    body = {key: value for key, value in receipt.items() if key != "receipt_digest"}
    if str(receipt.get("receipt_digest") or "") != _canonical_digest(body):
        return [f"START_CLOSE_RECEIPT_TAMPERED: {sid} content digest"]
    if str(receipt.get("start_id") or "") != sid:
        return [f"START_CLOSE_RECEIPT_TAMPERED: {sid} start_id"]
    version = str(receipt.get("schema_version") or "")
    if version.startswith("1"):
        status = str(receipt.get("status") or "").upper()
        if status != "CLOSED_DONE":
            return [f"START_CLOSE_RECEIPT_TAMPERED: {sid} status={status or 'MISSING'}"]
        gate_result = receipt.get("gate_result") if isinstance(receipt.get("gate_result"), dict) else {}
        verdict = str(gate_result.get("result") or "").upper()
        if verdict not in {"PASS", "READY_TO_CLOSE"}:
            return [f"START_CLOSE_RECEIPT_TAMPERED: {sid} gate_result={verdict or 'MISSING'}"]
    return []


def certification_errors(plan: dict, dep: dict, doc: dict) -> list[str]:
    """Validate required provider/environment/config/API/expiry/commit certifications."""
    release_cfg = dep.get("release") if isinstance(dep.get("release"), dict) else {}
    required = (release_cfg.get("certifications_required") is True
                or doc.get("certifications_required") is True)
    if not required:
        return []
    raw = doc.get("certifications")
    rows = []
    if isinstance(raw, list):
        rows = [row for row in raw if isinstance(row, dict)]
    elif isinstance(raw, dict):
        rows = [dict(value, certification_id=str(key)) for key, value in raw.items()
                if isinstance(value, dict)]
    if not rows:
        return ["RELEASE_CERTIFICATION_MISSING"]
    errors = []
    seen = set()
    released = str(doc.get("released_at") or "")
    for index, row in enumerate(rows):
        cid = str(row.get("certification_id") or row.get("id") or f"cert-{index + 1}")
        if cid in seen:
            errors.append(f"RELEASE_CERTIFICATION_DUPLICATE: {cid}")
        seen.add(cid)
        for key in ("provider", "environment", "config_ref", "api_version",
                    "expires_at", "commit"):
            if not str(row.get(key) or "").strip():
                errors.append(f"RELEASE_CERTIFICATION_INCOMPLETE: {cid}:{key}")
        if str(row.get("commit") or "") and str(doc.get("commit") or "") \
                and str(row["commit"]) != str(doc["commit"]):
            errors.append(f"RELEASE_CERTIFICATION_COMMIT: {cid}")
        expires = str(row.get("expires_at") or "")
        try:
            expiry = datetime.fromisoformat(expires.replace("Z", "+00:00"))
            reference = datetime.fromisoformat(released.replace("Z", "+00:00")) \
                if released else datetime.now(timezone.utc)
            if expiry <= reference:
                errors.append(f"RELEASE_CERTIFICATION_EXPIRED: {cid}")
        except Exception:
            if expires:
                errors.append(f"RELEASE_CERTIFICATION_EXPIRY_INVALID: {cid}")
    return errors


def host_trust_errors(plan: dict, dep: dict, doc: dict) -> list[str]:
    """Verify the release identity signature when the package requires host trust."""
    release_cfg = dep.get("release") if isinstance(dep.get("release"), dict) else {}
    cfg = release_cfg.get("host_trust") if isinstance(release_cfg.get("host_trust"), dict) else {}
    if cfg.get("required") is not True:
        return []
    errors: list[str] = []
    if str(cfg.get("algorithm") or "Ed25519") != "Ed25519":
        errors.append("RELEASE_HOST_TRUST_CONTRACT_INVALID: algorithm must be Ed25519")
    proof = doc.get("host_trust_proof")
    if not isinstance(proof, dict):
        return errors + ["RELEASE_HOST_TRUST_PROOF_MISSING"]
    if str(proof.get("algorithm") or "") != "Ed25519":
        errors.append("RELEASE_HOST_TRUST_SIGNATURE_INVALID: proof algorithm")
    env_name = str(cfg.get("public_key_env") or "").strip()
    if not env_name:
        return errors + ["RELEASE_HOST_TRUST_CONTRACT_INVALID: public_key_env is empty"]
    public_b64 = os.environ.get(env_name, "")
    if not public_b64:
        return errors + ["RELEASE_HOST_TRUST_KEY_NOT_CONFIGURED"]
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError:
        return errors + ["RELEASE_HOST_TRUST_CRYPTO_UNAVAILABLE"]
    try:
        public = base64.b64decode(public_b64, validate=True)
        signature = base64.b64decode(str(proof.get("signature_b64") or ""), validate=True)
        if len(public) != 32:
            raise ValueError("Ed25519 public key must be 32 bytes")
        payload = {
            "release_id": doc.get("release_id"),
            "go_no_go": doc.get("go_no_go"),
            "artifact_digest": doc.get("artifact_digest"),
            "plan_digest": str(plan.get("plan_digest") or ""),
            "authorization_ref": doc.get("authorization_ref"),
            "rc_receipt": doc.get("rc_receipt"),
        }
        Ed25519PublicKey.from_public_bytes(public).verify(
            signature, canonical_json(payload).encode("utf-8"))
    except (ValueError, TypeError, InvalidSignature):
        return errors + ["RELEASE_HOST_TRUST_SIGNATURE_INVALID"]
    fingerprint = hashlib.sha256(public).hexdigest()
    if str(proof.get("key_id") or "") != fingerprint:
        errors.append("RELEASE_HOST_TRUST_KEY_ID_MISMATCH")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["verify"])
    ap.add_argument("--root", default=".")
    ap.add_argument("--release")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    plan = load(root / "construction/effective-plan.json", {}) or {}
    dep = plan.get("deployment_contract") if isinstance(plan.get("deployment_contract"), dict) else {}
    release_cfg = dep.get("release") if isinstance(dep.get("release"), dict) else {}
    candidates = []
    explicit = str(args.release or "").strip()
    if explicit:
        requested = root / explicit
        try:
            requested.resolve().relative_to(root.resolve())
        except ValueError:
            print(json.dumps({"schema_version": "1.0", "kind": "RELEASE_CHECK", "result": "FAIL",
                              "errors": [f"requested release record {explicit} escapes the package root"],
                              "limitations": ["Explicit --release must stay inside the package."]},
                             ensure_ascii=False, indent=2))
            return 1
        if not requested.is_file():
            print(json.dumps({"schema_version": "1.0", "kind": "RELEASE_CHECK", "result": "FAIL",
                              "errors": [f"requested release record {explicit} does not exist"],
                              "limitations": ["Explicit --release is authoritative; no fallback record is checked."]},
                             ensure_ascii=False, indent=2))
            return 1
        candidates.append(explicit)
    else:
        if release_cfg.get("record_path"):
            candidates.append(str(release_cfg["record_path"]))
        candidates += ["EXECUTION/RELEASE.json", "evidence/RELEASE.json", "evidence/G-RELEASE/RELEASE.json"]
    path = next((root / c for c in candidates if (root / c).is_file()), None)
    if path is None:
        print(json.dumps({"schema_version": "1.0", "kind": "RELEASE_CHECK", "result": "NOT_RUN",
                          "errors": [], "limitations": ["No release record; package stage is not a release."]},
                         ensure_ascii=False, indent=2))
        return 0
    doc = load(path, {}) or {}
    errors = []
    if not plan:
        errors.append("construction/effective-plan.json is missing; release gates cannot be evaluated")
    if not isinstance(doc, dict):
        errors.append("release record is not a JSON object")
        doc = {}
    go = str(doc.get("go_no_go") or "").upper()
    if go not in {"GO", "NO_GO"}:
        errors.append(f"go_no_go={go or 'MISSING'} (use GO or NO_GO)")
    if not doc.get("release_id"):
        errors.append("missing release_id")
    if go == "GO":
        starts_doc = load(root / "EXECUTION/STARTS.json", {}) or {}
        tasks_doc = load(root / "EXECUTION/TASKS.json", {}) or {}
        start_rows = [s for s in (starts_doc.get("starts") or []) if isinstance(s, dict)]
        task_rows = [t for t in (tasks_doc.get("tasks") or []) if isinstance(t, dict)]
        if not start_rows or not task_rows:
            errors.append("GO requires EXECUTION/STARTS.json and EXECUTION/TASKS.json")
        else:
            not_closed = [str(s.get("start_id")) for s in start_rows
                          if str(s.get("start_status") or s.get("status") or "").upper() != "CLOSED_DONE"]
            not_done = [str(t.get("task_id")) for t in task_rows
                        if str(t.get("status") or "").upper() != "DONE"]
            if not_closed:
                errors.append(f"GO requires every START CLOSED_DONE: {not_closed[:8]}")
            if not_done:
                errors.append(f"GO requires every Task DONE: {not_done[:8]}")
        missing = [k for k in ("release_id", "artifact_digest", "authorization_ref", "rc_receipt", "rollback")
                   if not doc.get(k)]
        if missing:
            errors.append(f"GO with missing {missing}")
        if not digest_shape(doc.get("artifact_digest")):
            errors.append(f"GO artifact_digest is not a real digest: {doc.get('artifact_digest')!r}")
        for key in ("authorization_ref", "rc_receipt", "rollback"):
            if placeholder(doc.get(key)):
                errors.append(f"GO {key} is a placeholder, not evidence: {doc.get(key)!r}")
        if doc.get("same_artifact") is not True:
            errors.append("GO without same_artifact")
        audit_gate = load(root / "EXECUTION/TEAM_AUDIT_GATE.json", {}) or {}
        if isinstance(audit_gate, dict) and audit_gate.get("release_blocked") is True:
            errors.append("GO blocked by audit release_blockers: " +
                          ", ".join(str(x) for x in (audit_gate.get("release_blockers") or [])[:6]))
        signoff = doc.get("signoff") if isinstance(doc.get("signoff"), dict) else {}
        if not signoff:
            errors.append("GO signoff is missing")
        else:
            for key in ("approver", "role", "reviewer", "prepared_by"):
                if not signoff.get(key) or placeholder(signoff.get(key)):
                    errors.append(f"GO signoff.{key} is missing or a placeholder")
            if signoff.get("separation_of_duties") is not True:
                errors.append("GO signoff lacks separation_of_duties=true")
            if signoff.get("approver") and signoff.get("reviewer") and signoff["approver"] == signoff["reviewer"]:
                errors.append("GO signoff approver equals reviewer")
            if signoff.get("approver") and signoff.get("prepared_by") and signoff["approver"] == signoff["prepared_by"]:
                errors.append("GO approver equals prepared_by")
            if signoff.get("reviewer") and signoff.get("prepared_by") and signoff["reviewer"] == signoff["prepared_by"]:
                errors.append("GO reviewer equals prepared_by")
        granted_at = str(doc.get("authorization_granted_at") or signoff.get("authorized_at") or "")
        released_at = str(doc.get("released_at") or doc.get("created_at") or "")
        if not granted_at or not released_at:
            errors.append("GO needs authorization_granted_at and released_at")
        else:
            from datetime import datetime, timezone
            try:
                a = datetime.fromisoformat(granted_at.replace("Z", "+00:00"))
                b = datetime.fromisoformat(released_at.replace("Z", "+00:00"))
                if a.tzinfo is None:
                    a = a.replace(tzinfo=timezone.utc)
                if b.tzinfo is None:
                    b = b.replace(tzinfo=timezone.utc)
                delta = (b - a).total_seconds()
                if delta < 0:
                    errors.append("GO authorization was granted after release")
                elif delta > 72 * 3600:
                    errors.append("GO authorization is older than 72h")
            except ValueError:
                errors.append("GO authorization/release timestamps are not ISO-8601")
        guard = doc.get("db_guard") if isinstance(doc.get("db_guard"), dict) else {}
        if not guard:
            errors.append("GO db_guard is missing")
        else:
            for key in ("backup", "recovery", "migration_id"):
                if (not guard.get(key) or placeholder(guard.get(key))
                        or len(str(guard.get(key)).strip()) < 4):
                    errors.append(f"GO db_guard.{key} is missing, too short, or a placeholder")
            if guard.get("irreversible") is True and not doc.get("rollback"):
                errors.append("GO irreversible migration has no rollback")
    if go == "GO":
        data_policy = plan.get("runtime_data_policy") if isinstance(plan.get("runtime_data_policy"), dict) else {}
        if str(data_policy.get("mode") or "").upper() == "EXPLICIT_DEMO":
            errors.append("EXPLICIT_DEMO artifact cannot receive production GO")
        required_stages = [str(x).upper() for x in (dep.get("required_stages") or []) if str(x)]
        deploy_applicability = str(dep.get("applicability") or "").upper()
        if deploy_applicability == "REQUIRED" and not required_stages:
            errors.append("deployment_contract.applicability=REQUIRED but required_stages is empty")
        declared_stages = {str(s.get("stage_id") or s.get("id") or "").upper()
                           for s in (dep.get("stages") or []) if isinstance(s, dict)}
        release_grade = {"STAGING_FULL", "RC_INDEPENDENT", "RELEASE", "PRODUCTION_SMOKE"}
        unrequired = sorted((declared_stages & release_grade) - set(required_stages))
        if unrequired:
            errors.append("release-grade stages exist but are not required: " + ", ".join(unrequired))
        release_contract = plan.get("release_contract") if isinstance(plan.get("release_contract"), dict) else {}
        if any(release_contract.get(k) for k in ("producer_task", "order", "artifact",
                                                 "authorization", "production_gate")):
            for key in ("producer_task", "order", "artifact", "authorization", "production_gate"):
                if not release_contract.get(key):
                    errors.append(f"release_contract lacks {key} but is active")
            task_ids = {str(t.get("task_id")) for t in task_rows}
            producer = str(release_contract.get("producer_task") or "")
            if producer and producer not in task_ids:
                errors.append(f"release_contract.producer_task {producer!r} is not a Task")
            production_gate = str(release_contract.get("production_gate") or "")
            if production_gate:
                prod_stage = next((s for s in (dep.get("stages") or [])
                                   if isinstance(s, dict)
                                   and str(s.get("gate_id") or "") == production_gate), None)
                if not prod_stage:
                    errors.append(f"release_contract.production_gate {production_gate!r} has no deployment stage")
                elif str(prod_stage.get("stage_id") or "").upper() not in required_stages:
                    errors.append(f"release_contract.production_gate stage is not required: {production_gate!r}")
        if required_stages:
            raw_stages = doc.get("stages")
            if isinstance(raw_stages, dict):
                stage_rows = {str(k).upper(): v for k, v in raw_stages.items() if isinstance(v, dict)}
            elif isinstance(raw_stages, list):
                stage_rows = {str(x.get("stage_id") or x.get("id") or "").upper(): x
                              for x in raw_stages if isinstance(x, dict)}
            else:
                stage_rows = {}
            # Production Smoke is post-GO evidence; it cannot be a precondition
            # of the GO record that authorizes the deployment it observes.
            required_for_go = [sid for sid in required_stages if sid != "PRODUCTION_SMOKE"]
            for sid in required_for_go:
                row = stage_rows.get(sid)
                if not row:
                    errors.append(f"GO missing stage evidence {sid}")
                    continue
                if str(row.get("verdict") or "").upper() != "PASS":
                    errors.append(f"{sid}: stage verdict={row.get('verdict')!r}")
                if not row.get("evidence_ref"):
                    errors.append(f"{sid}: stage evidence_ref missing")
                else:
                    ref = str(row.get("evidence_ref"))
                    ref_path = (root / ref).resolve()
                    try:
                        ref_path.relative_to(root.resolve())
                    except ValueError:
                        errors.append(f"{sid}: evidence_ref {ref!r} escapes the package root")
                        continue
                    idx = load(root / "EXECUTION/EVIDENCE_INDEX.json", {}) or {}
                    records = [x for x in (idx.get("records") or []) if isinstance(x, dict)]
                    known = {str(x.get("evidence_id") or x.get("id")): x for x in records}
                    if not ref_path.is_file() and ref not in known:
                        errors.append(f"{sid}: evidence_ref {ref!r} does not resolve to a file or evidence record")
                    elif ref_path.is_file():
                        if ref_path.suffix.lower() != ".json":
                            errors.append(f"{sid}: evidence_ref must be a structured JSON/JUnit record, not {ref}")
                        else:
                            ev = load(ref_path, None)
                            if not isinstance(ev, dict):
                                errors.append(f"{sid}: evidence_ref JSON is invalid")
                            else:
                                status = str(ev.get("result") or ev.get("status") or ev.get("verdict") or "").upper()
                                if status not in {"PASS", "SUCCESS", "VERIFIED", "LIVE_VERIFIED"}:
                                    errors.append(f"{sid}: evidence_ref result={status or 'EMPTY'}")
                                if str(ev.get("evidence_origin") or "") != "PRODUCT":
                                    errors.append(f"{sid}: EVIDENCE_ORIGIN_NOT_PRODUCT")
                                if not ev.get("artifact_digest"):
                                    errors.append(f"{sid}: evidence_ref lacks artifact_digest")
                                elif str(ev.get("artifact_digest")) != str(doc.get("artifact_digest")):
                                    errors.append(f"{sid}: evidence_ref artifact_digest differs from release")
                                if not str(ev.get("run_id") or "").strip():
                                    errors.append(f"{sid}: evidence_ref lacks run_id")
                                if not str(ev.get("observed_postcondition") or ev.get("postcondition") or "").strip():
                                    errors.append(f"{sid}: evidence_ref lacks observed_postcondition")
                                if sid == "STAGING_FULL":
                                    errors.extend(rc_journey_matrix_errors(root, plan, ev))
                    elif ref in known:
                        ev = known[ref]
                        if str(ev.get("result") or ev.get("status") or "").upper() not in {"PASS", "SUCCESS", "VERIFIED", "LIVE_VERIFIED"}:
                            errors.append(f"{sid}: evidence record {ref} is not PASS")
                        if str(ev.get("evidence_origin") or "") != "PRODUCT":
                            errors.append(f"{sid}: EVIDENCE_ORIGIN_NOT_PRODUCT")
                        if not ev.get("artifact_digest") or str(ev.get("artifact_digest")) != str(doc.get("artifact_digest")):
                            errors.append(f"{sid}: evidence record {ref} lacks the release artifact digest")
                        if not str(ev.get("run_id") or "").strip():
                            errors.append(f"{sid}: evidence record {ref} lacks run_id")
                if not row.get("artifact_digest"):
                    errors.append(f"{sid}: stage artifact_digest missing")
                elif not digest_shape(row.get("artifact_digest")):
                    errors.append(f"{sid}: stage artifact_digest is not a real digest")
                elif str(row.get("artifact_digest")) != str(doc.get("artifact_digest")):
                    errors.append(f"{sid}: artifact_digest differs from release artifact")
        providers = plan.get("provider_contract") if isinstance(plan.get("provider_contract"), list) else (dep.get("providers") or [])
        for p in providers:
            if not isinstance(p, dict):
                continue
            pid = str(p.get("provider_id") or p.get("id") or "provider")
            if str(p.get("client_status") or "").upper() == "DISABLED_BY_DESIGN":
                continue
            if p.get("core") is False:
                continue
            mode = str(p.get("production_mode") or "").upper()
            if mode != "LIVE_VERIFIED":
                errors.append(f"{pid}: core Provider is {mode or 'MISSING'} at GO (an enabled core Provider must be LIVE_VERIFIED, not CONFIG_READY)")
            elif not p.get("probe_receipt") or placeholder(p.get("probe_receipt")):
                errors.append(f"{pid}: core Provider has no real probe_receipt at GO")
            else:
                receipt = str(p.get("probe_receipt"))
                path = (root / receipt).resolve()
                try:
                    path.relative_to(root.resolve())
                    resolved = path.is_file()
                except ValueError:
                    resolved = False
                if not resolved:
                    idx = load(root / "EXECUTION/EVIDENCE_INDEX.json", {}) or {}
                    resolved = any(str(r.get("evidence_id") or r.get("id")) == receipt
                                   for r in (idx.get("records") or []) if isinstance(r, dict))
                if not resolved:
                    errors.append(f"{pid}: probe_receipt {receipt!r} does not resolve to a package file or evidence record")
                else:
                    probe_doc = load(path, {}) if path.is_file() else next(
                        (x for x in (load(root / "EXECUTION/EVIDENCE_INDEX.json", {}) or {}).get("records", [])
                         if isinstance(x, dict)
                         and str(x.get("evidence_id") or x.get("id")) == receipt), {})
                    if str((probe_doc or {}).get("evidence_origin") or "") != "PRODUCT":
                        errors.append(f"{pid}: EVIDENCE_ORIGIN_NOT_PRODUCT")
        live_providers = [p for p in providers if isinstance(p, dict)
                          and str(p.get("production_mode") or "").upper() == "LIVE_VERIFIED"]
        if live_providers:
            raw_providers = doc.get("providers")
            if isinstance(raw_providers, dict):
                provider_rows = {str(k): v for k, v in raw_providers.items() if isinstance(v, dict)}
            elif isinstance(raw_providers, list):
                provider_rows = {str(x.get("provider_id") or x.get("id")): x for x in raw_providers if isinstance(x, dict)}
            else:
                provider_rows = {}
            for p in live_providers:
                pid = str(p.get("provider_id") or p.get("id"))
                row = provider_rows.get(pid)
                if not row:
                    errors.append(f"GO missing provider receipt {pid}")
                    continue
                if str(row.get("status") or row.get("result") or "").upper() not in {"LIVE_VERIFIED", "PASS", "SUCCESS"}:
                    errors.append(f"{pid}: provider is not LIVE_VERIFIED/PASS")
                if not (row.get("receipt") or row.get("evidence_ref")):
                    errors.append(f"{pid}: provider receipt missing")
                elif placeholder(row.get("receipt") or row.get("evidence_ref")):
                    errors.append(f"{pid}: provider receipt is a placeholder")
    if go == "GO":
        # RC receipt, supply chain, START close receipts and host trust turn a
        # self-declared GO into a checkable release assurance chain.
        rc_doc, rc_problem = resolve_receipt(root, doc.get("rc_receipt"))
        if rc_problem:
            errors.append(rc_problem)
        required_stages = [str(x).upper() for x in (dep.get("required_stages") or []) if str(x)]
        if isinstance(rc_doc, dict):
            if str(rc_doc.get("evidence_origin") or "") != "PRODUCT":
                errors.append("rc_receipt: EVIDENCE_ORIGIN_NOT_PRODUCT")
            if str(rc_doc.get("artifact_digest") or "") != str(doc.get("artifact_digest") or ""):
                errors.append("rc_receipt artifact_digest differs from the release artifact")
            if "RC_INDEPENDENT" in required_stages:
                if rc_doc.get("fresh_replay") is not True:
                    errors.append("rc_receipt lacks fresh_replay=true")
                for key in ("seed_namespace", "environment_id"):
                    if not str(rc_doc.get(key) or "").strip():
                        errors.append(f"rc_receipt lacks {key}")
                errors.extend(rc_journey_matrix_errors(root, plan, rc_doc))
        if doc.get("plan_digest") and str(doc.get("plan_digest")) != str(plan.get("plan_digest") or ""):
            errors.append("release plan_digest differs from the effective plan")
        artifact_cfg = dep.get("artifact") if isinstance(dep.get("artifact"), dict) else {}
        required_digests = [str(x) for x in (artifact_cfg.get("required_digests") or []) if str(x)]
        if required_digests:
            supply = doc.get("supply_chain") if isinstance(doc.get("supply_chain"), dict) else {}
            if not supply and isinstance(doc.get("artifact_digests"), dict):
                supply = doc["artifact_digests"]
            for key in required_digests:
                if not digest_shape(supply.get(key)):
                    errors.append(f"release supply_chain.{key} is missing or not a digest")
        if isinstance(plan.get("compiler"), dict) and plan.get("compiler"):
            for start in start_rows:
                if str(start.get("start_status") or start.get("status") or "").upper() == "CLOSED_DONE":
                    errors.extend(start_close_receipt_errors(root, start))
        errors.extend(certification_errors(plan, dep, doc))
        errors.extend(host_trust_errors(plan, dep, doc))
    out = {
        "schema_version": "1.0", "kind": "RELEASE_CHECK",
        "evidence_level": "RECORDED", "audit_class": "EVIDENCE",
        "gate_eligible": False, "can_close_task": False, "can_close_start": False, "can_close_release": False,
        "result": "FAIL" if errors else ("RECORDED" if go == "GO" else "NO_GO"),
        "record_verdict": go,
        "record": str(path.relative_to(root)),
        "errors": errors,
        "limitations": ["Checks recorded release identity; it does not deploy, verify Provider LIVE, or prove production smoke."],
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
