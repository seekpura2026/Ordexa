#!/usr/bin/env python3
"""M4-1/M4-2: a thin, explicit construction-round controller.

The controller orchestrates the existing tools; it does not invent a second
state machine. It writes only EXECUTION/ROUND_LEDGER.json and
EXECUTION/ROUND_STATE.json. Task/RUN/AUDIT/FINALIZE state remains owned by the
tools it calls.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import shutil
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import intake_rounds  # noqa: E402
import team_audit  # noqa: E402

LEDGER_REL = "EXECUTION/ROUND_LEDGER.json"
STATE_REL = "EXECUTION/ROUND_STATE.json"
POLICY_REL = "construction/ROUND_POLICY.json"
DEFAULT_POLICY = {"max_rounds": 3, "max_attempts_per_finding": 2,
                  "max_role_wait_seconds": 300}
SCHEMA_VERSION = "1.0"


def _load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def _digest(path: Path) -> str:
    if path.is_file():
        return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    if path.is_dir():
        tree = hashlib.sha256()
        for item in sorted(p for p in path.rglob("*") if p.is_file()):
            tree.update(item.relative_to(path).as_posix().encode("utf-8") + b"\0")
            tree.update(item.read_bytes())
        return "sha256:" + tree.hexdigest()
    return ""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _run(root: Path, script: str, *args: str) -> tuple[int, str]:
    # Prefer the controller's own sibling tools, exactly like export_package;
    # a package-local copy is a fallback for a self-contained package, not the
    # authority when the skill runs the round.
    target = Path(__file__).with_name(script)
    if not target.is_file():
        target = root / "checks" / script
    if not target.is_file():
        return 127, f"SCRIPT_MISSING: {script}"
    proc = subprocess.run([sys.executable, "-I", str(target), *args, "--root", str(root)],
                          cwd=root, text=True, capture_output=True)
    return proc.returncode, (proc.stdout or proc.stderr or "")


def _policy(root: Path) -> dict:
    doc = _load(root / POLICY_REL, {}) or {}
    policy = dict(DEFAULT_POLICY)
    if isinstance(doc, dict):
        for key in DEFAULT_POLICY:
            if isinstance(doc.get(key), int) and not isinstance(doc.get(key), bool) \
                    and doc[key] >= 1:
                policy[key] = doc[key]
    return policy


def _source_round_digest(root: Path) -> str:
    folder = root / "EXECUTION/INTAKE_ROUNDS"
    if not folder.is_dir():
        return "UNKNOWN"
    rounds = []
    for path in folder.glob("R*.json"):
        doc = _load(path, {})
        if not isinstance(doc, dict):
            continue
        if str(doc.get("status") or "").upper() != "ADMITTED":
            continue
        match = re.fullmatch(r"R([0-9]+)", str(doc.get("round_id") or path.stem))
        if match:
            rounds.append((int(match.group(1)), doc))
    if not rounds:
        return "UNKNOWN"
    registry = _load(root / "EXECUTION/SOURCE_REGISTRY.json", {}) or {}
    current = str((registry or {}).get("current_round") or "")
    for number, doc in rounds:
        if f"R{number}" == current:
            return intake_rounds.round_digest(doc)
    return intake_rounds.round_digest(max(rounds, key=lambda row: row[0])[1])


def _findings(payload: str, round_id: str) -> list[dict]:
    try:
        doc = json.loads(payload)
    except Exception:
        return []
    out = []
    for index, row in enumerate(doc.get("findings") or [], start=1):
        if not isinstance(row, dict):
            continue
        severity = str(row.get("severity") or "INFO").upper()
        if severity not in {"P0", "P1", "P2", "P3", "INFO"}:
            severity = "INFO"
        out.append({
            "finding_id": f"{round_id}-F{index:03d}",
            "severity": severity,
            "code": str(row.get("code") or "UNKNOWN"),
            "owner": "package",
            "status": "OPEN",
            "fix_ref": "",
            "recheck_ref": "",
        })
    return out


def _round_result(findings: list[dict], failed_commands: list[str] | None = None,
                  audit_result: str = "") -> str:
    if failed_commands:
        return "FAIL"
    if str(audit_result or "").upper() not in {"PASS", "PASS_WITH_LIMITATIONS"}:
        return "FAIL"
    severities = {f["severity"] for f in findings if f.get("status") == "OPEN"}
    if severities & {"P0", "P1"}:
        return "FAIL"
    if severities & {"P2", "P3"}:
        return "PASS_WITH_LIMITATIONS"
    return "PASS"


def _inventory(root: Path) -> str:
    """M4-2: produce the host inventory the round epoch binds."""
    data = {
        "schema_version": "1.0", "kind": "HOST_INVENTORY",
        "platform": sys.platform, "machine": platform.machine(),
        "python": platform.python_version(),
        "tools": {name: shutil.which(name) or ""
                  for name in ("python3", "node", "pnpm", "git", "docker")},
    }
    path = root / "EXECUTION/HOST_INVENTORY.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return _digest(path)


def _epoch(root: Path) -> dict:
    plan = _load(root / "construction/effective-plan.json", {}) or {}
    if not isinstance(plan, dict) or not plan:
        plan = _load(root / "ONEPACK_PLAN.json", {}) or {}
    plan_digest = str(plan.get("plan_digest") or _digest(root / "ONEPACK_PLAN.json"))
    host = _inventory(root)
    return {
        "plan_digest": plan_digest,
        "source_round_digest": _source_round_digest(root),
        "host_inventory_digest": host,
        "evidence_origin": "UNKNOWN",
    }


def validate_ledger(doc: dict) -> list[str]:
    errors = []
    if not isinstance(doc, dict):
        return ["ROUND_LEDGER_INVALID"]
    if str(doc.get("schema_version")) != SCHEMA_VERSION:
        errors.append("ROUND_LEDGER_VERSION")
    policy = doc.get("policy") if isinstance(doc.get("policy"), dict) else {}
    for key in ("max_rounds", "max_attempts_per_finding", "max_role_wait_seconds"):
        if not isinstance(policy.get(key), int) or isinstance(policy.get(key), bool) or policy[key] < 1:
            errors.append(f"ROUND_POLICY_INVALID: {key}")
    rounds = doc.get("rounds")
    if not isinstance(rounds, list) or not rounds:
        return errors + ["ROUND_LEDGER_NO_ROUNDS"]
    seen = set()
    for round_doc in rounds:
        if not isinstance(round_doc, dict):
            errors.append("ROUND_INVALID")
            continue
        rid = str(round_doc.get("round_id") or "")
        if not rid or rid in seen:
            errors.append(f"ROUND_ID_INVALID: {rid!r}")
        seen.add(rid)
        epoch = round_doc.get("epoch") if isinstance(round_doc.get("epoch"), dict) else {}
        for key in ("plan_digest", "source_round_digest", "host_inventory_digest"):
            if not str(epoch.get(key) or "").strip():
                errors.append(f"ROUND_EPOCH_INVALID: {rid}:{key}")
        if str(round_doc.get("result") or "") not in {"PASS", "PASS_WITH_LIMITATIONS", "FAIL"}:
            errors.append(f"ROUND_RESULT_INVALID: {rid}")
        findings = round_doc.get("findings") if isinstance(round_doc.get("findings"), list) else []
        result = str(round_doc.get("result") or "")
        for finding in findings:
            severity = str(finding.get("severity") or "").upper()
            status = str(finding.get("status") or "OPEN")
            if status == "WAIVED" and severity in {"P0", "P1"}:
                errors.append(f"ROUND_WAIVED_BLOCKING: {rid}:{finding.get('finding_id')}")
            if result == "PASS" and status not in {"CLOSED", "WAIVED"}:
                errors.append(f"ROUND_PASS_OPEN_FINDING: {rid}:{finding.get('finding_id')}")
            if result == "PASS_WITH_LIMITATIONS" and status == "OPEN" \
                    and severity in {"P0", "P1"}:
                errors.append(f"ROUND_LIMITATION_OPEN_BLOCKING: {rid}:{finding.get('finding_id')}")
    if len(rounds) > int(policy.get("max_rounds") or 0):
        errors.append("ROUND_CAP_EXCEEDED")
    return errors


def _audit_findings(root: Path, round_id: str) -> list[dict]:
    gate = _load(root / "EXECUTION/TEAM_AUDIT_GATE.json", {}) or {}
    out = []
    for index, error in enumerate(gate.get("errors") or [], start=1):
        out.append({"finding_id": f"{round_id}-A{index:03d}", "severity": "P1",
                    "code": str(error).split(":", 1)[0], "owner": "team-audit",
                    "status": "OPEN", "fix_ref": "", "recheck_ref": ""})
    for index, row in enumerate(gate.get("backlog") or [], start=1):
        if not isinstance(row, dict) or str(row.get("status") or "OPEN") != "OPEN":
            continue
        out.append({"finding_id": f"{round_id}-B{index:03d}",
                    "severity": str(row.get("severity") or "P2"),
                    "code": str(row.get("code") or "AUDIT_BACKLOG"),
                    "owner": str(row.get("owner") or "team-audit"),
                    "status": "OPEN", "fix_ref": "", "recheck_ref": ""})
    return out


def run(root: Path, *, write: bool = False) -> dict:
    root = root.resolve()
    if not write:
        # A round rebuilds the plan/package, runs the audit and may export. It
        # is not a dry-run command; --write is required so a preview can never
        # mutate or publish by accident.
        raise ValueError("ROUND_WRITE_REQUIRED")
    ledger = _load(root / LEDGER_REL, {}) or {}
    rounds = [r for r in ledger.get("rounds") or [] if isinstance(r, dict)] \
        if isinstance(ledger, dict) else []
    policy = _policy(root)
    if not (root / "EXECUTION/SOURCE_INDEX").is_dir() or _source_round_digest(root) == "UNKNOWN":
        raise ValueError("V6_SOURCE_BUNDLE_REQUIRED")
    if len(rounds) >= policy["max_rounds"]:
        raise ValueError("ROUND_CAP_REACHED")
    round_id = f"R{len(rounds) + 1}"
    commands = []
    codes = {}
    for script, args in (
            ("build_plan.py", ("--write",)),
            ("build_onepack.py", ("--write",)),
            ("gspec.py", ("write",)),
            ("finalize_package.py", ("--phase", "build")),
            ("team_audit.py", ("prepare",)),
            ("team_audit.py", ("verify", "--write", "--round", round_id)),
    ):
        code, out = _run(root, script, *args)
        codes[script + ":" + " ".join(args)] = code
        commands.append({"script": script, "args": list(args), "code": code,
                         "output": out[-400:]})
    verify_code, verify_out = _run(root, "onepack.py", "verify")
    codes["onepack.py:verify"] = verify_code
    commands.append({"script": "onepack.py", "args": ["verify"],
                     "code": verify_code, "output": verify_out[-400:]})
    findings = _findings(verify_out, round_id)
    findings.extend(_audit_findings(root, round_id))
    failed_commands = [key for key, code in codes.items() if code != 0]
    for index, key in enumerate(failed_commands, start=1):
        findings.append({"finding_id": f"{round_id}-C{index:03d}", "severity": "P1",
                         "code": "ROUND_COMMAND_FAILED", "owner": "package",
                         "status": "OPEN", "fix_ref": key, "recheck_ref": ""})
    audit_gate = _load(root / "EXECUTION/TEAM_AUDIT_GATE.json", {}) or {}
    audit_result = str(audit_gate.get("result") or "")
    history = Counter()
    for prior in rounds:
        codes_in_round = {str(f.get("code") or "") for f in (prior.get("findings") or [])
                          if isinstance(f, dict) and str(f.get("status") or "OPEN") == "OPEN"}
        history.update(code for code in codes_in_round if code)
    exhausted = [f["code"] for f in findings
                 if history.get(f["code"], 0) >= policy["max_attempts_per_finding"]]
    if exhausted:
        raise ValueError(f"FINDING_ATTEMPTS_EXHAUSTED: {exhausted[0]}")
    for index, timeout in enumerate(
            team_audit.role_wait_timeout(root, policy["max_role_wait_seconds"]), start=1):
        findings.append({
            "finding_id": f"{round_id}-T{index:03d}",
            "severity": "P1",
            "code": str(timeout.get("code") or "ROLE_TIMEOUT"),
            "owner": "team-audit",
            "status": "OPEN",
            "fix_ref": "",
            "recheck_ref": "",
        })
    result = _round_result(findings, failed_commands, audit_result)
    next_round = (f"R{len(rounds) + 2}"
                  if result == "FAIL" and len(rounds) + 1 < policy["max_rounds"] else None)
    # Export checks ROUND_STATE before it writes the zip. Publish the current
    # round result first so a passing R2 is not blocked by the previous R1
    # FAIL, while a manual export after a failing round still refuses.
    if write and result != "FAIL":
        export_out = root.parent / f"{root.name}-{round_id}.zip"
        commands.append({"script": "export_package.py",
                         "args": ["--out", str(export_out), "--allow-warn"],
                         "code": 0, "output": ""})
        provisional_state = {"schema_version": SCHEMA_VERSION, "round_id": round_id,
                             "result": result, "next_round": next_round,
                             "commands": commands, "updated_at": _now()}
        (root / STATE_REL).parent.mkdir(parents=True, exist_ok=True)
        (root / STATE_REL).write_text(
            json.dumps(provisional_state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    export_out = None
    export_code = None
    if result == "FAIL":
        export_code = None
    else:
        export_out = root.parent / f"{root.name}-{round_id}.zip"
        export_code, export_log = _run(root, "export_package.py", "--out", str(export_out), "--allow-warn")
        codes["export_package.py"] = export_code
        if commands and commands[-1].get("script") == "export_package.py":
            commands[-1]["code"] = export_code
            commands[-1]["output"] = export_log[-400:]
        if export_code != 0:
            findings.append({"finding_id": f"{round_id}-E001", "severity": "P1",
                             "code": "ROUND_EXPORT_FAILED", "owner": "package",
                             "status": "OPEN", "fix_ref": "", "recheck_ref": ""})
            result = "FAIL"
            next_round = (f"R{len(rounds) + 2}"
                          if len(rounds) + 1 < policy["max_rounds"] else None)
    result = _round_result(findings, failed_commands, audit_result)
    epoch = _epoch(root)
    next_round = None
    if result == "FAIL" and len(rounds) + 1 < policy["max_rounds"]:
        next_round = f"R{len(rounds) + 2}"
    round_doc = {
        "round_id": round_id,
        "epoch": epoch,
        "inputs": {
            "plan_mapping": _digest(root / "construction/PLAN_MAPPING.json"),
            "source_registry": _digest(root / "EXECUTION/SOURCE_REGISTRY.json"),
            "source_index_dir": _digest(root / "EXECUTION/SOURCE_INDEX"),
        },
        "outputs": {
            "plan": _digest(root / "ONEPACK_PLAN.json"),
            "effective_plan": _digest(root / "construction/effective-plan.json"),
            "coverage": _digest(root / "EXECUTION/COVERAGE.json"),
            "host_inventory": _digest(root / "EXECUTION/HOST_INVENTORY.json"),
            "round_export": str(export_out) if export_code == 0 else "",
        },
        "findings": findings,
        "result": result,
        "next_round": next_round,
        "commands": commands,
        "created_at": _now(),
    }
    # `commands` is internal evidence; the schema is strict, so keep it out of
    # the ledger and put it in ROUND_STATE instead.
    ledger_round = {k: v for k, v in round_doc.items() if k in {
        "round_id", "epoch", "inputs", "outputs", "findings", "result", "next_round"}}
    out_ledger = {"schema_version": SCHEMA_VERSION, "policy": policy,
                  "rounds": rounds + [ledger_round]}
    errors = validate_ledger(out_ledger)
    if errors:
        raise ValueError("; ".join(errors[:8]))
    state = {"schema_version": SCHEMA_VERSION, "round_id": round_id,
             "result": result, "next_round": next_round,
             "commands": commands, "updated_at": _now()}
    if write:
        (root / LEDGER_REL).parent.mkdir(parents=True, exist_ok=True)
        (root / LEDGER_REL).write_text(
            json.dumps(out_ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (root / STATE_REL).write_text(
            json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        # The round record must travel with the artifact. Re-export now that
        # LEDGER_REL/STATE_REL/EVIDENCE exist; the first export only proved the
        # package could be written.
        export2 = None
        if export_code == 0 and export_out is not None:
            export2, export2_log = _run(root, "export_package.py",
                                        "--out", str(export_out), "--allow-warn")
            if export2 != 0:
                result = "FAIL"
                round_doc["result"] = "FAIL"
                round_doc["outputs"]["round_export"] = ""
                round_doc["next_round"] = (f"R{len(rounds) + 2}"
                                           if len(rounds) + 1 < policy["max_rounds"] else None)
                ledger_round = {k: v for k, v in round_doc.items() if k in {
                    "round_id", "epoch", "inputs", "outputs", "findings",
                    "result", "next_round"}}
                out_ledger = {"schema_version": SCHEMA_VERSION, "policy": policy,
                              "rounds": rounds + [ledger_round]}
                state.update({"result": result, "next_round": round_doc["next_round"],
                              "commands": commands})
                (root / LEDGER_REL).write_text(
                    json.dumps(out_ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            # When both exports succeeded, ROUND_STATE was written before the
            # artifact and is part of CONTROL_MANIFEST; do not rewrite it after
            # the zip or the exported control hash would stop matching disk.
            if not (export_code == 0 and export2 == 0):
                (root / STATE_REL).write_text(
                    json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if result == "FAIL" and export_out is not None:
            # A failed round must not leave the provisional first export on disk.
            Path(export_out).unlink(missing_ok=True)
            Path(str(export_out) + ".sha256").unlink(missing_ok=True)
            Path(str(export_out) + ".EXPORT.json").unlink(missing_ok=True)
    return {"result": result, "round_id": round_id, "next_round": next_round,
            "findings": len(findings), "written": write}


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="command", required=True)
    run_p = sub.add_parser("run")
    run_p.add_argument("--root", default=".")
    run_p.add_argument("--write", action="store_true")
    status_p = sub.add_parser("status")
    status_p.add_argument("--root", default=".")
    check_p = sub.add_parser("check")
    check_p.add_argument("--root", default=".")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    if args.command == "run":
        try:
            print(json.dumps(run(root, write=args.write), ensure_ascii=False, indent=2))
        except ValueError as exc:
            print(json.dumps({"result": "FAIL", "error": str(exc)}, ensure_ascii=False))
            return 1
        return 0
    doc = _load(root / LEDGER_REL, {}) or {}
    if args.command == "check":
        errors = validate_ledger(doc)
        print(json.dumps({"result": "PASS" if not errors else "FAIL",
                          "errors": errors[:20]}, ensure_ascii=False))
        return 0 if not errors else 1
    print(json.dumps(doc, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
