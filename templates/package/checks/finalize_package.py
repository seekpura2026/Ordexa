#!/usr/bin/env python3
"""Two-phase package finalization.

Phase `build` compiles the package and stops at `team_audit prepare`; it never
writes a reviewer receipt. Independent contexts then write receipts. Phase
`verify --resume` re-verifies the audit and finishes the package.

Every step is declarative: a package-local script, arguments and outputs. The
script refuses an out-of-package path, records FINALIZE_STATE.json and can be
resumed without repeating completed steps.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

STEPS_REL = "EXECUTION/FINALIZE_STEPS.json"
STATE_REL = "EXECUTION/FINALIZE_STATE.json"

DEFAULT_STEPS = {
    "schema_version": "1.0",
    "steps": [
        {"step_id": "build-plan", "phase": "build", "script": "checks/build_plan.py",
         "args": ["--root", ".", "--write"],
         "requires": "construction/PLAN_MAPPING.json", "skip_if": "ONEPACK_PLAN.json",
         "tracks": ["construction/PLAN_MAPPING.json", "EXECUTION/SOURCE_REGISTRY.json",
                    "EXECUTION/SOURCE_INDEX", "MODEL", "construction/PRD_DERIVATION.json"],
         "outputs": ["ONEPACK_PLAN.json"], "idempotent": True, "fail_closed": True},
        {"step_id": "build-onepack", "phase": "build", "script": "checks/build_onepack.py",
         "args": ["--root", ".", "--write"], "skip_if": "EXECUTION/COVERAGE_BINDINGS.json",
         "tracks": ["ONEPACK_PLAN.json", "construction/PLAN_MAPPING.json",
                    "EXECUTION/SOURCE_REGISTRY.json", "EXECUTION/SOURCE_INDEX", "MODEL"],
         "outputs": ["EXECUTION/COVERAGE_BINDINGS.json"],
         "idempotent": True, "fail_closed": True},
        {"step_id": "build-domains", "optional": True, "phase": "build", "script": "checks/build_domains.py",
         "args": ["--root", ".", "--write"], "requires": "construction/DOMAIN_MAPPING.json",
         "outputs": ["CURRENT_SPEC/domains"], "idempotent": True, "fail_closed": True},
        {"step_id": "integrate-domains", "optional": True, "phase": "build", "script": "checks/integrate_domains.py",
         "args": ["--root", "."], "requires": "CURRENT_SPEC/domains",
         "outputs": [], "idempotent": True, "fail_closed": True},
        {"step_id": "audit-domains", "optional": True, "phase": "build", "script": "checks/audit_domains.py",
         "args": ["--root", ".", "--no-legacy", "--deep", "--write"],
         "requires": "CURRENT_SPEC/domains", "outputs": ["EXECUTION/DOMAIN_GATE.json"],
         "idempotent": True, "fail_closed": True},
        {"step_id": "team-audit-prepare", "phase": "build", "script": "checks/team_audit.py",
         "args": ["prepare", "--root", "."], "outputs": ["EXECUTION/AUDIT_PLAN.json"],
         "idempotent": True, "fail_closed": True},
        {"step_id": "team-audit-verify", "phase": "verify", "script": "checks/team_audit.py",
         "args": ["verify", "--root", ".", "--write", "--resume"],
         "outputs": ["EXECUTION/TEAM_AUDIT_GATE.json"], "idempotent": True, "fail_closed": True},
        {"step_id": "model-gate", "phase": "verify", "script": "checks/model_check.py",
         "args": ["--root", "."], "outputs": [], "idempotent": True, "fail_closed": True},
        {"step_id": "domain-gate", "optional": True, "phase": "verify", "script": "checks/audit_domains.py",
         "args": ["--root", ".", "--no-legacy", "--deep", "--write"],
         "requires": "CURRENT_SPEC/domains", "outputs": ["EXECUTION/DOMAIN_GATE.json"],
         "idempotent": True, "fail_closed": True},
        {"step_id": "update-status", "phase": "verify", "script": "checks/update_status.py",
         "args": ["--root", "."], "outputs": ["PACKAGE_STATUS.json"],
         "idempotent": True, "fail_closed": True},
        {"step_id": "build-manifest", "phase": "verify", "script": "checks/build_manifest.py",
         "args": ["--root", "."], "outputs": ["MANIFEST.sha256"],
         "idempotent": True, "fail_closed": True},
        {"step_id": "build-views", "phase": "verify", "script": "checks/build_views.py",
         "args": ["--root", "."], "outputs": ["EXECUTION/VIEWS.json"],
         # Views are projections of these ledgers; a changed blocker or state
         # must invalidate a resumed view even when VIEWS.json itself is intact.
         "tracks": ["EXECUTION/BLOCKERS.json", "EXECUTION/STATE.json", "state/STATE.json",
                    "PACKAGE_STATUS.json", "EXECUTION/DOMAIN_GATE.json",
                    "EXECUTION/DOMAIN_LINT.json", "EXECUTION/AUTHORIZATION.json",
                    "EXECUTION/STARTS.json", "EXECUTION/EVIDENCE_INDEX.json",
                    "EXECUTION/CHAIN.json", "HANDOFF.json"],
         "idempotent": True, "fail_closed": True},
        {"step_id": "docs-refresh", "phase": "verify", "script": "checks/package_docs.py",
         "args": ["--root", ".", "--refresh"],
         "outputs": ["PACKAGE_INDEX.md", "DOCUMENT_GRAPH.json"],
         "tracks": ["construction/effective-plan.json", "ONEPACK_PLAN.json",
                    "EXECUTION/ACCEPTANCE.json", "EXECUTION/STARTS.json",
                    "EXECUTION/TASKS.json", "state/STATE.json", "HANDOFF.json"],
         "idempotent": True, "fail_closed": True},
        {"step_id": "onepack-verify", "phase": "verify", "script": "checks/onepack.py",
         "args": ["verify", "--root", "."], "outputs": [],
         "idempotent": True, "fail_closed": True},
    ],
}


def load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def _no_symlink_parent(path: Path, root: Path) -> None:
    current = path
    while current != root and root in current.parents:
        if current.is_symlink():
            raise ValueError(f"refusing symlink path component: {current}")
        current = current.parent


def write(path: Path, data) -> None:
    if path.is_symlink():
        raise ValueError(f"refusing symlink target: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def steps_doc(root: Path) -> dict:
    doc = load(root / STEPS_REL)
    return doc if isinstance(doc, dict) and isinstance(doc.get("steps"), list) else DEFAULT_STEPS


def _contained(root: Path, rel: str) -> tuple[Path | None, str]:
    text = str(rel or "").strip()
    if not text:
        return None, "empty path"
    norm = text.replace("\\", "/")
    if norm.startswith("/") or any(part == ".." for part in norm.split("/")):
        return None, f"path escapes the package: {text!r}"
    path = (root / norm).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        return None, f"path escapes the package: {text!r}"
    return path, ""


def _fingerprint(path: Path) -> dict:
    if path.is_symlink():
        return {"type": "symlink", "target": str(path.readlink())}
    if path.is_dir():
        rows = []
        for child in sorted(path.rglob("*")):
            if not child.is_file() or child.is_symlink():
                continue
            data = child.read_bytes()
            rows.append([child.relative_to(path).as_posix(), len(data),
                         hashlib.sha256(data).hexdigest()])
        return {"type": "dir", "files": len(rows),
                "digest": hashlib.sha256(
                    json.dumps(rows, ensure_ascii=False).encode("utf-8")).hexdigest()}
    data = path.read_bytes()
    return {"type": "file", "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def _step_definition(root: Path, step: dict) -> str:
    script = str(step.get("script") or "")
    target, _ = _contained(root, script)
    script_sha = ""
    if target is not None and target.is_file():
        script_sha = hashlib.sha256(target.read_bytes()).hexdigest()
    content = {key: step.get(key) for key in
               ("step_id", "phase", "script", "args", "requires", "skip_if",
                "outputs", "tracks", "optional", "idempotent", "fail_closed")}
    content["script_sha256"] = script_sha
    return "sha256:" + hashlib.sha256(
        json.dumps(content, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _output_problem(root: Path, rel: str) -> str:
    path, problem = _contained(root, rel)
    if problem:
        return problem
    if path is None or not path.exists():
        return f"declared output missing: {rel}"
    if path.is_symlink():
        return f"declared output is a symlink: {rel}"
    if path.is_file() and path.stat().st_size == 0:
        return f"declared output is empty: {rel}"
    if path.is_dir() and not any(path.iterdir()):
        return f"declared output directory is empty: {rel}"
    return ""


def _step_ready(root: Path, step: dict, record: dict) -> tuple[bool, str]:
    """Resume is valid only while the step's definition and outputs still hold.

    A previous PASS records what happened then, not that the current step or
    its outputs are still the same. Empty outputs, a changed script/definition,
    a changed plan or a path escape must not be called `resumed`.
    """
    if not (step.get("outputs") or []):
        return False, "step declares no outputs; a check step is always re-run"
    definition = _step_definition(root, step)
    if str(record.get("definition_digest") or "") != definition:
        return False, "step definition or script changed"
    recorded = record.get("outputs") if isinstance(record.get("outputs"), dict) else {}
    for rel in (step.get("outputs") or []):
        problem = _output_problem(root, str(rel))
        if problem:
            return False, problem
        path, _ = _contained(root, str(rel))
        if path is None:
            return False, f"declared output path invalid: {rel}"
        if recorded.get(str(rel)) != _fingerprint(path):
            return False, f"declared output changed: {rel}"
    requires = step.get("requires")
    if requires:
        path, problem = _contained(root, str(requires))
        if (problem or path is None or not path.exists()
                or (path.is_dir() and not any(path.iterdir()))):
            return False, f"required input missing: {requires}"
        recorded_requires = record.get("requires") if isinstance(record.get("requires"), dict) else {}
        if recorded_requires.get(str(requires)) != _fingerprint(path):
            return False, f"required input changed: {requires}"
    tracks = step.get("tracks") or []
    if tracks:
        recorded_tracks = record.get("tracks") if isinstance(record.get("tracks"), dict) else {}
        for rel in tracks:
            path, problem = _contained(root, str(rel))
            if problem or path is None:
                return False, f"track path invalid: {rel}"
            current = _fingerprint(path) if path.exists() else {"type": "missing"}
            if recorded_tracks.get(str(rel)) != current:
                return False, f"tracked input changed: {rel}"
    skip_if = step.get("skip_if")
    if skip_if:
        path, problem = _contained(root, str(skip_if))
        if problem:
            return False, problem
    return True, ""


def _skip_is_own_output(step: dict) -> bool:
    skip = str(step.get("skip_if") or "").replace("\\", "/").strip("/")
    outputs = {str(rel).replace("\\", "/").strip("/") for rel in (step.get("outputs") or [])}
    return bool(skip) and skip in outputs


def run_step(root: Path, step: dict, ignore_skip_if: bool = False) -> tuple[str, str]:
    script = str(step.get("script") or "")
    path, problem = _contained(root, script)
    if problem:
        return "FAIL", f"step script is outside the package: {script}"
    target = path
    optional = step.get("optional") is True or step.get("fail_closed") is False
    if target is None or not target.is_file():
        return ("SKIPPED" if optional else "FAIL"), f"step script missing: {script}"
    for key in ("requires", "skip_if"):
        value = step.get(key)
        if value:
            _, bad = _contained(root, str(value))
            if bad:
                return "FAIL", f"{key} {bad}"
    for rel in step.get("tracks") or []:
        _, bad = _contained(root, str(rel))
        if bad:
            return "FAIL", f"tracks {bad}"
    requires = step.get("requires")
    if requires:
        required_path = root / str(requires)
        empty_dir = required_path.is_dir() and not any(required_path.iterdir())
        if not required_path.exists() or empty_dir:
            return ("SKIPPED" if optional else "FAIL"), f"requires {requires}"
    skip_if = step.get("skip_if")
    if skip_if and not ignore_skip_if and (root / str(skip_if)).exists():
        missing = [str(rel) for rel in (step.get("outputs") or [])
                   if _output_problem(root, str(rel))]
        if missing:
            return "FAIL", (f"preserved frozen input {skip_if} but declared outputs are "
                            f"missing/empty: {missing}")
        return "SKIPPED", f"preserved frozen input {skip_if}"
    args = [str(x) for x in (step.get("args") or [])]
    for arg in args:
        norm = arg.replace("\\", "/")
        if norm.startswith("/") or any(part == ".." for part in norm.split("/")):
            return "FAIL", f"step argument escapes the package: {arg!r}"
    proc = subprocess.run([sys.executable, "-I", str(target), *args],
                          cwd=root, text=True, capture_output=True)
    if proc.returncode != 0:
        return "FAIL", (proc.stdout or proc.stderr or "")[-1200:]
    problems = [_output_problem(root, str(rel)) for rel in (step.get("outputs") or [])]
    problems = [item for item in problems if item]
    if problems:
        return "FAIL", f"declared outputs invalid: {problems}"
    return "PASS", ""


def _step_record(root: Path, step: dict, status: str, detail: str) -> dict:
    record = {"step_id": str(step.get("step_id") or ""), "status": status, "detail": detail,
              "definition_digest": _step_definition(root, step)}
    if status == "PASS":
        outputs = {}
        for rel in (step.get("outputs") or []):
            path, _ = _contained(root, str(rel))
            if path is not None and path.exists():
                outputs[str(rel)] = _fingerprint(path)
        record["outputs"] = outputs
        requires = step.get("requires")
        if requires:
            path, _ = _contained(root, str(requires))
            if path is not None and path.exists():
                record["requires"] = {str(requires): _fingerprint(path)}
        tracks = step.get("tracks") or []
        if tracks:
            recorded_tracks = {}
            for rel in tracks:
                path, _ = _contained(root, str(rel))
                if path is not None:
                    recorded_tracks[str(rel)] = (_fingerprint(path) if path.exists()
                                                 else {"type": "missing"})
            record["tracks"] = recorded_tracks
    return record


def finalize(root: Path, phase: str, resume: bool,
             force_recompile: bool = False) -> int:
    doc = steps_doc(root)
    state = load(root / STATE_REL, {}) or {}
    plan = load(root / "construction/effective-plan.json", {}) or {}
    build_steps = {"index-prd", "index-tech-design", "build-plan", "build-onepack"}
    if force_recompile and phase == "build":
        run_doc = load(root / "state/RUN.json", {}) or {}
        run_status = str(run_doc.get("status") or "").upper() if isinstance(run_doc, dict) else ""
        task_runs = ((root / "state/TASK_RUNS").is_dir()
                     and any((root / "state/TASK_RUNS").glob("*.json")))
        if task_runs or run_status in {"ADMITTED", "FROZEN", "COMMITTED", "CLOSED",
                                       "CLOSED_CLAIMED", "CLOSED_LEGACY"}:
            print(json.dumps({
                "result": "FAIL", "phase": phase, "error": "FORCE_RECOMPILE_EXECUTED",
                "detail": "pre-execution --force-recompile cannot be used after a RUN exists; "
                          "use a canonical PLAN_MIGRATION instead",
            }, ensure_ascii=False, indent=2))
            return 1
    completed = {}
    current_semantic = (load(root / "EXECUTION/AUDIT_PLAN.json", {}) or {}).get(
        "plan_semantic_digest")
    same_semantic = (bool(state.get("plan_semantic_digest")) and bool(current_semantic)
                     and str(state.get("plan_semantic_digest")) == str(current_semantic))
    current_plan = str(plan.get("plan_digest") or "") if isinstance(plan, dict) else ""
    state_plan = str(state.get("plan_digest") or "")
    same_plan = bool(state_plan) and bool(current_plan) and state_plan == current_plan
    needs_build = bool(force_recompile) or not state_plan or (
        bool(state_plan) and bool(current_plan) and state_plan != current_plan)
    if force_recompile and phase == "build":
        completed = {}
    elif resume and str(state.get("phase") or "") == phase and same_semantic and same_plan:
        completed = {str(s.get("step_id")): s for s in state.get("steps") or []
                     if isinstance(s, dict) and s.get("status") == "PASS"}
    steps = [s for s in doc.get("steps") or [] if isinstance(s, dict) and s.get("phase") == phase]
    if not steps:
        print(json.dumps({"result": "FAIL", "error": f"NO_STEPS_FOR_PHASE: {phase}"},
                         ensure_ascii=False, indent=2))
        return 1
    records = []
    result = "PASS"
    for step in steps:
        sid = str(step.get("step_id") or "")
        if sid in completed:
            ready, why = _step_ready(root, step, completed[sid])
            if ready:
                records.append(_step_record(root, step, "PASS", "resumed"))
                continue
            if step.get("skip_if") and (root / str(step.get("skip_if"))).exists() \
                    and not _skip_is_own_output(step):
                records.append(_step_record(
                    root, step, "FAIL",
                    f"{why}; skip_if freezes the input, so the output cannot be rebuilt"))
                result = "FAIL"
                break
            status, detail = run_step(root, step, ignore_skip_if=_skip_is_own_output(step))
            detail = f"rerun: {why}" + (f"; {detail}" if detail else "")
        else:
            status, detail = run_step(
                root, step,
                ignore_skip_if=((_skip_is_own_output(step) and needs_build)
                                or (force_recompile and phase == "build"
                                    and sid in build_steps)))
        records.append(_step_record(root, step, status, detail))
        if status == "FAIL":
            result = "FAIL"
            break
    if result == "PASS" and phase == "build":
        result = "WAITING_FOR_RECEIPTS"
    try:
        state_path = root / STATE_REL
        current = state_path
        while current != root:
            if current.is_symlink():
                raise ValueError(f"refusing symlink path component: {current}")
            current = current.parent
        write(state_path, {
        "schema_version": "1.0", "phase": phase, "status": result,
        "plan_digest": plan.get("plan_digest"),
        "plan_semantic_digest": (load(root / "EXECUTION/AUDIT_PLAN.json", {}) or {}).get(
            "plan_semantic_digest"),
        "steps": records, "updated_at": now(),
        })
    except Exception as exc:
        print(json.dumps({"result": "FAIL", "phase": phase,
                          "error": f"STATE_WRITE_REFUSED: {exc}"}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps({"result": result, "phase": phase,
                      "failed": [r for r in records if r["status"] == "FAIL"],
                      "steps": records}, ensure_ascii=False, indent=2))
    return 0 if result in {"PASS", "WAITING_FOR_RECEIPTS"} else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--phase", choices=["build", "verify"], required=True)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--force-recompile", action="store_true")
    ap.add_argument("--write-steps", action="store_true",
                    help="write the default FINALIZE_STEPS.json into the package")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    if args.write_steps:
        write(root / STEPS_REL, DEFAULT_STEPS)
        print(json.dumps({"result": "WRITTEN", "path": STEPS_REL}, ensure_ascii=False))
        return 0
    return finalize(root, args.phase, args.resume,
                    force_recompile=bool(args.force_recompile))


if __name__ == "__main__":
    raise SystemExit(main())
